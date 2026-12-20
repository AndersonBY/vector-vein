<script setup>
import IconButton from '@/components/IconButton.vue'
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import TextOutput from '@/components/TextOutput.vue'
import TaskAgentModelError from './TaskAgentModelError.vue'
import {
  classifyToolOperation,
  commandStatus,
  formatInspectorDuration,
  isMcpUnknown,
  summarizeActivityGroup,
  taskActivityRows,
  taskConversationRows,
  taskFullTimelineRows,
  toolDisplaySummary,
  toolStatusKey,
} from '@/utils/taskAgentTimeline'
import { formatTaskTime } from '@/utils/taskAgentPresentation'
import { taskModelFailure } from '@/utils/taskAgentErrors'
import { CheckOne, LoadingFour, Caution, Error, Code, DocDetail, Search, Edit, Tool, Robot, User, Down, Right, Copy } from '@/icons'
import TaskAgentReasoning from './TaskAgentReasoning.vue'

const props = defineProps({
  entries: { type: Array, default: () => [] },
  modelConfig: { type: Object, default: () => ({}) },
  nested: Boolean,
  taskStatus: { type: String, default: '' },
  cycleCount: { type: Number, default: 0 },
  simplified: { type: Boolean, default: true },
})
const emit = defineEmits(['result', 'preview', 'subtask', 'layout-interaction'])
const { t, te, locale } = useI18n()

const tr = (key, zh, en, params = {}) => {
  const fullKey = `workspace.taskAgentSpace.${key}`
  if (te(fullKey)) return t(fullKey, params)
  let text = String(locale.value || '').startsWith('en') ? en : zh
  for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, String(v ?? ''))
  return text
}

const expanded = ref(new Set())
const copied = ref(null)
const historyExpanded = ref(new Map())
const collapsedCycles = ref(new Set())
const overflowBelow = reactive({})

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

const CATEGORY_ICONS = {
  command: Code,
  read: DocDetail,
  search: Search,
  edit: Edit,
  tool: Tool,
}

const SUBAGENT_TOOL_NAMES = new Set(['create_sub_task', 'sub_task_status', 'batch_sub_tasks'])

const toolSemanticIcon = item => {
  if (isMcpUnknown(item) || commandStatus(item) === 'unknown') return Caution
  if (failed(item)) return Error
  if (running(item)) return LoadingFour
  const name = String(item.tool_name || '').toLowerCase()
  if (SUBAGENT_TOOL_NAMES.has(name)) return Robot
  if (name === 'ask_user') return User
  return CATEGORY_ICONS[classifyToolOperation(item)] || Tool
}

const toolRowStateClass = item => {
  if (isMcpUnknown(item) || commandStatus(item) === 'unknown') return 'is-warning'
  if (failed(item)) return 'is-error'
  if (running(item)) return 'is-running'
  return ''
}

const activitySummaryMeta = entry => {
  const summary = summarizeActivityGroup(entry.entries)
  const nonZeroCategories = Object.entries(summary.counts).filter(([, count]) => count > 0)
  const dominantCategory = summary.activeItem
    ? classifyToolOperation(summary.activeItem)
    : (nonZeroCategories.length === 1 ? nonZeroCategories[0][0] : 'tool')
  const icon = summary.runningCount > 0
    ? LoadingFour
    : summary.errorCount > 0
      ? Caution
      : (CATEGORY_ICONS[dominantCategory] || Tool)

  const statChips = [
    { key: 'command', count: summary.counts.command, icon: Code, label: tr('activity_stat_command', '命令 {count} 次', '{count} command(s)', { count: summary.counts.command }) },
    { key: 'read', count: summary.counts.read, icon: DocDetail, label: tr('activity_stat_read', '读取 {count} 次', '{count} read(s)', { count: summary.counts.read }) },
    { key: 'search', count: summary.counts.search, icon: Search, label: tr('activity_stat_search', '检索 {count} 次', '{count} search(es)', { count: summary.counts.search }) },
    { key: 'edit', count: summary.counts.edit, icon: Edit, label: tr('activity_stat_edit', '编辑 {count} 次', '{count} edit(s)', { count: summary.counts.edit }) },
    { key: 'tool', count: summary.counts.tool, icon: Tool, label: tr('activity_stat_tool', '工具 {count} 次', '{count} tool call(s)', { count: summary.counts.tool }) },
  ].filter(chip => chip.count > 0)

  const activeTarget = summary.activeItem
    ? [title(summary.activeItem), toolDisplaySummary(summary.activeItem)].filter(Boolean).join(' · ')
    : ''

  const durationLabel = summary.totalDurationMs !== null ? formatInspectorDuration(summary.totalDurationMs) : ''

  return {
    summary,
    icon,
    spinning: summary.runningCount > 0,
    isError: summary.errorCount > 0,
    statChips,
    activeTarget,
    durationLabel,
  }
}

