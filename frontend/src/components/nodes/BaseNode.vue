<script setup>
import { watch, ref, computed } from 'vue'
import { Delete, Copy, CheckOne, CloseOne, Help, BookOpen, LinkInterrupt, LinkFour, Edit } from '@/icons'
import { useI18n } from 'vue-i18n'
import { useVueFlow } from '@xyflow/vue'
import { useNodeMessagesStore } from '@/stores/nodeMessages'
import QuestionPopover from '@/components/QuestionPopover.vue'
import BaseField from '@/components/nodes/BaseField.vue'
import BaseFieldsCollapse from '@/components/nodes/BaseFieldsCollapse.vue'
import ListField from '@/components/nodes/ListField.vue'
import DocumentModal from '@/components/help/DocumentModal.vue'
import { websiteBase } from '@/utils/common'

const props = defineProps({
  nodeId: {
    type: String,
    required: true,
  },
  title: {
    type: String,
    required: false,
    default: '',
  },
  description: {
    type: String,
    required: false,
    default: '',
  },
  documentPath: {
    type: String,
    required: false,
    default: '',
  },
  width: {
    type: [Number, String, null],
    required: false,
    default: null,
  },
  translatePrefix: {
    type: String,
    required: false,
    default: '',
  },
  fieldsData: {
    type: Object,
    required: false,
    default: () => ({}),
  },
  data: {
    type: Object,
    required: false,
    default: () => ({}),
  },
  debug: {
    type: [Object, null],
    required: false,
    default: null,
  },
})

const fieldsData = ref(props.fieldsData)
watch(() => props.fieldsData, (newValue) => {
  fieldsData.value = newValue
}, { deep: true })

if (props.debug) {
  Object.keys(fieldsData.value).forEach((field) => {
    fieldsData.value[field].debug = true;
  });
}

const documentSlug = ref('')
const documentNodeType = ref('')
const documentModalOpen = ref(false)

if (props.documentPath) {
  const parts = props.documentPath.split('#')
  if (parts.length === 2) {
    documentSlug.value = parts[0].split('/').pop()
    documentNodeType.value = parts[1].replace('node-', '')
  }
}

const { getNode } = useVueFlow()
const node = computed(() => getNode(props.nodeId) || {
  id: props.nodeId,
  data: props.data,
  ignored: false,
  shadow: false,
})

const helpPopoverOpen = ref(false)

const useNodeMessages = useNodeMessagesStore()

const pushMessage = (action, data) => {
  useNodeMessages.push({
    action,
    data,
    nodeId: props.nodeId,
  })
}

const stopToolbarEvent = (event) => {
  event.stopPropagation()
}

const openDocument = (event) => {
  event.preventDefault()
  event.stopPropagation()
  documentModalOpen.value = true
}

const { t } = useI18n()
const title = ref(props.data?.title ? props.data.title : (props.title.length == 0 ? t(`${props.translatePrefix}.title`) : props.title))
watch(() => props.data?.title, newTitle => {
  title.value = newTitle || (props.title.length == 0 ? t(`${props.translatePrefix}.title`) : props.title)
})
const description = props.description.length == 0 ? t(`${props.translatePrefix}.description`) : props.description

const onTitleChange = (string) => {
  title.value = string
  pushMessage('titleChange', title.value)
}

let style = {}
if (props.width) {
  if (typeof props.width === 'number') {
    style = { width: `${props.width}px` }
  } else if (typeof props.width === 'string') {
    style = { width: props.width }
  }
}

const updateFields = () => {
  const inputs = []
  const inputGroups = {}
  const outputs = []
  Object.keys(fieldsData.value).forEach((field) => {
    if (fieldsData.value[field].is_output) {
      if (fieldsData.value[field].condition) {
        const condition = fieldsData.value[field].condition
        if (!condition(fieldsData.value)) {
          fieldsData.value[field].hide = true
        } else {
          fieldsData.value[field].hide = false
        }
      }
      outputs.push(field)
    } else {
      if (fieldsData.value[field].condition) {
        const condition = fieldsData.value[field].condition
        if (!condition(fieldsData.value)) {
          fieldsData.value[field].hide = true
        } else {
          fieldsData.value[field].hide = false
        }
      }
      if (fieldsData.value[field].group) {
        if (!inputGroups[fieldsData.value[field].group]) {
          inputGroups[fieldsData.value[field].group] = []
        }
        inputGroups[fieldsData.value[field].group].push(field)
      } else {
        inputs.push(field)
      }
    }
  })
  return { inputs, inputGroups, outputs }
}

const inputFields = ref([])
const inputGroupFields = ref({})
const outputFields = ref([])
const { inputs, inputGroups, outputs } = updateFields()
inputFields.value = inputs
inputGroupFields.value = inputGroups
outputFields.value = outputs

