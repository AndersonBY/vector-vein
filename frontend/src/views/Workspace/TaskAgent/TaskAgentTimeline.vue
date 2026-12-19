<script setup>
import IconButton from '@/components/IconButton.vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import TextOutput from '@/components/TextOutput.vue'
import TaskAgentModelError from './TaskAgentModelError.vue'
import { commandStatus, isMcpUnknown, taskActivityRows, taskConversationRows, taskFullTimelineRows, toolDisplaySummary, toolStatusKey } from '@/utils/taskAgentTimeline'
import { formatTaskTime } from '@/utils/taskAgentPresentation'
import { taskModelFailure } from '@/utils/taskAgentErrors'
import { CheckOne, LoadingFour, Caution, Tool, Robot, Down, Copy } from '@/icons'
import TaskAgentReasoning from './TaskAgentReasoning.vue'
const props = defineProps({ entries: { type: Array, default: () => [] }, modelConfig: { type: Object, default: () => ({}) }, nested: Boolean, taskStatus: { type: String, default: '' }, cycleCount: { type: Number, default: 0 }, simplified: { type: Boolean, default: true } })
const emit = defineEmits(['result', 'preview', 'subtask', 'layout-interaction'])
const { t, te, locale } = useI18n()
const expanded = ref(new Set())
const copied = ref(null)
const historyExpanded = ref(new Map())
const collapsedCycles = ref(new Set())
const rows = computed(() => props.nested
  ? taskActivityRows(props.entries)
  : taskConversationRows(props.entries, { taskStatus: props.taskStatus }))
const fullRows = computed(() => taskFullTimelineRows(props.entries))
const followsWithActivity = (entry, index) => {
  const next = rows.value[index + 1]
  return entry.kind === 'assistant' && next?.kind === 'activity' && next.turn_id === entry.turn_id
    && entry.cycle === next.entries[0]?.cycle
}
// Historical segments remain collapsed in both timeline modes. The attention
// marker still surfaces failures without putting old reasoning back in view.
const historyIsExpanded = entry => historyExpanded.value.get(entry.id) ?? false
const toggleHistory = entry => {
  historyExpanded.value.set(entry.id, !historyIsExpanded(entry))
  emit('layout-interaction')
}
const cycleStatus = row => {
  const taskStatuses = new Set(['PENDING', 'PROCESSING', 'COMPLETED', 'FAILED', 'WAITING_FOR_USER', 'WAITING_FOR_APPROVAL', 'WAITING_FOR_WORKFLOW', 'PAUSED', 'INTERRUPTED', 'CANCELLED'])
  const explicit = row.entries.findLast(item => taskStatuses.has(String(item.status || '').toUpperCase()))
  if (explicit) return String(explicit.status).toUpperCase()
  return row.entries.some(item => running(item)) ? 'PROCESSING' : String(props.taskStatus || '').toUpperCase()
}
const cycleTitle = row => row.cycle == null
  ? t('workspace.taskAgentSpace.intermediate_steps')
  : t('workspace.taskAgentSpace.task_insight_cycle_number', { cycle: row.cycle })