const activityText = (entry, summary) => {
  const toolCount = summary.toolCount
  const errors = summary.errorCount
  const active = summary.runningCount
  return t('workspace.taskAgentSpace.' + (errors ? 'activity_errors' : active ? 'activity_running' : 'activity_done'), { count: toolCount, errors, active })
}

const askUserChip = item => {
  if (item.tool_name !== 'ask_user') return null
  if (running(item)) return { label: tr('activity_ask_waiting', '等待回答', 'Awaiting answer'), tone: 'warning' }
  if (item.status === 'success') return { label: tr('activity_ask_answered', '已回答', 'Answered'), tone: 'success' }
  return null
}

const approvalChip = item => {
  const status = item.risk_review?.status
  if (!status) return null
  const key = `workspace.taskAgentSpace.risk_status_${status}`
  if (!te(key)) return null
  return {
    label: t(key),
    tone: status === 'approved' ? 'success' : status === 'manual' ? 'warning' : 'info',
  }
}

const toggle = id => {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id); else next.add(id)
  expanded.value = next
  emit('layout-interaction')
}

const updateActivityOverflow = (id, el) => {
  if (!el) return
  overflowBelow[id] = el.scrollHeight - el.clientHeight - el.scrollTop > 2
}

const setActivityItemsRef = (id, el) => {
  if (el) updateActivityOverflow(id, el)
  else delete overflowBelow[id]
}

const copy = async entry => {
  try { await navigator.clipboard.writeText(entry.text || ''); copied.value = entry.id } catch { copied.value = null }
}
</script>

