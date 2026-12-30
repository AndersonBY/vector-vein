<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { DownPicture, MindMapping } from '@/icons'
import { parse } from '@markmap/parse'
import { Markmap } from '@markmap/view'
import { saveAs } from 'file-saver'
import { Topic, RootTopic, Workbook } from '@makerbi/xmind-generator'

const { t } = useI18n()

const props = defineProps({
  content: {
    type: String,
    required: true,
    default: '',
  },
})

const svgRef = ref()
const content = ref(props.content)
const rootRef = ref()
let mm
const update = () => {
  if (!mm) return
  const { root } = parse(content.value)
  rootRef.value = root
  mm.setTree(root)
  mm.fit()
}

onMounted(() => {
  mm = Markmap.create(svgRef.value)
  update()
})
onBeforeUnmount(() => {
  mm?.destroy()
  mm = undefined
})
watch(() => props.content, (value) => {
  content.value = value
  update()
})

const downloadMindmap = () => {
  const svgEl = document.querySelector('#markmap')
  const svgData = new XMLSerializer().serializeToString(svgEl)
  const blob = new Blob([svgData], { type: 'image/svg+xml' })
  saveAs(blob, 'mindmap.svg')
}

const decodeHTMLEntities = (text) => {
  const textarea = document.createElement('textarea');
  textarea.innerHTML = text;
  return textarea.getHTML()
}

const inlineContentToText = (inlineContent) => {
  if (typeof inlineContent === 'string') return inlineContent
  if (!Array.isArray(inlineContent)) return ''
  return inlineContent.map((inline) => {
    if (inline.type === 'break') return '\n'
    if (inline.type === 'image') return inline.alt || ''
    if (inline.children) return inlineContentToText(inline.children)
    return inline.value || ''
  }).join('')
}

const exportToXmind = async () => {
  const rootNode = rootRef.value
  const buildTopic = (node) => {
    const topic = Topic(decodeHTMLEntities(inlineContentToText(node.content)))
    if (node.children && node.children.length > 0) {
      topic.children(node.children.map(child => buildTopic(child)))
    }
    return topic
  }
  const rootTopic = RootTopic(decodeHTMLEntities(inlineContentToText(rootNode.content))).children(rootNode.children.map(child => buildTopic(child)))
  const workbook = Workbook(rootTopic)

  const arrayBuffer = await workbook.archive()

  const blob = new Blob([arrayBuffer], { type: 'application/vnd.xmind.workbook' })
  saveAs(blob, 'mindmap.xmind')
}

</script>

<template>
  <a-flex vertical>
    <svg id="markmap" ref="svgRef" style="width: 100%; min-height: 50vh;" />
    <a-space>
      <a-tooltip :title="t('components.workspace.mindmapRenderer.download_svg')">
        <a-button @click="downloadMindmap" type="text">
          <template #icon>
            <DownPicture />
          </template>
        </a-button>
      </a-tooltip>
      <a-tooltip :title="t('components.workspace.mindmapRenderer.download_xmind')">
        <a-button @click="exportToXmind" type="text">
          <template #icon>
            <MindMapping />
          </template>
        </a-button>
      </a-tooltip>
    </a-space>
  </a-flex>
</template>