const isCycleCollapsed = row => collapsedCycles.value.has(row.id)
const toggleCycle = row => {
  const next = new Set(collapsedCycles.value)
  if (next.has(row.id)) next.delete(row.id); else next.add(row.id)
  collapsedCycles.value = next
  emit('layout-interaction')
}
const title = item => item.display_name || (te('workspace.taskAgentSpace.tool_' + item.tool_name) ? t('workspace.taskAgentSpace.tool_' + item.tool_name) : item.tool_name)
const running = item => ['pending', 'running'].includes(item.status) || ['ADMITTED', 'DISPATCHING'].includes(item.mcp_run?.status) || ['running', 'stopping'].includes(commandStatus(item))
const failed = item => ['error', 'cancelled'].includes(item.status) || ['FAILED', 'CANCELLED'].includes(item.mcp_run?.status) || isMcpUnknown(item) || ['unknown', 'failed', 'timeout'].includes(commandStatus(item))
const toggle = id => {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  expanded.value = next
  emit('layout-interaction')
}
const activityText = row => {
  const operations = row.entries.filter(item => item.kind === 'tool')
  const errors = operations.filter(failed).length
  const active = operations.filter(running).length
  return t('workspace.taskAgentSpace.' + (errors ? 'activity_errors' : active ? 'activity_running' : 'activity_done'), { count: operations.length, errors, active })
}
const copy = async entry => {
  try { await navigator.clipboard.writeText(entry.text || ''); copied.value = entry.id } catch { copied.value = null }
}
</script>
<template>
  <div class="task-timeline">
    <div v-if="!simplified && !nested" class="full-cycle-timeline">
      <template v-for="row in fullRows" :key="row.id">
        <article v-if="row.kind !== 'cycle'" class="timeline-entry" :class="row.kind" :data-entry-id="row.id">
          <div v-if="row.kind === 'user'" class="message-content"><div class="user-text">{{ row.text }}</div></div>
          <div v-else-if="row.kind === 'question'" class="historical-question">{{ row.text }}</div>
        </article>
        <section v-else class="full-cycle-block" :data-cycle-id="row.id">
          <header class="full-cycle-header">
            <button type="button" class="full-cycle-toggle" :aria-expanded="!isCycleCollapsed(row)" @click="toggleCycle(row)">
              <Down :class="{ collapsed: isCycleCollapsed(row) }" />
              <strong>{{ cycleTitle(row) }}</strong>
              <span v-if="cycleStatus(row)" class="full-cycle-status">{{ t('workspace.taskAgentSpace.status_' + cycleStatus(row)) }}</span>
            </button>
            <time v-if="row.entries[0]?.created_at">{{ formatTaskTime(row.entries[0].created_at, locale) }}</time>
          </header>
          <div v-if="!isCycleCollapsed(row)" class="full-cycle-content">
            <template v-for="item in row.entries" :key="item.id">
              <div v-if="item.kind === 'reasoning'" class="full-reasoning-block">
                <TaskAgentReasoning :entry="item" @layout-interaction="emit('layout-interaction', $event)" />
              </div>
              <div v-else-if="item.kind === 'assistant' || item.kind === 'final'" class="full-assistant-block">
                <TextOutput :text="item.text" :show-copy="false" />
                <time v-if="item.created_at">{{ formatTaskTime(item.created_at, locale) }}</time>
              </div>
              <button v-else-if="item.kind === 'tool'" type="button" class="tool-row full-tool-row" @click="emit('result', item)">
                <Caution v-if="failed(item)" class="attention" /><LoadingFour v-else-if="running(item)" spin /><CheckOne v-else />
                <strong>{{ title(item) }}</strong><span class="tool-summary">{{ toolDisplaySummary(item) }}</span>
                <span v-if="failed(item)" class="attention">{{ t('workspace.taskAgentSpace.' + toolStatusKey(item)) }}</span><span class="open-detail">↗</span>
              </button>
              <button v-else-if="item.kind === 'sub_agent'" type="button" class="subtask-row" @click="emit('subtask', item)"><Robot /><span>{{ t('workspace.taskAgentSpace.sub_agent') }}</span><LoadingFour v-if="item.status === 'running'" spin /><span class="subtask-status">{{ t('workspace.taskAgentSpace.child_' + item.status) }}</span><span class="open-detail">↗</span></button>
              <TaskAgentModelError v-else-if="taskModelFailure(item)" :failure="taskModelFailure(item)" :model-config="modelConfig" />
              <a-alert v-else-if="item.kind === 'error'" type="error" show-icon :message="t('workspace.taskAgentSpace.status_FAILED')" :description="item.text" />
              <p v-else-if="item.kind === 'memory_compact_completed'" class="tool-note">{{ t('workspace.taskAgentSpace.context_compacted') }}</p>
              <p v-else-if="item.kind === 'run_cancelled'" class="tool-note">{{ t('workspace.taskAgentSpace.status_INTERRUPTED') }}</p>
            </template>
          </div>
        </section>
      </template>
    </div>
    <template v-if="simplified || nested">
    <article v-for="(entry, index) in rows" :key="entry.id" class="timeline-entry" :class="[entry.kind, { 'before-activity': followsWithActivity(entry, index) }]" :data-entry-id="entry.id">
      <template v-if="entry.kind === 'history'">
        <button type="button" class="history-disclosure" :aria-expanded="historyIsExpanded(entry)" @click="toggleHistory(entry)">
          <Down :class="{ collapsed: !historyIsExpanded(entry) }" /><span>{{ t('workspace.taskAgentSpace.intermediate_steps') }}</span>
          <Caution v-if="entry.attention" class="attention" />
          <small><span v-if="entry.duration">{{ t('workspace.taskAgentSpace.activity_duration', { seconds: entry.duration }) }}</span><span v-if="entry.cycles">{{ t('workspace.taskAgentSpace.activity_cycles', { count: entry.cycles }) }}</span></small>
        </button>
        <TaskAgentTimeline v-if="historyIsExpanded(entry)" class="history-content" :entries="entry.entries" :model-config="modelConfig" :simplified="simplified" nested @result="emit('result', $event)" @preview="emit('preview', $event)" @subtask="emit('subtask', $event)" @layout-interaction="emit('layout-interaction')" />
      </template>
      <template v-else-if="entry.kind === 'reasoning'">
        <TaskAgentReasoning :entry="entry" @layout-interaction="emit('layout-interaction', $event)" />
      </template>
      <template v-else-if="['user', 'assistant'].includes(entry.kind)">
        <div class="message-content"><div v-if="entry.kind === 'user'" class="user-text">{{ entry.text }}</div><TextOutput v-else :text="entry.text" :show-copy="false" /></div>
        <div v-if="entry.attachments?.length" class="attachments"><a-button v-for="file in entry.attachments" :key="file.path" size="small" @click="emit('preview', file.path)">{{ file.name }}</a-button></div>
        <div class="message-actions"><time>{{ formatTaskTime(entry.created_at, locale) }}</time><IconButton :aria-label="t('workspace.taskAgentSpace.copy_message')" @click="copy(entry)" size="small" :text="t('workspace.taskAgentSpace.copy_message')"><template #icon><CheckOne v-if="copied === entry.id" /><Copy v-else /></template></IconButton></div>
      </template>
      <template v-else-if="entry.kind === 'activity'">
        <button type="button" class="activity-summary" :aria-expanded="expanded.has(entry.id)" @click="toggle(entry.id)">
          <LoadingFour v-if="entry.entries.some(running)" spin /><Caution v-else-if="entry.entries.some(failed)" /><Tool v-else />
          <span class="activity-label">{{ !nested && entry.entries.some(running) ? t('workspace.taskAgentSpace.intermediate_steps') : activityText(entry) }}</span>
          <span v-if="!nested && entry.entries.some(running)" class="activity-meta"><strong>{{ taskStatus || 'PROCESSING' }}</strong><span>{{ t('workspace.taskAgentSpace.activity_cycles', { count: cycleCount || 1 }) }}</span></span>
          <time v-else>{{ formatTaskTime(entry.created_at, locale) }}</time><Down :class="{ rotated: expanded.has(entry.id) }" />
        </button>
        <div v-if="expanded.has(entry.id)" class="activity-items">
          <template v-for="item in entry.entries" :key="item.id">
            <TaskAgentReasoning v-if="item.kind === 'reasoning'" :entry="item" @layout-interaction="emit('layout-interaction', $event)" />
            <button v-else type="button" class="tool-row" @click="emit('result', item)">
              <Caution v-if="failed(item)" class="attention" /><LoadingFour v-else-if="running(item)" spin /><CheckOne v-else />
              <strong>{{ title(item) }}</strong><span class="tool-summary">{{ toolDisplaySummary(item) }}</span><span v-if="['error', 'cancelled'].includes(item.status) || ['FAILED', 'CANCELLED'].includes(item.mcp_run?.status)" class="attention">{{ t('workspace.taskAgentSpace.' + toolStatusKey(item)) }}</span><span v-else-if="isMcpUnknown(item)" class="attention">{{ t('workspace.taskAgentSpace.mcp_outcome_unknown') }}</span><span v-else-if="commandStatus(item) === 'unknown'" class="attention">{{ t('workspace.taskAgentSpace.command_unknown') }}</span><span class="open-detail">↗</span>
            </button>
          </template>
        </div>
      </template>
      <button v-else-if="entry.kind === 'sub_agent'" type="button" class="subtask-row" @click="emit('subtask', entry)"><Robot /><span>{{ t('workspace.taskAgentSpace.sub_agent') }}</span><LoadingFour v-if="entry.status === 'running'" spin /><span class="subtask-status">{{ t('workspace.taskAgentSpace.child_' + entry.status) }}</span><span class="open-detail">↗</span></button>
      <div v-else-if="entry.kind === 'question'" class="historical-question">{{ entry.text }}</div>
      <TaskAgentModelError v-else-if="taskModelFailure(entry)" :failure="taskModelFailure(entry)" :model-config="modelConfig" />
      <a-alert v-else-if="entry.kind === 'error'" type="error" show-icon :message="t('workspace.taskAgentSpace.status_FAILED')" :description="entry.text" />
      <p v-else-if="entry.kind === 'memory_compact_completed'" class="tool-note">{{ t('workspace.taskAgentSpace.context_compacted') }}</p>
      <p v-else-if="entry.kind === 'run_cancelled'" class="tool-note">{{ t('workspace.taskAgentSpace.status_INTERRUPTED') }}</p>
    </article>
    </template>
  </div>
