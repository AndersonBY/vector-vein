<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import IconButton from '@/components/IconButton.vue'
import { Close, Refresh, RadarThree, CheckOne, Caution, Tool, Robot, Time } from '@/icons'
import { formatTaskTime } from '@/utils/taskAgentPresentation'
import { taskAgentAPI } from '@/api/taskAgent'

const props = defineProps({ detail: { type: Object, default: null }, task: { type: Object, default: null }, embedded: Boolean })
const emit = defineEmits(['close', 'refresh'])
const { t, locale } = useI18n()
const activeTab = ref('overview')
const contextData = ref(null)
const contextLoading = ref(false)
const tabs = ['overview', 'timeline', 'context', 'tools', 'subtasks', 'timing']
const entries = computed(() => props.detail?.timeline || [])
const requests = computed(() => entries.value.filter(entry => ['model_success', 'model_failure'].includes(entry.kind)))
const tools = computed(() => entries.value.filter(entry => entry.kind === 'tool'))
const subtasks = computed(() => entries.value.filter(entry => entry.kind === 'sub_agent'))
const failures = computed(() => entries.value.filter(entry => entry.kind === 'error' || entry.kind === 'model_failure' || ['error', 'failed', 'cancelled', 'unknown'].includes(entry.status)))
const usage = computed(() => props.detail?.token_usage || {})
const cycles = computed(() => new Set(entries.value.map(entry => entry.cycle).filter(Number.isFinite)).size)
const duration = computed(() => {
  const start = Date.parse(props.task?.created_at || '')
  if (!Number.isFinite(start)) return '—'
  const end = ['COMPLETED', 'FAILED', 'INTERRUPTED'].includes(props.task?.status) ? Date.parse(props.task?.updated_at || '') : Date.now()
  if (!Number.isFinite(end)) return '—'
  const seconds = Math.max(0, Math.floor((end - start) / 1000))
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
})
const number = value => Number.isFinite(value) ? value.toLocaleString(locale.value) : '—'
const statusText = entry => entry.status || entry.kind.replaceAll('_', ' ')
const loadContext = async () => {
  if (!props.task?.tid || contextLoading.value) return
  contextLoading.value = true
  try {
    const response = await taskAgentAPI('task_context', { task_id: props.task.tid })
    if (response?.status === 200) contextData.value = response.data
  } catch {
    contextData.value = null
  } finally {
    contextLoading.value = false
  }
}
watch(activeTab, tab => { if (tab === 'context') void loadContext() })
watch(() => props.task?.tid, () => { contextData.value = null; if (activeTab.value === 'context') void loadContext() })
</script>

<template>
  <aside class="task-inspector" :class="{ embedded }" aria-live="polite">
    <header class="inspector-header">
      <div class="inspector-title"><RadarThree /><div><h2>{{ t('workspace.taskAgentSpace.task_insight_title') }}</h2><p>{{ task?.title || t('workspace.taskAgentSpace.task_insight') }}</p></div></div>
      <div class="inspector-actions"><IconButton size="small" :text="t('workspace.taskAgentSpace.task_insight_refresh')" :aria-label="t('workspace.taskAgentSpace.task_insight_refresh')" @click="emit('refresh')"><template #icon><Refresh /></template></IconButton><IconButton v-if="!embedded" size="small" :text="t('workspace.taskAgentSpace.task_insight_close')" :aria-label="t('workspace.taskAgentSpace.task_insight_close')" @click="emit('close')"><template #icon><Close /></template></IconButton></div>
    </header>
    <nav class="inspector-tabs" :aria-label="t('workspace.taskAgentSpace.task_insight')">
      <button v-for="tab in tabs" :key="tab" type="button" :class="{ active: activeTab === tab }" @click="activeTab = tab">{{ t('workspace.taskAgentSpace.task_insight_' + tab) }}</button>
    </nav>
    <div class="inspector-body">
      <section v-if="activeTab === 'overview'" class="inspector-section">
        <div class="inspector-metrics">
          <div><span>{{ t('workspace.taskAgentSpace.task_insight_duration') }}</span><strong>{{ duration }}</strong><small>{{ task?.status || '—' }}</small></div>
          <div><span>{{ t('workspace.taskAgentSpace.task_insight_requests') }}</span><strong>{{ number(requests.length) }}</strong><small>{{ number(cycles) }} {{ t('workspace.taskAgentSpace.task_insight_cycles') }}</small></div>
          <div><span>{{ t('workspace.taskAgentSpace.task_insight_tool_count') }}</span><strong>{{ number(tools.length) }}</strong><small>{{ number(subtasks.length) }} {{ t('workspace.taskAgentSpace.task_insight_subtasks') }}</small></div>
          <div><span>{{ t('workspace.taskAgentSpace.task_insight_failure_count') }}</span><strong :class="{ danger: failures.length }">{{ number(failures.length) }}</strong><small>{{ t('workspace.taskAgentSpace.task_insight_event') }}</small></div>
        </div>
        <div class="inspector-card"><h3>{{ t('workspace.taskAgentSpace.task_insight_token_usage') }}</h3><dl><div><dt>{{ t('workspace.taskAgentSpace.task_insight_input_tokens') }}</dt><dd>{{ number(usage.input_tokens) }}</dd></div><div><dt>{{ t('workspace.taskAgentSpace.task_insight_output_tokens') }}</dt><dd>{{ number(usage.output_tokens) }}</dd></div><div><dt>{{ t('workspace.taskAgentSpace.task_insight_reasoning_tokens') }}</dt><dd>{{ number(usage.reasoning_tokens) }}</dd></div></dl></div>
        <p v-if="!entries.length" class="inspector-empty">{{ t('workspace.taskAgentSpace.task_insight_no_data') }}</p>
      </section>
      <section v-else-if="activeTab === 'context'" class="inspector-section"><div class="inspector-card"><h3>{{ t('workspace.taskAgentSpace.task_insight_context') }}</h3><p v-if="contextLoading">{{ t('workspace.taskAgentSpace.thinking') }}</p><template v-else-if="contextData?.context"><p>{{ contextData.context.estimates?.total !== null && contextData.context.estimates?.total !== undefined ? number(contextData.context.estimates.total) : t('workspace.taskAgentSpace.task_insight_unavailable') }} tokens</p><p v-if="contextData.context.limits?.contextWindow">{{ number(contextData.context.limits.contextWindow) }} context window</p><p v-if="contextData.compaction">{{ contextData.compaction.status }}</p></template><p v-else>{{ t('workspace.taskAgentSpace.task_insight_unavailable') }}</p></div></section>
      <section v-else-if="activeTab === 'timing'" class="inspector-section"><div class="inspector-card"><h3>{{ t('workspace.taskAgentSpace.task_insight_timing') }}</h3><p><Time /> {{ task?.created_at ? formatTaskTime(task.created_at, locale) : '—' }} → {{ task?.updated_at ? formatTaskTime(task.updated_at, locale) : '—' }}</p><strong class="timing-value">{{ duration }}</strong></div></section>
      <section v-else class="inspector-section"><div v-if="!(activeTab === 'timeline' ? entries : activeTab === 'tools' ? tools : subtasks).length" class="inspector-empty">{{ t('workspace.taskAgentSpace.task_insight_no_data') }}</div><article v-for="entry in (activeTab === 'timeline' ? entries : activeTab === 'tools' ? tools : subtasks)" :key="entry.id" class="inspector-row"><span class="inspector-row-icon"><Caution v-if="['error', 'failed', 'cancelled', 'unknown'].includes(entry.status)" /><Tool v-else-if="entry.kind === 'tool'" /><Robot v-else-if="entry.kind === 'sub_agent'" /><CheckOne v-else /></span><div><strong>{{ entry.tool_name || entry.kind.replaceAll('_', ' ') }}</strong><p>{{ entry.text || entry.display_name || statusText(entry) }}</p></div><time>{{ entry.created_at ? formatTaskTime(entry.created_at, locale) : '—' }}</time></article></section>
    </div>
  </aside>