<template>
  <div class="task-timeline">
    <div v-if="!simplified && !nested" class="full-cycle-timeline">
      <template v-for="row in fullRows" :key="row.id">
        <article
          v-if="row.kind !== 'cycle'"
          class="timeline-entry"
          :class="row.kind"
          :data-entry-id="row.id"
          :data-turn-id="row.kind === 'user' ? (row.turn_id || row.id) : undefined"
        >
          <template v-if="row.kind === 'user'">
            <div class="message-content"><div class="user-text">{{ row.text }}</div></div>
            <div v-if="row.attachments?.length" class="attachments">
              <a-button v-for="file in row.attachments" :key="file.path" size="small" class="attachment-chip" :title="file.name" @click="emit('preview', file.path)">
                <span class="attachment-chip-name">{{ file.name }}</span>
              </a-button>
            </div>
          </template>
          <div v-else-if="row.kind === 'question'" class="historical-question">{{ row.text }}</div>
        </article>
        <section v-else class="full-cycle-block" :data-cycle-id="row.id">
          <header class="full-cycle-header">
            <button type="button" class="full-cycle-toggle" :aria-expanded="!isCycleCollapsed(row)" @click="toggleCycle(row)">
              <Down class="chevron-icon" :class="{ collapsed: isCycleCollapsed(row) }" />
              <strong>{{ cycleTitle(row) }}</strong>
              <span v-if="cycleStatus(row)" class="full-cycle-status">{{ t('workspace.taskAgentSpace.status_' + cycleStatus(row)) }}</span>
            </button>
            <time v-if="row.entries[0]?.created_at" class="vv-tabular">{{ formatTaskTime(row.entries[0].created_at, locale) }}</time>
          </header>
          <div v-if="!isCycleCollapsed(row)" class="full-cycle-content">
            <template v-for="item in row.entries" :key="item.id">
              <div v-if="item.kind === 'reasoning'" class="full-reasoning-block">
                <TaskAgentReasoning :entry="item" @layout-interaction="emit('layout-interaction', $event)" />
              </div>
              <div v-else-if="item.kind === 'assistant' || item.kind === 'final'" class="full-assistant-block">
                <TextOutput :text="item.text" :show-copy="false" />
                <time v-if="item.created_at" class="vv-tabular">{{ formatTaskTime(item.created_at, locale) }}</time>
              </div>
              <button v-else-if="item.kind === 'tool'" type="button" class="tool-row full-tool-row" :class="toolRowStateClass(item)" @click="emit('result', item)">
                <component :is="toolSemanticIcon(item)" class="tool-lead-icon" :spin="running(item)" />
                <strong>{{ title(item) }}</strong>
                <span class="tool-summary" :title="toolDisplaySummary(item)">{{ toolDisplaySummary(item) }}</span>
                <span v-if="askUserChip(item)" class="inline-chip" :class="`tone-${askUserChip(item).tone}`">{{ askUserChip(item).label }}</span>
                <span v-else-if="approvalChip(item)" class="inline-chip" :class="`tone-${approvalChip(item).tone}`">{{ approvalChip(item).label }}</span>
                <span v-if="failed(item)" class="inline-chip tone-danger">{{ t('workspace.taskAgentSpace.' + toolStatusKey(item)) }}</span>
                <span v-if="Number.isFinite(item.duration_ms)" class="tool-duration vv-tabular">{{ formatInspectorDuration(item.duration_ms) }}</span>
                <Right class="open-detail" :size="13" />
              </button>
              <button v-else-if="item.kind === 'sub_agent'" type="button" class="subtask-row" @click="emit('subtask', item)">
                <Robot />
                <span>{{ t('workspace.taskAgentSpace.sub_agent') }}</span>
                <LoadingFour v-if="item.status === 'running'" spin />
                <span class="subtask-status">{{ t('workspace.taskAgentSpace.child_' + item.status) }}</span>
                <Right class="open-detail" :size="13" />
              </button>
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
      <article
        v-for="(entry, index) in rows"
        :key="entry.id"
        class="timeline-entry"
        :class="[entry.kind, { 'before-activity': followsWithActivity(entry, index) }]"
        :data-entry-id="entry.id"
        :data-turn-id="entry.kind === 'user' ? (entry.turn_id || entry.id) : undefined"
      >
        <template v-if="entry.kind === 'history'">
          <button type="button" class="history-disclosure" :aria-expanded="historyIsExpanded(entry)" @click="toggleHistory(entry)">
            <Down class="chevron-icon" :class="{ collapsed: !historyIsExpanded(entry) }" />
            <span>{{ t('workspace.taskAgentSpace.intermediate_steps') }}</span>
            <Caution v-if="entry.attention" class="attention" />
            <small class="vv-tabular">
              <span v-if="entry.duration">{{ t('workspace.taskAgentSpace.activity_duration', { seconds: entry.duration }) }}</span>
              <span v-if="entry.cycles">{{ t('workspace.taskAgentSpace.activity_cycles', { count: entry.cycles }) }}</span>
            </small>
          </button>
          <TaskAgentTimeline
            v-if="historyIsExpanded(entry)"
            class="history-content"
            :entries="entry.entries"
            :model-config="modelConfig"
            :simplified="simplified"
            nested
            @result="emit('result', $event)"
            @preview="emit('preview', $event)"
            @subtask="emit('subtask', $event)"
            @layout-interaction="emit('layout-interaction')"
          />
        </template>

        <template v-else-if="entry.kind === 'reasoning'">
          <TaskAgentReasoning :entry="entry" @layout-interaction="emit('layout-interaction', $event)" />
        </template>

        <template v-else-if="['user', 'assistant'].includes(entry.kind)">
          <div class="message-content">
            <div v-if="entry.kind === 'user'" class="user-text">{{ entry.text }}</div>
            <TextOutput v-else :text="entry.text" :show-copy="false" />
          </div>
          <div v-if="entry.attachments?.length" class="attachments">
            <a-button v-for="file in entry.attachments" :key="file.path" size="small" class="attachment-chip" :title="file.name" @click="emit('preview', file.path)">
              <span class="attachment-chip-name">{{ file.name }}</span>
            </a-button>
          </div>
          <div class="message-actions">
            <time class="vv-tabular">{{ formatTaskTime(entry.created_at, locale) }}</time>
            <IconButton :aria-label="t('workspace.taskAgentSpace.copy_message')" @click="copy(entry)" size="small" :text="t('workspace.taskAgentSpace.copy_message')">
              <template #icon><CheckOne v-if="copied === entry.id" /><Copy v-else /></template>
            </IconButton>
          </div>
        </template>

        <template v-else-if="entry.kind === 'activity'">
          <div
            v-for="meta in [activitySummaryMeta(entry)]"
            :key="entry.id"
            class="activity-row"
            :class="{ 'is-running': meta.spinning, 'has-errors': meta.isError, 'is-expanded': expanded.has(entry.id) }"
          >
            <button type="button" class="activity-summary" :aria-expanded="expanded.has(entry.id)" @click="toggle(entry.id)">
              <component :is="meta.icon" class="activity-lead-icon" :class="{ 'is-running-icon': meta.spinning, 'is-error-icon': meta.isError && !meta.spinning }" :spin="meta.spinning" />
              <span class="activity-label-wrap">
                <span class="activity-label" :class="{ 'is-sweeping': meta.spinning }">
                  {{ !nested && meta.spinning && meta.activeTarget ? meta.activeTarget : activityText(entry, meta.summary) }}
                </span>
                <span v-if="!nested && meta.spinning && meta.activeTarget && meta.summary.toolCount > 1" class="activity-subcount vv-tabular">
                  {{ activityText(entry, meta.summary) }}
                </span>
              </span>
              <span v-if="meta.statChips.length || meta.summary.errorCount > 0" class="activity-stat-chips">
                <span v-for="chip in meta.statChips" :key="chip.key" class="activity-stat-chip vv-tabular" :title="chip.label">
                  <component :is="chip.icon" :size="12" />
                  <span>{{ chip.count }}</span>
                </span>
                <span
                  v-if="meta.summary.errorCount > 0"
                  class="activity-stat-chip is-error vv-tabular"
                  :title="tr('activity_stat_error', '异常 {count} 项', '{count} error(s)', { count: meta.summary.errorCount })"
                >
                  <Error :size="12" />
                  <span>{{ meta.summary.errorCount }}</span>
                </span>
              </span>
              <span class="activity-right-meta">
                <span v-if="!nested && meta.spinning" class="activity-cycle-chip vv-tabular">
                  {{ t('workspace.taskAgentSpace.activity_cycles', { count: cycleCount || 1 }) }}
                </span>
                <span v-if="meta.durationLabel" class="activity-duration vv-tabular">{{ meta.durationLabel }}</span>
                <time v-else class="vv-tabular">{{ formatTaskTime(entry.created_at, locale) }}</time>
                <Down class="activity-chevron" :class="{ rotated: !expanded.has(entry.id) }" :size="13" />
              </span>
            </button>
            <div
              v-if="expanded.has(entry.id)"
              :ref="el => setActivityItemsRef(entry.id, el)"
              class="activity-items"
              :class="{ 'has-more-below': overflowBelow[entry.id] }"
              @scroll.passive="updateActivityOverflow(entry.id, $event.target)"
            >
              <template v-for="item in entry.entries" :key="item.id">
                <TaskAgentReasoning v-if="item.kind === 'reasoning'" :entry="item" @layout-interaction="emit('layout-interaction', $event)" />
                <button v-else type="button" class="tool-row" :class="toolRowStateClass(item)" @click="emit('result', item)">
                  <component :is="toolSemanticIcon(item)" class="tool-lead-icon" :spin="running(item)" />
                  <strong>{{ title(item) }}</strong>
                  <span class="tool-summary" :title="toolDisplaySummary(item)">{{ toolDisplaySummary(item) }}</span>
                  <span v-if="askUserChip(item)" class="inline-chip" :class="`tone-${askUserChip(item).tone}`">{{ askUserChip(item).label }}</span>
                  <span v-else-if="approvalChip(item)" class="inline-chip" :class="`tone-${approvalChip(item).tone}`">{{ approvalChip(item).label }}</span>
                  <span v-if="['error', 'cancelled'].includes(item.status) || ['FAILED', 'CANCELLED'].includes(item.mcp_run?.status)" class="inline-chip tone-danger">
                    {{ t('workspace.taskAgentSpace.' + toolStatusKey(item)) }}
                  </span>
                  <span v-else-if="isMcpUnknown(item)" class="inline-chip tone-warning">{{ t('workspace.taskAgentSpace.mcp_outcome_unknown') }}</span>
                  <span v-else-if="commandStatus(item) === 'unknown'" class="inline-chip tone-warning">{{ t('workspace.taskAgentSpace.command_unknown') }}</span>
                  <span v-if="Number.isFinite(item.duration_ms)" class="tool-duration vv-tabular">{{ formatInspectorDuration(item.duration_ms) }}</span>
                  <Right class="open-detail" :size="13" />
                </button>
              </template>
            </div>
          </div>
        </template>

        <button v-else-if="entry.kind === 'sub_agent'" type="button" class="subtask-row" @click="emit('subtask', entry)">
          <Robot />
          <span>{{ t('workspace.taskAgentSpace.sub_agent') }}</span>
          <LoadingFour v-if="entry.status === 'running'" spin />
          <span class="subtask-status">{{ t('workspace.taskAgentSpace.child_' + entry.status) }}</span>
          <Right class="open-detail" :size="13" />
        </button>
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
.full-cycle-block { min-width: 0; border: 1px solid var(--vv-border); border-radius: var(--vv-radius-sm); background: var(--vv-bg-surface); overflow: hidden; box-shadow: var(--vv-shadow-xs); }
.full-cycle-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 38px; padding: 0 12px; border-bottom: 1px solid var(--vv-border); background: var(--vv-bg-subtle); color: var(--vv-text-secondary); font-size: 12px; }
.full-cycle-header time { flex-shrink: 0; font-size: 11px; color: var(--vv-text-tertiary); }
.full-cycle-toggle, .full-reasoning-toggle { display: inline-flex; align-items: center; gap: 7px; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; text-align: left; cursor: pointer; }
.full-cycle-toggle { color: var(--vv-text); font-size: 13px; }
.full-cycle-toggle > svg, .full-reasoning-toggle > svg, .chevron-icon { width: 14px; height: 14px; flex-shrink: 0; transition: transform 180ms var(--ease-out); }
.full-cycle-toggle .collapsed, .full-reasoning-toggle .collapsed, .chevron-icon.collapsed { transform: rotate(-90deg); }
.full-cycle-status { padding: 2px 8px; border-radius: var(--vv-radius-pill); background: var(--vv-bg-hover); color: var(--vv-text-secondary); font-size: 10.5px; font-weight: 500; }
.full-cycle-content { display: flex; flex-direction: column; gap: 6px; padding: 12px 14px 14px; }
.full-reasoning-block { padding: 2px 0 8px; border-bottom: 1px solid var(--vv-border-subtle); }
.full-assistant-block { min-width: 0; padding: 4px 0 8px; font-size: 14px; line-height: 1.75; }
.full-assistant-block > time { display: block; margin-top: 5px; color: var(--vv-text-tertiary); font-size: 11px; }
.full-tool-row { padding: 8px 10px; border: 1px solid var(--vv-border); border-radius: var(--vv-radius-xs); background: var(--vv-bg-subtle); }