</template>
<style scoped>
.task-timeline { display: flex; flex-direction: column; min-width: 0; padding: 0 24px; }
.full-cycle-timeline { display: flex; flex-direction: column; gap: 14px; }
.full-cycle-block { min-width: 0; border: var(--light-border); border-radius: 8px; background: var(--component-background); overflow: hidden; }
.full-cycle-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 38px; padding: 0 12px; border-bottom: var(--light-border); background: color-mix(in srgb, var(--component-background) 92%, var(--site-text-color)); color: var(--site-secondary-text-color); font-size: 12px; }
.full-cycle-header time { flex-shrink: 0; font-size: 11px; }
.full-cycle-toggle, .full-reasoning-toggle { display: inline-flex; align-items: center; gap: 7px; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; text-align: left; cursor: pointer; }
.full-cycle-toggle { color: var(--site-text-color); font-size: 13px; }
.full-cycle-toggle > svg, .full-reasoning-toggle > svg { width: 14px; height: 14px; flex-shrink: 0; }
.full-cycle-toggle .collapsed, .full-reasoning-toggle .collapsed { transform: rotate(-90deg); }
.full-cycle-status { padding: 2px 7px; border-radius: 999px; background: var(--more-hover-background); color: var(--site-secondary-text-color); font-size: 10px; font-weight: 500; }
.full-cycle-content { display: flex; flex-direction: column; gap: 8px; padding: 12px 14px 14px; }
.full-reasoning-block { padding: 2px 0 8px; border-bottom: var(--light-border); }
.full-reasoning-toggle { width: 100%; padding: 4px 0; color: var(--site-secondary-text-color); font-size: 12px; }
.full-assistant-block { min-width: 0; padding: 4px 0 8px; font-size: 14px; line-height: 1.75; }
.full-assistant-block > time { display: block; margin-top: 5px; color: var(--site-secondary-text-color); font-size: 11px; }
.full-tool-row { padding: 8px 10px; border: var(--light-border); }
.history-disclosure { display: flex; align-items: center; gap: 7px; width: 100%; min-height: 32px; padding: 4px 0; border: 0; border-bottom: var(--light-border); background: transparent; color: var(--site-secondary-text-color); text-align: left; cursor: pointer; font-size: 13px; }
.history-disclosure > svg { width: 14px; height: 14px; flex-shrink: 0; }.history-disclosure .collapsed { transform: rotate(-90deg); }.history-disclosure small { display: flex; gap: 9px; margin-left: auto; font-size: 11px; font-variant-numeric: tabular-nums; }.history-content { padding: 0 12px; }
.timeline-entry { min-width: 0; margin: 12px 0; overflow-wrap: anywhere; }
.timeline-entry.before-activity { position: relative; margin-bottom: 0; }
.timeline-entry.before-activity + .timeline-entry.activity { margin-top: 4px; }
.before-activity > .message-actions { position: absolute; bottom: 100%; right: 0; margin: 0; background: var(--component-background); }
.timeline-entry.user { align-self: flex-end; min-width: 300px; max-width: 70%; margin: 8px 0 54px auto; }
.user .message-content { width: max-content; max-width: 100%; min-width: 255px; padding: 12px 16px; border-radius: 18px 18px 4px 18px; background: linear-gradient(135deg, #95de64, #b7eb8f); color: #2f2f2f; box-shadow: 0 2px 8px #95de6433; }
.user-text { max-width: 100%; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; }
.message-content { min-width: 0; max-width: 100%; font-size: 14px; line-height: 1.75; overflow-wrap: anywhere; word-break: break-word; }
.message-content :deep(.markdown-body) { font-family: inherit; font-size: 14px; background: transparent; color: inherit; }
.message-content :deep(.markdown-body > :first-child) { margin-top: 0; }
.message-content :deep(.markdown-body > :last-child) { margin-bottom: 0; }
.user .message-content :deep(p:last-child) { margin-bottom: 0; }
.message-actions { display: flex; gap: 8px; align-items: center; margin-top: 6px; color: var(--site-secondary-text-color); font-size: 11px; }
.user .message-actions { justify-content: flex-end; }
.message-actions :deep(button) { display: grid; place-items: center; width: 26px; height: 26px; border: 0; border-radius: 4px; background: transparent; color: inherit; cursor: pointer; }
.attachments { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.activity-summary, .tool-row, .subtask-row { display: flex; align-items: center; gap: 8px; width: 100%; min-width: 0; padding: 7px 0; border: 0; background: transparent; color: var(--site-secondary-text-color); text-align: left; cursor: pointer; font-size: 13px; line-height: 1.5; }
.activity-label { flex: 1; }.activity-meta { display: flex; align-items: center; gap: 8px; margin-left: auto; font-size: 11px; white-space: nowrap; }.activity-meta strong { color: var(--site-secondary-text-color); font-size: 11px; font-weight: 500; }.activity-meta span { color: var(--site-secondary-text-color); }
.activity-summary time { font-size: 11px; visibility: hidden; }.activity-summary:hover time, .activity-summary:focus-visible time { visibility: visible; }
.activity-summary > svg, .tool-row > svg, .subtask-row > svg { flex-shrink: 0; width: 15px; height: 15px; }
.activity-summary .rotated { transform: rotate(180deg); }
.activity-items { padding-left: 14px; margin-left: 7px; border-left: var(--light-border); max-height: 340px; overflow: auto; overscroll-behavior: contain; }
.tool-row { padding: 8px; border-radius: 6px; }
.tool-row strong { flex-shrink: 0; font-size: 12px; font-weight: 500; color: var(--site-text-color); }
.tool-summary { min-width: 0; flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 12px; }
.open-detail { flex-shrink: 0; margin-left: auto; }
.subtask-row { padding: 10px 12px; border: var(--light-border); border-radius: 8px; }
.subtask-status { font-size: 12px; }
.tool-note { margin: 3px 8px 8px; font-size: 12px; color: var(--site-secondary-text-color); }
.attention { color: var(--error-color, #b65c26); }
.historical-question { padding: 10px 0; border-bottom: var(--light-border); font-size: 14px; white-space: pre-wrap; }
button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
@media (hover: hover) and (pointer: fine) {
  .message-actions { opacity: 0; pointer-events: none; }
  .timeline-entry:hover > .message-actions,
  .timeline-entry:focus-within > .message-actions { opacity: 1; pointer-events: auto; }
}
@media (hover: hover) and (pointer: fine) { .tool-row:hover, .message-actions :deep(button):hover, .subtask-row:hover { background: var(--more-hover-background); }.activity-summary:hover { color: var(--site-text-color); } }
.theme-dark .user .message-content { background: #263b32; color: #d5dfd9; box-shadow: inset 0 0 0 1px #3a5245; }
@media (max-width: 640px) { .task-timeline { padding: 0; }.timeline-entry.user { min-width: 0; max-width: 90%; }.user .message-content { min-width: 0; } }
</style>
