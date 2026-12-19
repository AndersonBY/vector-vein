<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Down, Right } from '@/icons'

const props = defineProps({ entry: { type: Object, required: true } })
const emit = defineEmits(['layout-interaction'])
const { t } = useI18n()
// Keep the live reasoning row compact. The full text is opt-in.
const expanded = ref(false)
const following = ref(true)
const viewport = ref(null)
const previewViewport = ref(null)
const previewTail = ref(null)
const previewOffset = ref(0)
let frame = null

const preview = computed(() => props.entry.isStreaming
  ? String(props.entry.text || '').slice(-2000).replace(/\s+/g, ' ').trim()
  : String(props.entry.text || '').trim().split('\n')[0])
const label = computed(() => t(props.entry.isStreaming
  ? 'workspace.taskAgentSpace.thinking'
  : 'workspace.taskAgentSpace.ai_reasoning_timeline'))

const updateLayout = () => {
  if (frame) cancelAnimationFrame(frame)
  frame = requestAnimationFrame(() => {
    frame = null
    previewOffset.value = props.entry.isStreaming
      ? Math.max(0, (previewTail.value?.scrollWidth || 0) - (previewViewport.value?.clientWidth || 0))
      : 0
    if (expanded.value && props.entry.isStreaming && following.value && viewport.value) {
      viewport.value.scrollTop = viewport.value.scrollHeight
    }
  })
}

const scrollLatest = async () => {
  await nextTick()
  if (expanded.value && following.value && viewport.value) viewport.value.scrollTop = viewport.value.scrollHeight
}
const toggle = event => {
  emit('layout-interaction', event)
  expanded.value = !expanded.value
  if (expanded.value) scrollLatest()
  updateLayout()
}
const onScroll = () => {
  const element = viewport.value
  if (!element) return
  following.value = element.scrollHeight - element.scrollTop - element.clientHeight < 24
}
const followLatest = () => {
  following.value = true
  scrollLatest()
}
watch([() => props.entry.text, () => props.entry.isStreaming, expanded], scrollLatest, { flush: 'post' })
watch([() => props.entry.text, () => props.entry.isStreaming], updateLayout, { flush: 'post' })
onMounted(async () => {
  await scrollLatest()
  updateLayout()
})
onBeforeUnmount(() => { if (frame) cancelAnimationFrame(frame) })
</script>

<template>
  <section class="timeline-reasoning" :class="{ 'is-streaming': entry.isStreaming, 'is-expanded': expanded }" :aria-label="t('workspace.taskAgentSpace.ai_reasoning_timeline')">
    <div class="reasoning-header">
      <button type="button" class="reasoning-toggle" :aria-expanded="expanded" @click="toggle">
        <span class="reasoning-label">{{ label }}</span>
        <span ref="previewViewport" class="reasoning-preview" :class="{ 'is-clipped': previewOffset > 0 }" aria-hidden="true">
          <span ref="previewTail" :style="{ transform: `translateX(-${previewOffset}px)` }">{{ preview }}</span>
        </span>
        <component :is="expanded ? Down : Right" class="reasoning-chevron" aria-hidden="true" />
      </button>
    </div>
    <div v-if="expanded" class="reasoning-body">
      <div ref="viewport" class="reasoning-full" tabindex="0" role="region" :aria-label="t('workspace.taskAgentSpace.ai_reasoning_full')" @scroll="onScroll">{{ entry.text }}</div>
      <div class="reasoning-footer"><button v-if="entry.isStreaming" type="button" class="reasoning-latest" :style="{ visibility: following ? 'hidden' : 'visible' }" @click="followLatest">{{ t('workspace.taskAgentSpace.latest') }} ↓</button></div>
    </div>
  </section>
</template>

<style scoped>
.timeline-reasoning { min-width: 0; padding: 1px 0; color: var(--site-secondary-text-color); }
.reasoning-header { display: flex; align-items: center; gap: 12px; min-height: 30px; }
.reasoning-toggle { display: flex; align-items: center; gap: 12px; flex: 1; min-width: 0; min-height: 30px; padding: 0; border: 0; background: transparent; color: var(--site-secondary-text-color); font: inherit; text-align: left; cursor: pointer; }
.reasoning-label { flex-shrink: 0; font-size: 13px; font-weight: 500; }.timeline-reasoning.is-streaming .reasoning-label { color: var(--color-primary, #28c5e5); font-weight: 600; }
.reasoning-preview { flex: 1; min-width: 0; height: 26px; line-height: 26px; overflow: hidden; font-size: 13px; }.reasoning-preview > span { display: block; width: max-content; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }.timeline-reasoning.is-streaming .reasoning-preview > span { max-width: none; overflow: visible; }.reasoning-preview.is-clipped { mask-image: linear-gradient(to right, transparent, #000 20px); }.timeline-reasoning.is-expanded .reasoning-preview { visibility: hidden; }
.reasoning-chevron { flex-shrink: 0; }.reasoning-body { margin: 6px 0 10px; padding-left: 68px; }.reasoning-full { height: 176px; overflow: auto; overscroll-behavior: contain; white-space: pre-wrap; overflow-wrap: anywhere; padding-right: 12px; font-size: 13px; line-height: 1.9; color: var(--site-secondary-text-color); }.reasoning-footer { display: flex; justify-content: flex-end; height: 26px; }.reasoning-latest { border: 0; background: transparent; padding: 2px 0; color: var(--color-primary); cursor: pointer; font: inherit; font-size: 12px; }
.reasoning-toggle:focus-visible, .reasoning-full:focus-visible, .reasoning-latest:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
@media (max-width: 640px) { .reasoning-body { padding-left: 0; } .reasoning-toggle { gap: 10px; } }
</style>