watch(() => fieldsData.value, () => {
  const { inputs, inputGroups, outputs } = updateFields()
  inputFields.value = inputs
  inputGroupFields.value = inputGroups
  outputFields.value = outputs
}, { deep: true })

const collapseChanged = (data) => {
  for (const key in fieldsData.value) {
    if (fieldsData.value[key].group === data.id) {
      fieldsData.value[key].group_collpased = data.collpased
    }
  }
}
</script>

<template>
  <div class="node-wrapper" :class="{ 'toolbar-pinned': helpPopoverOpen }">
    <div class="hover-buttons nodrag nopan">
      <div class="node-toolbar-content" @pointerdown="stopToolbarEvent" @mousedown="stopToolbarEvent"
        @touchstart="stopToolbarEvent">
        <span class="node-toolbar-question">
          <QuestionPopover v-model:open="helpPopoverOpen" :size="18"
          :contents="[description, { type: 'link', text: t('components.nodes.baseNode.document_link'), url: `${websiteBase}${props.documentPath}` }]"
          v-if="props.documentPath.length > 0" class="hint-popover" />
        </span>
        <button v-if="props.documentPath.length > 0" type="button" class="node-toolbar-button"
          :aria-label="t('components.nodes.baseNode.view_node_help_document')"
          :data-tooltip="t('components.nodes.baseNode.view_node_help_document')"
          @pointerdown="stopToolbarEvent" @mousedown="stopToolbarEvent" @click="openDocument">
          <BookOpen fill="#28c5e5" />
        </button>
        <button type="button" class="node-toolbar-button"
          :aria-label="node.ignored ? t('components.nodes.baseNode.remove_ignore') : t('components.nodes.baseNode.ignore_node')"
          :data-tooltip="node.ignored ? t('components.nodes.baseNode.remove_ignore') : t('components.nodes.baseNode.ignore_node')"
          @pointerdown.stop="stopToolbarEvent" @click.stop="pushMessage('ignore', !node.ignored)">
          <LinkInterrupt v-if="!node.ignored" fill="#28c5e5" />
          <LinkFour v-else fill="#28c5e5" />
        </button>
        <button type="button" class="node-toolbar-button"
          :aria-label="t('components.nodes.baseNode.clone_node')"
          :data-tooltip="t('components.nodes.baseNode.clone_node')"
          @pointerdown.stop="stopToolbarEvent" @click.stop="pushMessage('clone')">
          <Copy fill="#28c5e5" />
        </button>
        <button type="button" class="node-toolbar-button"
          :aria-label="t('components.nodes.baseNode.delete_node')"
          :data-tooltip="t('components.nodes.baseNode.delete_node')"
          @pointerdown.stop="stopToolbarEvent" @click.stop="pushMessage('delete')">
          <Delete fill="#28c5e5" />
        </button>
      </div>
    </div>
    <DocumentModal v-if="props.documentPath.length > 0" v-model:open="documentModalOpen" :slug="documentSlug"
      :nodeType="documentNodeType" :title="title" />
    <div
      class="node"
      :style="style"
      :class="{ 'shadow-node': node.shadow, 'ignored-node': node.ignored }"
    >
      <a-flex v-if="node.shadow" align="center" justify="center" vertical class="shadow-node-overlay">
        <div class="confirm-shadow-node-container shadow-node-action-area" @click="pushMessage('confirmShadowNode')">
          <CheckOne theme="filled" size="48" fill="#52c41a" class="check-icon" />
        </div>
        <div class="reject-shadow-node-container shadow-node-action-area" @click="pushMessage('rejectShadowNode')">
          <CloseOne theme="filled" size="48" fill="#f5222d" class="close-icon" />
        </div>
      </a-flex>
      <div style="width: 100%;">
        <div v-if="debug"
          :class="[
            'debug-info',
            debug.skipped ? 'skipped-node' : (debug.run_time >= 0 ? 'executed-node' : 'not-executed-node'),
            debug.error ? 'error-node' : ''
          ]">
          <a-flex justify="space-between">
            <a-typography-text v-if="debug.skipped">
              <CloseOne theme="filled" fill="#8c8c8c" />
              {{ t('components.nodes.baseNode.skipped_node') }}
            </a-typography-text>
            <a-typography-text v-else-if="debug.run_time >= 0">
              <CheckOne theme="filled" fill="#52c41a" />
              {{ t('components.nodes.baseNode.run_time', { time: debug.run_time.toFixed(2) }) }}
            </a-typography-text>
            <a-typography-text v-else-if="debug.error">
              <CloseOne theme="filled" fill="#f5222d" />
              {{ t('components.nodes.baseNode.error_node') }}
            </a-typography-text>
            <a-typography-text v-else>
              <Help theme="filled" fill="#faad14" />
              {{ t('components.nodes.baseNode.no_run_record') }}
            </a-typography-text>
          </a-flex>
        </div>
        <div class="title-container">
          <a-flex justify="space-between" align="center" gap="10">
            <a-typography-title class="title" :level="3" style="flex-grow: 1;"
              :editable="{ onChange: onTitleChange, triggerType: ['icon'] }" v-model:content="title">
              <template #editableIcon>
                <Edit class="title-edit-button" />
              </template>
            </a-typography-title>
          </a-flex>
        </div>

        <div class="main-container">
          <slot name="main"></slot>
          <template v-if="!$slots.main">
            <a-flex vertical gap="small">
              <template v-for="field in inputFields">
                <a-tooltip :title="fieldsData[field].has_tooltip ? t(`${translatePrefix}.${field}_tip`) : ''"
                  placement="left" :class="{ 'hide-field': fieldsData[field].hide }">
                  <slot :name="`field-${field}`" :field="fieldsData[field]">
                  <ListField v-if="fieldsData[field].field_type == 'list'" :name="t(`${translatePrefix}.${field}`)"
                    :required="fieldsData[field].required" type="target" v-model:data="fieldsData[field]">
                  </ListField>
                  <BaseField v-else :name="t(`${translatePrefix}.${field}`)" :required="fieldsData[field].required"
                    type="target" v-model:data="fieldsData[field]"
                    :nameOnly="['', 'checkbox'].includes(fieldsData[field].field_type)" />
                  </slot>
                </a-tooltip>
              </template>
              <slot name="afterInputs"></slot>
              <template v-for="(fields, group) in inputGroupFields">
                <BaseFieldsCollapse :id="group" :collapse="fieldsData[fields[0]].group_collpased"
                  :name="group === 'default' ? t('common.more_settings') : t(`${translatePrefix}.group_${group}`)"
                  @collapseChanged="collapseChanged">
                  <template v-for="field in fields">
                    <a-tooltip :title="fieldsData[field].has_tooltip ? t(`${translatePrefix}.${field}_tip`) : ''"
                      placement="left" :class="{ 'hide-field': fieldsData[field].hide }">
                      <slot :name="`field-${field}`" :field="fieldsData[field]">
                      <ListField v-if="fieldsData[field].field_type == 'list'" :name="t(`${translatePrefix}.${field}`)"
                        :required="fieldsData[field].required" type="target" v-model:data="fieldsData[field]">
                      </ListField>
                      <BaseField v-else :name="t(`${translatePrefix}.${field}`)" :required="fieldsData[field].required"
                        type="target" v-model:data="fieldsData[field]"
                        :nameOnly="['', 'checkbox'].includes(fieldsData[field].field_type)" />
                      </slot>
                    </a-tooltip>
                  </template>
                </BaseFieldsCollapse>
              </template>
            </a-flex>
          </template>
        </div>

        <div v-if="outputFields.length > 0" class="output-container">
          <slot name="output"></slot>
          <template v-if="!$slots.output">
            <a-flex vertical style="width: 100%;">
              <a-tooltip v-for="field in outputFields"
                :title="fieldsData[field].has_tooltip ? t(`${translatePrefix}.${field}_tip`) : ''" placement="right">
                <BaseField :name="t(`${translatePrefix}.${field}`)" v-model:data="fieldsData[field]" type="source"
                  :class="{ 'hide-field': fieldsData[field].hide }" nameOnly />
              </a-tooltip>
            </a-flex>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<style>