</template>

<style scoped>
.task-inspector { position: absolute; z-index: 20; inset: 0 0 0 auto; display: flex; width: min(440px, 92vw); flex-direction: column; border-left: var(--light-border); background: var(--component-background); box-shadow: -12px 0 32px #00000012; }
.task-inspector.embedded { position: static; z-index: auto; width: 100%; height: 100%; min-height: 0; border-left: 0; box-shadow: none; }
.inspector-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 18px 18px 14px; border-bottom: var(--light-border); }
.inspector-title { display: flex; min-width: 0; align-items: flex-start; gap: 10px; }.inspector-title > svg { width: 20px; height: 20px; flex-shrink: 0; color: var(--color-primary); }.inspector-title h2 { margin: 0; font-size: 15px; }.inspector-title p { max-width: 270px; margin: 3px 0 0; overflow: hidden; color: var(--site-secondary-text-color); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.inspector-actions { display: flex; gap: 2px; }
.inspector-tabs { display: flex; gap: 2px; overflow-x: auto; padding: 8px 12px; border-bottom: var(--light-border); }.inspector-tabs button { flex: 0 0 auto; padding: 6px 8px; border: 0; border-radius: 6px; background: transparent; color: var(--site-secondary-text-color); cursor: pointer; font-size: 12px; }.inspector-tabs button.active { background: var(--gray-background); color: var(--site-text-color); font-weight: 600; }
.inspector-body { min-height: 0; flex: 1; overflow: auto; padding: 16px; }.inspector-section { display: flex; flex-direction: column; gap: 12px; }.inspector-metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }.inspector-metrics > div, .inspector-card { min-width: 0; padding: 12px; border: var(--light-border); border-radius: 8px; background: var(--gray-background); }.inspector-metrics span, .inspector-metrics small { display: block; color: var(--site-secondary-text-color); font-size: 11px; }.inspector-metrics strong { display: block; margin: 4px 0; font-size: 18px; font-variant-numeric: tabular-nums; }.inspector-metrics strong.danger { color: var(--error-color, #b4453c); }.inspector-card h3 { margin: 0 0 10px; font-size: 13px; }.inspector-card p { margin: 6px 0; color: var(--site-secondary-text-color); font-size: 12px; line-height: 1.6; }.inspector-card dl { display: grid; gap: 7px; margin: 0; }.inspector-card dl div { display: flex; justify-content: space-between; gap: 12px; font-size: 12px; }.inspector-card dt { color: var(--site-secondary-text-color); }.inspector-card dd { margin: 0; font-variant-numeric: tabular-nums; }.timing-value { display: block; font-size: 24px; font-variant-numeric: tabular-nums; }.inspector-empty { margin: 24px 0; color: var(--site-secondary-text-color); font-size: 13px; text-align: center; }.inspector-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: start; gap: 9px; padding: 9px 0; border-bottom: var(--light-border); }.inspector-row-icon { color: var(--site-secondary-text-color); }.inspector-row-icon svg { width: 15px; height: 15px; }.inspector-row strong { display: block; overflow-wrap: anywhere; font-size: 12px; font-weight: 600; }.inspector-row p { margin: 3px 0 0; overflow-wrap: anywhere; color: var(--site-secondary-text-color); font-size: 12px; line-height: 1.5; }.inspector-row time { color: var(--site-secondary-text-color); font-size: 10px; white-space: nowrap; }
</style>