.history-disclosure { display: flex; align-items: center; gap: 7px; width: 100%; min-height: 32px; padding: 4px 0; border: 0; border-bottom: 1px solid var(--vv-border-subtle); background: transparent; color: var(--vv-text-secondary); text-align: left; cursor: pointer; font-size: 13px; transition: color 150ms var(--ease-out); }
.history-disclosure:hover { color: var(--vv-text); }
.history-disclosure small { display: flex; gap: 9px; margin-left: auto; font-size: 11px; color: var(--vv-text-tertiary); }
.history-content { padding: 2px 12px 0; }

.timeline-entry { min-width: 0; margin: 10px 0; overflow-wrap: anywhere; }
.timeline-entry.before-activity { position: relative; margin-bottom: 0; }
.timeline-entry.before-activity + .timeline-entry.activity { margin-top: 4px; }
.before-activity > .message-actions { position: absolute; bottom: 100%; right: 0; margin: 0; background: var(--vv-bg-surface); }
.timeline-entry.user { align-self: flex-end; min-width: min(300px, 100%); max-width: min(70%, 100%); margin: 8px 0 44px auto; }
.user .message-content { width: max-content; max-width: 100%; min-width: min(255px, 100%); margin-left: auto; padding: 12px 16px; border-radius: 16px 16px 4px 16px; background: linear-gradient(135deg, #95de64, #b7eb8f); color: #1f2937; box-shadow: 0 2px 10px rgba(149, 222, 100, 0.22); }
.user-text { max-width: 100%; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; }
.message-content { min-width: 0; max-width: 100%; font-size: 14px; line-height: 1.75; overflow-wrap: anywhere; word-break: break-word; }
.message-content :deep(.markdown-body) { font-family: inherit; font-size: 14px; background: transparent; color: inherit; }
.message-content :deep(.markdown-body > :first-child) { margin-top: 0; }
.message-content :deep(.markdown-body > :last-child) { margin-bottom: 0; }
.user .message-content :deep(p:last-child) { margin-bottom: 0; }
.message-actions { display: flex; gap: 8px; align-items: center; margin-top: 6px; color: var(--vv-text-tertiary); font-size: 11px; }
.user .message-actions { justify-content: flex-end; }
.message-actions :deep(button) { display: grid; place-items: center; width: 26px; height: 26px; border: 0; border-radius: var(--vv-radius-xs); background: transparent; color: inherit; cursor: pointer; }
.attachments { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; min-width: 0; max-width: 100%; }
.user .attachments { justify-content: flex-end; }
.attachment-chip { display: inline-flex; align-items: center; min-width: 0; max-width: min(340px, 100%); overflow: hidden; }
.attachment-chip :deep(> span),
.attachment-chip-name { display: block; min-width: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.activity-row { min-width: 0; padding: 2px 0; }
.activity-summary, .tool-row, .subtask-row { display: flex; align-items: center; gap: 8px; width: 100%; min-width: 0; padding: 6px 4px; border: 0; border-radius: var(--vv-radius-xs); background: transparent; color: var(--vv-text-secondary); text-align: left; cursor: pointer; font-size: 13px; line-height: 1.45; transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out); }
.activity-lead-icon, .tool-lead-icon, .subtask-row > svg { flex-shrink: 0; width: 15px; height: 15px; }
.activity-lead-icon.is-running-icon { color: var(--vv-accent); }
.activity-lead-icon.is-error-icon { color: var(--vv-danger); }
.activity-label-wrap { display: inline-flex; align-items: baseline; gap: 8px; flex: 1; min-width: 0; }
.activity-label { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; color: inherit; }
.activity-label.is-sweeping {
  background: linear-gradient(
    110deg,
    color-mix(in srgb, var(--vv-text) 52%, transparent) 0%,
    var(--vv-accent) 45%,
    color-mix(in srgb, var(--vv-text) 82%, transparent) 50%,
    var(--vv-accent) 55%,
    color-mix(in srgb, var(--vv-text) 52%, transparent) 100%
  );
  background-size: 200% 100%;
  background-clip: text;
  color: transparent;
  animation: vv-activity-sweep 1.6s linear infinite;
}
.activity-subcount { flex-shrink: 0; font-size: 11px; color: var(--vv-text-tertiary); font-weight: 400; }

.activity-stat-chips { display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0; }
.activity-stat-chip { display: inline-flex; align-items: center; gap: 3px; padding: 1px 6px; border-radius: var(--vv-radius-pill); background: var(--vv-bg-subtle); border: 1px solid var(--vv-border-subtle); color: var(--vv-text-secondary); font-size: 11px; font-weight: 500; line-height: 1.5; }
.activity-stat-chip.is-error { background: var(--vv-danger-soft); border-color: color-mix(in srgb, var(--vv-danger) 28%, transparent); color: var(--vv-danger); }

.activity-right-meta { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; flex-shrink: 0; color: var(--vv-text-tertiary); font-size: 11px; }
.activity-cycle-chip { padding: 1px 6px; border-radius: var(--vv-radius-pill); background: var(--vv-accent-soft); color: var(--vv-accent); font-size: 10.5px; font-weight: 600; }
.activity-duration { color: var(--vv-text-tertiary); font-size: 11px; white-space: nowrap; }
.activity-summary time { font-size: 11px; visibility: hidden; white-space: nowrap; }
.activity-summary:hover time, .activity-summary:focus-visible time { visibility: visible; }
.activity-chevron { flex-shrink: 0; color: var(--vv-text-tertiary); transition: transform 180ms var(--ease-out), color 150ms var(--ease-out); }
.activity-chevron.rotated { transform: rotate(-90deg); }

.activity-items { display: flex; flex-direction: column; gap: 2px; padding: 3px 0 3px 12px; margin: 2px 0 4px 10px; border-left: 1px solid var(--vv-border); max-height: 320px; overflow-y: auto; overscroll-behavior: contain; }
.activity-items.has-more-below { mask-image: linear-gradient(to bottom, #000 calc(100% - 34px), transparent); }

.tool-row { padding: 6px 8px; border-radius: var(--vv-radius-xs); font-size: 12.5px; }
.tool-row strong { flex-shrink: 0; font-size: 12px; font-weight: 600; color: var(--vv-text); }
.tool-row.is-running .tool-lead-icon { color: var(--vv-accent); }
.tool-row.is-error .tool-lead-icon { color: var(--vv-danger); }
.tool-row.is-warning .tool-lead-icon { color: var(--vv-warning); }
.tool-summary { min-width: 0; flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 12px; color: var(--vv-text-secondary); }
.tool-duration { flex-shrink: 0; font-size: 11px; color: var(--vv-text-tertiary); white-space: nowrap; }
.inline-chip { flex-shrink: 0; padding: 1px 6px; border-radius: var(--vv-radius-pill); font-size: 10.5px; font-weight: 500; white-space: nowrap; }
.inline-chip.tone-success { background: var(--vv-success-soft); color: var(--vv-success); }
.inline-chip.tone-warning { background: var(--vv-warning-soft); color: var(--vv-warning); }
.inline-chip.tone-danger { background: var(--vv-danger-soft); color: var(--vv-danger); }
.inline-chip.tone-info { background: var(--vv-info-soft); color: var(--vv-info); }
.open-detail { flex-shrink: 0; color: var(--vv-text-tertiary); opacity: 0.6; transition: transform 140ms var(--ease-out), opacity 140ms var(--ease-out); }
.tool-row:hover .open-detail, .subtask-row:hover .open-detail { opacity: 1; transform: translateX(2px); }

.subtask-row { padding: 9px 12px; border: 1px solid var(--vv-border); border-radius: var(--vv-radius-sm); background: var(--vv-bg-surface); }
.subtask-status { font-size: 12px; color: var(--vv-text-tertiary); }
.tool-note { margin: 3px 8px 8px; font-size: 12px; color: var(--vv-text-tertiary); }
.attention { color: var(--vv-warning); }
.historical-question { padding: 10px 0; border-bottom: 1px solid var(--vv-border); font-size: 14px; white-space: pre-wrap; }
button:focus-visible { outline: 2px solid var(--vv-accent); outline-offset: 2px; }

@keyframes vv-activity-sweep {
  from { background-position: 100% 0; }
  to { background-position: -100% 0; }
}

@media (hover: hover) and (pointer: fine) {
  .message-actions { opacity: 0; pointer-events: none; transition: opacity 140ms var(--ease-out); }
  .timeline-entry:hover > .message-actions,
  .timeline-entry:focus-within > .message-actions { opacity: 1; pointer-events: auto; }
  .tool-row:hover, .message-actions :deep(button):hover, .subtask-row:hover { background: var(--vv-bg-hover); }
  .activity-summary:hover { background: var(--vv-bg-hover); color: var(--vv-text); }
}

[data-theme="dark"] .user .message-content,
.theme-dark .user .message-content {
  background: #233830;
  color: #e2ece6;
  box-shadow: inset 0 0 0 1px rgba(134, 239, 172, 0.22);
}

@media (max-width: 640px) {
  .task-timeline { padding: 0; }
  .timeline-entry.user { min-width: 0; max-width: 90%; }
  .user .message-content { min-width: 0; }
  .activity-stat-chips { display: none; }
}

@media (prefers-reduced-motion: reduce) {
  .activity-label.is-sweeping {
    background: none;
    color: var(--vv-accent);
    animation: none;
  }
}
</style>