.node-wrapper {
  position: relative;
}

/* @xyflow/vue's theme styles the node host as a complete card. These nodes
   already own their surface and selection ring, so the host must stay a
   transparent, zero-padding layout shell. */
.vue-flow .vue-flow__node {
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.vue-flow .vue-flow__node.selected {
  border: 0;
  box-shadow: none;
}

.node {
  box-shadow: 0 0 0 1px #28c5e5;
  border: 1px solid #28c5e5;
  border-radius: 10px;
  background: var(--component-background);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  min-width: 300px;
  max-width: 400px;
  transition: box-shadow .3s;
  position: relative;
  z-index: 1;
}

.node:hover {
  box-shadow: 0 0 0 4px #28c5e5;
}

.node .debug-info {
  padding: 10px;
  border-top-left-radius: 10px;
  border-top-right-radius: 10px;
}

.node .debug-info.executed-node {
  background-color: #f6ffed;
}

.node .debug-info.not-executed-node {
  background-color: #fffbe6;
}

.node .debug-info.skipped-node {
  background-color: #f5f5f5;
}

.node .debug-info.error-node {
  background-color: #ffe6e6;
}

.node .debug-info span {
  color: rgba(29, 29, 31, 0.88);
}

.node .title-container {
  padding: 10px;
  padding-top: 20px;
  border-top-left-radius: 10px;
  border-top-right-radius: 10px;
  width: 100%;
  box-sizing: border-box;
}

.node .title {
  display: block;
  width: 100%;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.node .ant-typography-edit-content,
.node .ant-typography-edit-content .ant-input {
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}

.node .title-container .hint-popover {
  font-size: 14px;
  color: #a0a0a0;
}

.node .main-container {
  margin-bottom: 10px;
}

.node .output-container {
  padding: 10px 0;
  display: flex;
  border-top: 1px solid #28c5e5;
}

.node .output-container:empty {
  padding: 0;
}

.node .output-container span.field-name {
  float: right;
  margin-right: 10px;
  font-size: 18px;
}

.vue-flow .vue-flow__node.selected .node {
  box-shadow: 0 0 0 3px #28c5e5;
  border: 1px solid #28c5e5;
}

.vue-flow .vue-flow__node .node .title {
  color: #179ebf !important;
  transition: color .3s;
}

.vue-flow .vue-flow__node:hover .node .title {
  color: #28c5e5 !important;
}

.vue-flow .vue-flow__node:hover .node .template-item-field-text .field-name {
  color: #28c5e5 !important;
}

.vue-flow .vue-flow__node .node .handle.source-handle {
  background-color: #28c5e5;
}

.vue-flow .vue-flow__node .node .handle.target-handle {
  background-color: #28c5e5;
}

.vue-flow .vue-flow__node .node .handle {
  border-color: #fff;
  border-width: 3px;
  width: 12px;
  height: 12px;
  transition: width .3s, height .3s;
}

.vue-flow .vue-flow__node .node .handle:hover {
  width: 20px;
  height: 20px;
}

.hide-field {
  display: none !important;
}

.node.shadow-node {
  opacity: 0.5;
}

.shadow-node-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: rgba(255, 255, 255, 0.164);
  z-index: 1;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.shadow-node-overlay .shadow-node-action-area {
  display: flex;
  align-items: center;
  justify-content: center;
}

.shadow-node-overlay .confirm-shadow-node-container {
  width: 100%;
  flex-grow: 1;
  cursor: pointer;
}

.shadow-node-overlay .confirm-shadow-node-container:hover {
  background-color: rgba(82, 196, 26, 0.2);
  transition: background-color 0.3s ease;
}

.shadow-node-overlay .reject-shadow-node-container {
  width: 100%;
  flex-grow: 1;
  cursor: pointer;
}

.shadow-node-overlay .reject-shadow-node-container:hover {
  background-color: rgba(245, 34, 45, 0.2);
  transition: background-color 0.3s ease;
}

.node.shadow-node {
  position: relative;
  opacity: 0.5;
}

.node.ignored-node {
  opacity: 0.5;
}

.hover-buttons {
  position: absolute;
  left: 50%;
  bottom: 100%;
  z-index: 2;
  padding-bottom: 8px;
  transform: translateX(-50%);
  opacity: 0;
  pointer-events: none;
  transition: opacity 120ms ease;
}

.node-wrapper:hover .hover-buttons,
.node-wrapper.toolbar-pinned .hover-buttons {
  opacity: 1;
  pointer-events: auto;
}

.node-toolbar-content {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 4px;
  border: 1px solid rgba(40, 197, 229, 0.45);
  border-radius: 9px;
  background: var(--component-background);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.18);
  pointer-events: auto;
  white-space: nowrap;
}

.node-toolbar-button {
  position: relative;
  width: 34px;
  height: 34px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  pointer-events: auto;
}

.node-toolbar-button:hover {
  background: rgba(40, 197, 229, 0.12);
}

/* Keep action labels inside the toolbar DOM. A body-level tooltip can outlive
   a hover trigger that is temporarily outside the pointer corridor. */
.node-toolbar-button::after {
  content: attr(data-tooltip);
  position: absolute;
  left: 50%;
  bottom: calc(100% + 6px);
  transform: translateX(-50%);
  padding: 4px 8px;
  border-radius: 4px;
  background: #1f1f1f;
  color: #fff;
  font-size: 12px;
  line-height: 18px;
  white-space: nowrap;
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transition: opacity 120ms ease;
}

.node-toolbar-button:hover::after,
.node-toolbar-button:focus-visible::after {
  opacity: 1;
  visibility: visible;
}

.node-toolbar-question {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
}

.title-edit-button {
  font-size: 16px;
  opacity: 0;
  transition: opacity 0.3s;
}

.title:hover .title-edit-button {
  opacity: 1;
}

.hover-button {
  transition: transform 0.3s ease;
}
</style>
