<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Down, Eeg, LoadingFour, Right } from '@/icons'

const props = defineProps({ entry: { type: Object, required: true } })
const emit = defineEmits(['layout-interaction'])
const { t } = useI18n()
const expanded = ref(true)
const following = ref(true)
const viewport = ref(null)

const scrollLatest = async () => {
  await nextTick()
  if (expanded.value && following.value && viewport.value) viewport.value.scrollTop = viewport.value.scrollHeight
}
const toggle = event => {
  emit('layout-interaction', event)
  expanded.value = !expanded.value
  if (expanded.value) scrollLatest()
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
onMounted(scrollLatest)
</script>

<template>
  <section class="reasoning-block" :class="{ 'is-streaming': entry.isStreaming }" :aria-label="t('workspace.taskAgentSpace.ai_reasoning_timeline')">
    <button type="button" class="reasoning-heading" :aria-expanded="expanded" @click="toggle">
      <Eeg /><span>{{ t(entry.isStreaming ? 'workspace.taskAgentSpace.ai_reasoning_timeline' : 'workspace.taskAgentSpace.ai_reasoning_history') }}</span>
      <LoadingFour v-if="entry.isStreaming" spin />
      <component :is="expanded ? Down : Right" class="reasoning-chevron" />
    </button>
    <div v-if="expanded" class="reasoning-body">
      <div ref="viewport" class="reasoning-text" tabindex="0" role="region" :aria-label="t('workspace.taskAgentSpace.ai_reasoning_full')" @scroll="onScroll">{{ entry.text }}</div>
      <button v-if="entry.isStreaming && !following" type="button" class="reasoning-latest" @click="followLatest">{{ t('workspace.taskAgentSpace.latest') }} ↓</button>
    </div>
  </section>
</template>

<style scoped>
.reasoning-block { min-width: 0; padding: 8px 10px; border-left: 2px solid color-mix(in srgb, var(--color-primary) 58%, transparent); border-radius: 0 8px 8px 0; background: color-mix(in srgb, var(--color-primary) 6%, transparent); color: var(--site-secondary-text-color); }
.reasoning-heading { display: flex; width: 100%; min-width: 0; align-items: center; gap: 7px; padding: 0; border: 0; background: transparent; color: var(--site-text-color); cursor: pointer; font: inherit; font-size: 12px; font-weight: 600; text-align: left; }
.reasoning-heading > svg { width: 15px; height: 15px; flex-shrink: 0; }.reasoning-heading > span { min-width: 0; flex: 0 0 auto; }.reasoning-heading > svg:last-child { margin-left: auto; }.reasoning-block.is-streaming .reasoning-heading { color: var(--color-primary); }
.reasoning-body { display: flex; min-width: 0; flex-direction: column; gap: 4px; margin-top: 6px; }.reasoning-text { max-height: 176px; overflow: auto; overscroll-behavior: contain; white-space: pre-wrap; overflow-wrap: anywhere; padding-right: 8px; font-size: 13px; line-height: 1.7; color: inherit; }.reasoning-latest { align-self: flex-end; padding: 2px 0; border: 0; background: transparent; color: var(--color-primary); cursor: pointer; font: inherit; font-size: 12px; }
.reasoning-heading:focus-visible, .reasoning-text:focus-visible, .reasoning-latest:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
</style>
