<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { message as notice } from 'ant-design-vue'
import { v4 as uuidv4 } from 'uuid'
import IconButton from '@/components/IconButton.vue'
import {
  Caution,
  CheckOne,
  Close,
  Code,
  Copy,
  Data,
  Info,
  Left,
  MindMapping,
  OffScreenOne,
  RadarThree,
  Refresh,
  Right,
  Search,
  Setting,
  Time,
  Timeline,
} from '@/icons'
import { taskAgentAPI } from '@/api/taskAgent'
import { formatTaskTime } from '@/utils/taskAgentPresentation'
import {
  buildTaskInsightSummary,
  formatInspectorCompact,
  formatInspectorDuration,
  toolStatusKey,
} from '@/utils/taskAgentTimeline'
import {
  ALL_CONTEXT_CATEGORIES,
  CONTEXT_COLORS,
  buildCompactionComparisons,
  buildFallbackCompactionsFromDetail,
  buildFallbackRequestsFromDetail,
  compactionThresholds,
  computeCategoryDiff,
  computeRequestDeltas,
  contextDistribution,
  createInspectorTranslator,
  estimatedInput,
  inputUsage,
  requestKeyOf,
} from './inspector/overview.js'
import TaskInspectorTrend from './inspector/TaskInspectorTrend.vue'
import TaskInspectorComposition from './inspector/TaskInspectorComposition.vue'
import TaskInspectorTiming from './inspector/TaskInspectorTiming.vue'
import WorkspaceSubtaskTree from './components/WorkspaceSubtaskTree.vue'

const SETTINGS_STORAGE_KEY = 'vv.taskInspector.settings.v1'

const props = defineProps({
  detail: { type: Object, default: null },
  task: { type: Object, default: null },
  active: { type: Boolean, default: true },
  contextSnapshot: { type: Object, default: null },
  contextLoading: { type: Boolean, default: false },
  inspectorData: { type: Object, default: null },
})

const emit = defineEmits([
  'refresh',
  'refresh-context',
  'compact',
  'open-tool',
  'open-subtask',
  'open-turn',
])

const { t, te, locale } = useI18n()
const tr = createInspectorTranslator(t, te, locale)

function readSavedSettings() {
  if (typeof window === 'undefined' || !window.localStorage) {
    return { showThreshold: true, showMarkers: true }
  }
  try {
    const parsed = JSON.parse(window.localStorage.getItem(SETTINGS_STORAGE_KEY) || '{}')
    return {
      showThreshold: parsed.showThreshold !== false,
      showMarkers: parsed.showMarkers !== false,
    }
  } catch {
    return { showThreshold: true, showMarkers: true }
  }
}

function writeSavedSettings(next) {
  if (typeof window === 'undefined' || !window.localStorage) return
  try {
    window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(next))
  } catch {
    // Ignore storage quota or privacy-mode errors
  }
}

const savedSettings = readSavedSettings()
const activeTab = ref('overview')
const showThreshold = ref(savedSettings.showThreshold)
const showMarkers = ref(savedSettings.showMarkers)
const settingsOpen = ref(false)
const infoOpen = ref(false)

watch([showThreshold, showMarkers], ([nextThreshold, nextMarkers]) => {
  writeSavedSettings({ showThreshold: nextThreshold, showMarkers: nextMarkers })
})

function resetSettings() {
  showThreshold.value = true
  showMarkers.value = true
}

const contextPayload = ref(null)
const internalContextLoading = ref(false)
const contextError = ref(false)

const inspectorPayload = ref(null)
const inspectorLoading = ref(false)
const inspectorError = ref(false)
const readAt = ref(new Date().toISOString())

// Manual compaction state for Context tab top bar
const compacting = ref(false)
const compactionFeedback = ref('')

// Overview & Trend state
const trendMode = ref('total')
const chartRange = ref(null)
const sidebarSearch = ref('')
const selectedKey = ref('')
const selectedCycleKey = ref('')
const activeCompactionId = ref('')
const compactionDismissed = ref(false)

// Context Workbench state
const compareEnabled = ref(false)
const customBaselineKey = ref('')
const contextCategoryFilter = ref('all')
const contextItemSearch = ref('')
const openContextItems = ref([])

// Raw Messages Drawer state
const rawDrawerOpen = ref(false)
const rawDetailCache = ref({})
const rawLoading = ref(false)
const rawError = ref(false)

// Timeline state
const eventFilter = ref('all')
const eventSearch = ref('')
const cycleFilter = ref(null)
const selectedEvent = ref(null)

// Agents state
const selectedAgentId = ref('')

const navs = [
  { id: 'overview', icon: RadarThree },
  { id: 'timeline', icon: Timeline },
  { id: 'context', icon: Data },
  { id: 'agents', icon: MindMapping },
  { id: 'timing', icon: Time },
]

const activeTask = computed(() => props.task || props.detail?.task || null)
const taskId = computed(() => activeTask.value?.tid || props.detail?.task?.tid || '')
const effectiveContextPayload = computed(() => props.contextSnapshot || contextPayload.value)
const effectiveInspector = computed(() => props.inspectorData || inspectorPayload.value)
const isContextBusy = computed(() => Boolean(props.contextLoading || internalContextLoading.value))
const isAnyLoading = computed(() => Boolean(isContextBusy.value || inspectorLoading.value))

const summary = computed(() => buildTaskInsightSummary(props.detail, activeTask.value, effectiveContextPayload.value))

// Normalized requests & compactions (backend task_inspector preferred, honest detail.timeline fallback)
const allRequests = computed(() => {
  const backendReqs = effectiveInspector.value?.requests
  if (Array.isArray(backendReqs) && backendReqs.length > 0) {
    return backendReqs.map((req, idx) => ({
      ...req,
      key: requestKeyOf(req) || `req:${idx + 1}`,
      seq: req.seq ?? idx + 1,
    }))
  }
  return buildFallbackRequestsFromDetail(props.detail)
})

const allCompactions = computed(() => {
  const backendComps = effectiveInspector.value?.compactions
  if (Array.isArray(backendComps) && backendComps.length > 0) {
    return backendComps
  }
  return buildFallbackCompactionsFromDetail(props.detail, allRequests.value)
})

const dataSource = computed(() => {
  const src = effectiveInspector.value?.source
  if (src === 's1_ledger' || src === 'events') return src
  return allRequests.value.length > 0 ? 'events' : 'none'
})

const primaryRequests = computed(() => computeRequestDeltas(allRequests.value))
const hasRequestSeries = computed(() => primaryRequests.value.length > 0)

const compactionComparisons = computed(() => buildCompactionComparisons(allRequests.value, allCompactions.value))
const comparableCompactions = computed(() => compactionComparisons.value.filter(item => item.comparable))

const activeCompaction = computed(() => {
  if (activeCompactionId.value) {
    return compactionComparisons.value.find(item => item.id === activeCompactionId.value) || null
  }
  if (!compactionDismissed.value && comparableCompactions.value.length > 0) {
    return comparableCompactions.value.at(-1) || null
  }
  return null
})

const effectiveContextWindow = computed(() => (
  effectiveInspector.value?.context_window
  ?? summary.value.context.window
  ?? null
))

const effectiveThresholds = computed(() => compactionThresholds({
  compactionThreshold: summary.value.context.compactionThreshold,
  effectiveWindow: effectiveContextWindow.value && summary.value.context.outputReserve
    ? Math.max(0, effectiveContextWindow.value - summary.value.context.outputReserve)
    : null,
  contextWindow: effectiveContextWindow.value,
}))

const canLoadContext = computed(() => (
  Boolean(taskId.value)
  && !props.detail?.archived
  && !props.detail?.start_pending
  && activeTask.value?.status !== 'PENDING'
))

const contextNoticeKey = computed(() => {
  if (props.detail?.archived) return 'context_archived_note'
  if (props.detail?.start_pending || activeTask.value?.status === 'PENDING') return 'context_pending_note'
  if (contextError.value) return 'context_load_failed'
  return ''
})

// Formatting helpers
const formatCount = value => (typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString(locale.value) : '—')
const formatCompact = value => formatInspectorCompact(value)
const formatPercent = ratio => (typeof ratio === 'number' && Number.isFinite(ratio)
  ? new Intl.NumberFormat(locale.value, { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(ratio)
  : '—')
const formatSigned = value => (typeof value === 'number' && Number.isFinite(value)
  ? `${value > 0 ? '+' : value < 0 ? '−' : ''}${formatCompact(Math.abs(value))}`
  : '—')
const formatSignedCount = value => (typeof value === 'number' && Number.isFinite(value)
  ? `${value > 0 ? '+' : value < 0 ? '−' : ''}${formatCount(Math.abs(value))}`
  : '—')
const formatStamp = value => {
  if (!value) return '—'
  if (typeof value === 'number' && Number.isFinite(value)) {
    const ms = value > 1e12 ? value : value * 1000
    return formatTaskTime(new Date(ms).toISOString(), locale.value)
  }
  return formatTaskTime(value, locale.value)
}
const formatClock = value => {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString(locale.value, { hour12: false })
}
const formatDuration = ms => formatInspectorDuration(ms)

const toolLabel = item => (
  item?.display_name
  || item?.displayName
  || (item?.tool_name && te(`workspace.taskAgentSpace.tool_${item.tool_name}`)
    ? t(`workspace.taskAgentSpace.tool_${item.tool_name}`)
    : item?.tool_name || item?.toolName || tr('tools'))
)

const statusLabel = entry => {
  if (!entry) return '—'
  if (entry.kind === 'tool') {
    const key = `workspace.taskAgentSpace.${toolStatusKey(entry)}`
    if (te(key)) return t(key)
    if (entry.status === 'cancelled') return t('workspace.taskAgentSpace.status_INTERRUPTED')
    return entry.status || '—'
  }
  if (entry.kind === 'sub_agent') {
    const key = `workspace.taskAgentSpace.child_${entry.status}`
    return te(key) ? t(key) : (entry.status || '—')
  }
  if (entry.kind === 'memory_compact_completed') return entry.compaction_failed ? tr('compaction_failed') : tr('completed')
  if (entry.kind === 'memory_compact_started') return tr('compaction_started')
  if (entry.kind === 'context_compaction_failed') return tr('compaction_failed')
  if (entry.kind === 'run_cancelled') return t('workspace.taskAgentSpace.status_INTERRUPTED')
  if (entry.kind === 'error' || entry.kind === 'model_failure') return t('workspace.taskAgentSpace.status_FAILED')
  if (entry.status) {
    const statusKey = `workspace.taskAgentSpace.status_${String(entry.status).toUpperCase()}`
    if (te(statusKey)) return t(statusKey)
    return String(entry.status)
  }
  return entry.kind ? String(entry.kind).replaceAll('_', ' ') : '—'
}

const taskStatusLabel = status => {
  if (!status) return '—'
  const key = `workspace.taskAgentSpace.status_${status}`
  return te(key) ? t(key) : status
}

const entryDanger = entry => {
  if (!entry) return false
  if (entry.isFailed || entry.severity === 'danger') return true
  if (['error', 'model_failure', 'context_compaction_failed', 'run_cancelled'].includes(entry.kind)) return true
  if (entry.kind === 'memory_compact_completed' && entry.compaction_failed) return true
  return ['error', 'failed', 'cancelled', 'unknown'].includes(String(entry.status || '').toLowerCase())
}

const eventTitle = entry => {
  if (!entry) return '—'
  if (entry.kind === 'tool') return toolLabel(entry)
  if (entry.kind === 'sub_agent') return `${t('workspace.taskAgentSpace.sub_agent')} · ${entry.child_session_id || ''}`.replace(/ · $/, '')
  if (entry.kind === 'memory_compact_completed') return entry.compaction_failed ? tr('compaction_failed') : tr('compaction')
  if (entry.kind === 'memory_compact_started') return tr('compaction_started')
  if (entry.kind === 'context_compaction_failed') return tr('compaction_failed')
  if (entry.kind === 'run_cancelled') return t('workspace.taskAgentSpace.status_INTERRUPTED')
  if (entry.kind === 'error' || entry.kind === 'model_failure') {
    const category = entry.model_failure?.category || entry.modelFailure?.category
    if (category) {
      const titleKey = `workspace.taskAgentSpace.model_error_${category}_title`
      if (te(titleKey)) return t(titleKey)
      return `${t('workspace.taskAgentSpace.status_FAILED')} · ${category}`
    }
    return t('workspace.taskAgentSpace.status_FAILED')
  }
  if (entry.kind === 'model_success') return entry.operation || tr('requests')
  if (entry.kind === 'reasoning') return t('workspace.taskAgentSpace.ai_reasoning_timeline')
  if (entry.kind === 'assistant') return t('workspace.taskAgentSpace.task_insight_filter_message')
  if (entry.kind === 'question') return tr('question')
  return String(entry.kind || '').replaceAll('_', ' ')
}

const noteworthyTitle = item => {
  if (item.category === 'tool') return toolLabel(item)
  if (item.category === 'compaction') return item.severity === 'danger' ? tr('compaction_failed') : tr('compaction')
  if (item.category === 'sub_agent') return `${t('workspace.taskAgentSpace.sub_agent')} · ${item.childSessionId || ''}`.replace(/ · $/, '')
  return eventTitle(item.entry || item)
}

const noteworthySubtitle = item => {
  const parts = []
  if (item.created_at) parts.push(formatStamp(item.created_at))
  if (item.cycle != null) parts.push(tr('cycle_number', { cycle: item.cycle }))
  if (item.category === 'tool') {
    parts.push(statusLabel(item.entry))
    if (item.errorCode) parts.push(item.errorCode)
    if (item.summary) parts.push(item.summary)
  } else if (item.category === 'error') {
    if (item.modelFailure?.http_status) parts.push(`HTTP ${item.modelFailure.http_status}`)
    if (item.errorCode) parts.push(item.errorCode)
    if (item.text) parts.push(item.text.slice(0, 120))
  } else if (item.category === 'sub_agent') {
    parts.push(statusLabel(item.entry))
    if (item.text) parts.push(item.text.slice(0, 120))
  } else if (item.category === 'compaction') {
    parts.push(item.severity === 'danger' ? tr('compaction_failed') : tr('completed'))
  }
  return parts.filter(Boolean).join(' · ')
}

// Overview KPI rollups (combines summary + task_inspector ledger accurately)
const kpiRequestCount = computed(() => (
  hasRequestSeries.value ? primaryRequests.value.length : summary.value.requestCount
))

const kpiAuxiliaryCount = computed(() => (
  allRequests.value.filter(req => req.purpose && req.purpose !== 'primary').length
))

const kpiCumulativeInput = computed(() => {
  if (summary.value.usage.inputTokens !== null) return summary.value.usage.inputTokens
  const measured = allRequests.value.map(req => inputUsage(req).input).filter(v => v !== null)
  return measured.length ? measured.reduce((sum, v) => sum + v, 0) : null
})

const kpiCumulativeOutput = computed(() => {
  if (summary.value.usage.outputTokens !== null) return summary.value.usage.outputTokens
  const measured = allRequests.value.map(req => inputUsage(req).output).filter(v => v !== null)
  return measured.length ? measured.reduce((sum, v) => sum + v, 0) : null
})

const latestPrimaryRequest = computed(() => primaryRequests.value.at(-1) || null)

const kpiLatestContext = computed(() => {
  if (latestPrimaryRequest.value) {
    const dist = latestPrimaryRequest.value.distribution
    if (dist && dist.total > 0) {
      return {
        tokens: dist.total,
        source: dist.reported ? 'provider' : 'estimate',
      }
    }
  }
  return {
    tokens: summary.value.context.latestTokens,
    source: summary.value.context.latestSource,
  }
})

const kpiCompactionCount = computed(() => {
  const fromLedger = allCompactions.value.filter(c => c.status === 'completed').length
  return Math.max(fromLedger, summary.value.context.completedCompactionCount)
})

const kpiWallMs = computed(() => (
  props.detail?.timing?.task_wall_ms ?? summary.value.timing.wallMs
))

// Overview explorer selection (requests preferred, cycle rows fallback)
const filteredPrimaryRequests = computed(() => {
  const q = sidebarSearch.value.trim().toLowerCase()
  if (!q) return primaryRequests.value
  return primaryRequests.value.filter(row => (
    `#${row.seq} ${row.model || ''} ${row.cycle ?? ''} ${row.error_code || ''} ${formatClock(row.started_at)}`.toLowerCase().includes(q)
  ))
})

const filteredCycleRows = computed(() => {
  const q = sidebarSearch.value.trim().toLowerCase()
  if (!q) return summary.value.cycleRows
  return summary.value.cycleRows.filter(row => {
    const toolNames = row.entries.filter(item => item.kind === 'tool').map(item => `${toolLabel(item)} ${item.tool_name || ''}`).join(' ')
    return `${row.cycle} ${tr('cycle_number', { cycle: row.cycle })} ${toolNames}`.toLowerCase().includes(q)
  })
})

watch(allRequests, rows => {
  if (!rows.length) {
    selectedKey.value = ''
    return
  }
  if (!rows.some(row => requestKeyOf(row) === selectedKey.value)) {
    const lastPrimary = primaryRequests.value.at(-1)
    selectedKey.value = lastPrimary ? requestKeyOf(lastPrimary) : requestKeyOf(rows.at(-1))
  }
}, { immediate: true })

watch(() => summary.value.cycleRows, rows => {
  if (!rows.length) {
    selectedCycleKey.value = ''
    return
  }
  if (!rows.some(row => row.id === selectedCycleKey.value)) {
    selectedCycleKey.value = rows.at(-1).id
  }
}, { immediate: true })

const selectedPrimaryIndex = computed(() => primaryRequests.value.findIndex(row => requestKeyOf(row) === selectedKey.value))
const selectedPrimaryRequest = computed(() => (
  selectedPrimaryIndex.value >= 0
    ? primaryRequests.value[selectedPrimaryIndex.value]
    : latestPrimaryRequest.value
))

const selectedCycleIndex = computed(() => summary.value.cycleRows.findIndex(row => row.id === selectedCycleKey.value))
const selectedCycleRow = computed(() => (
  selectedCycleIndex.value >= 0
    ? summary.value.cycleRows[selectedCycleIndex.value]
    : summary.value.cycleRows.at(-1) || null
))

function stepOverviewSelection(delta) {
  if (hasRequestSeries.value) {
    const next = selectedPrimaryIndex.value + delta
    if (next >= 0 && next < primaryRequests.value.length) {
      selectedKey.value = requestKeyOf(primaryRequests.value[next])
    }
    return
  }
  const next = selectedCycleIndex.value + delta
  if (next >= 0 && next < summary.value.cycleRows.length) {
    selectedCycleKey.value = summary.value.cycleRows[next].id
  }
}

function selectRequestAndInspect(key, category = 'all') {
  if (key) selectedKey.value = key
  contextCategoryFilter.value = category
  activeTab.value = 'context'
}

function onCompositionCategorySelect(category) {
  contextCategoryFilter.value = category || 'all'
  activeTab.value = 'context'
}

function openCompactionComparison(comparison) {
  if (!comparison) return
  activeCompactionId.value = comparison.id
  compactionDismissed.value = false
  if (comparison.afterKey) selectedKey.value = comparison.afterKey
  activeTab.value = 'overview'
}

function dismissCompactionComparison() {
  activeCompactionId.value = ''
  compactionDismissed.value = true
}

function compareCompactionInContext(comparison) {
  if (!comparison) return
  if (comparison.afterKey) selectedKey.value = comparison.afterKey
  customBaselineKey.value = comparison.beforeKey || ''
  compareEnabled.value = Boolean(comparison.beforeKey)
  contextCategoryFilter.value = 'all'
  activeTab.value = 'context'
}

// Context Workbench computed state
const selectedWorkbenchRequest = computed(() => (
  allRequests.value.find(row => requestKeyOf(row) === selectedKey.value)
  || allRequests.value.at(-1)
  || null
))

const defaultPreviousRequest = computed(() => {
  const current = selectedWorkbenchRequest.value
  if (!current) return null
  const primary = primaryRequests.value
  const primaryIdx = primary.findIndex(row => requestKeyOf(row) === requestKeyOf(current))
  if (primaryIdx > 0) return primary[primaryIdx - 1]
  const allIdx = allRequests.value.findIndex(row => requestKeyOf(row) === requestKeyOf(current))
  return allIdx > 0 ? allRequests.value[allIdx - 1] : null
})

const baselineRequest = computed(() => {
  if (!compareEnabled.value) return null
  if (customBaselineKey.value) {
    const found = allRequests.value.find(row => requestKeyOf(row) === customBaselineKey.value)
    if (found && requestKeyOf(found) !== requestKeyOf(selectedWorkbenchRequest.value)) return found
  }
  return defaultPreviousRequest.value
})

const selectedWorkbenchDist = computed(() => contextDistribution(selectedWorkbenchRequest.value))
const selectedWorkbenchUsage = computed(() => inputUsage(selectedWorkbenchRequest.value))

const selectedCacheRate = computed(() => {
  const u = selectedWorkbenchUsage.value
  if (u.input !== null && u.input > 0 && u.cached !== null) {
    return formatPercent(u.cached / u.input)
  }
  return '—'
})

const workbenchCategoryDiff = computed(() => {
  if (!baselineRequest.value || !selectedWorkbenchRequest.value) return []
  return computeCategoryDiff(baselineRequest.value, selectedWorkbenchRequest.value)
})

const workbenchTotalDelta = computed(() => {
  if (!baselineRequest.value || !selectedWorkbenchRequest.value) return null
  const before = contextDistribution(baselineRequest.value).total
  const after = selectedWorkbenchDist.value.total
  return after - before
})

const workbenchCategoryCounts = computed(() => {
  const counts = { all: 0 }
  for (const cat of ALL_CONTEXT_CATEGORIES) counts[cat] = 0
  const items = Array.isArray(selectedWorkbenchRequest.value?.items) ? selectedWorkbenchRequest.value.items : []
  counts.all = items.length
  for (const item of items) {
    const cat = ALL_CONTEXT_CATEGORIES.includes(item.category) ? item.category : 'unclassified'
    counts[cat] = (counts[cat] || 0) + 1
  }
  return counts
})

const filteredContextItems = computed(() => {
  const items = Array.isArray(selectedWorkbenchRequest.value?.items) ? selectedWorkbenchRequest.value.items : []
  const q = contextItemSearch.value.trim().toLowerCase()
  const catFilter = contextCategoryFilter.value
  return items.filter(item => {
    if (catFilter !== 'all' && item.category !== catFilter) return false
    if (!q) return true
    const haystack = [
      item.role,
      item.category,
      item.tool_name,
      item.tool_call_id,
      item.preview,
    ].filter(Boolean).join(' ').toLowerCase()
    return haystack.includes(q)
  })
})

const workbenchRequestOptions = computed(() => allRequests.value.map(row => ({
  value: requestKeyOf(row),
  label: `#${row.seq} · ${row.model || tr('requests')} · ${formatCompact(inputUsage(row).input ?? estimatedInput(row))}`,
})))

function findToolForContextItem(item) {
  if (!item) return null
  if (item.tool_call_id) {
    const byId = summary.value.tools.find(tool => tool.tool_call_id === item.tool_call_id)
    if (byId) return byId
  }
  if (item.tool_name) {
    const byName = summary.value.tools.find(tool => tool.tool_name === item.tool_name)
    if (byName) return byName
  }
  return null
}

// Live Context Meter & Compact action
const liveContextMeter = computed(() => {
  const ctx = summary.value.context
  const used = ctx.latestTokens ?? kpiLatestContext.value.tokens
  const win = effectiveContextWindow.value
  const ratio = used !== null && win ? used / win : null
  const percent = ratio !== null ? Math.max(0, Math.min(100, ratio * 100)) : 0
  const thresholdPercent = ctx.compactionThreshold && win
    ? Math.max(0, Math.min(100, (ctx.compactionThreshold / win) * 100))
    : null
  return { used, win, ratio, percent, thresholdPercent, contextVersion: ctx.contextVersion }
})

const canManualCompact = computed(() => (
  Boolean(taskId.value)
  && !compacting.value
  && !props.detail?.archived
  && activeTask.value?.status !== 'PENDING'
))

async function triggerCompactContext() {
  emit('compact')
  const tid = taskId.value
  const version = liveContextMeter.value.contextVersion
  if (!tid || !version || compacting.value) return
  compacting.value = true
  compactionFeedback.value = ''
  try {
    const res = await taskAgentAPI('compact_context', {
      task_id: tid,
      action_id: uuidv4().replaceAll('-', ''),
      expected_context_version: version,
    })
    if (!alive || tid !== taskId.value) return
    if (res?.status === 200 && res?.data?.compaction?.accepted) {
      compactionFeedback.value = t('workspace.taskAgentSpace.context_compact_queued')
      emit('refresh')
      void loadContext()
      void loadInspector()
    } else if (res?.status === 409) {
      compactionFeedback.value = t('workspace.taskAgentSpace.context_compact_changed')
      void loadContext()
    } else {
      compactionFeedback.value = t('workspace.taskAgentSpace.context_compact_failed')
    }
  } catch {
    if (alive && tid === taskId.value) {
      compactionFeedback.value = t('workspace.taskAgentSpace.context_compact_failed')
    }
  } finally {
    if (alive && tid === taskId.value) {
      compacting.value = false
    }
  }
}

// Raw Messages Drawer
const activeRawDetail = computed(() => {
  const key = requestKeyOf(selectedWorkbenchRequest.value)
  if (!key) return null
  if (effectiveInspector.value?.selected_request_detail?.key === key) {
    return effectiveInspector.value.selected_request_detail
  }
  return rawDetailCache.value[key] || null
})

const formattedRawJson = computed(() => {
  if (!activeRawDetail.value) return ''
  try {
    return JSON.stringify(activeRawDetail.value, null, 2)
  } catch {
    return ''
  }
})

let rawSeq = 0

async function openRawMessagesDrawer() {
  const key = requestKeyOf(selectedWorkbenchRequest.value)
  if (!key) return
  rawDrawerOpen.value = true
  rawError.value = false
  if (activeRawDetail.value) return
  if (!taskId.value) return
  const seq = ++rawSeq
  const tid = taskId.value
  rawLoading.value = true
  try {
    const response = await taskAgentAPI('task_inspector', { task_id: tid, request_key: key })
    if (!alive || seq !== rawSeq || taskId.value !== tid) return
    if (response?.status === 200 && response?.data?.selected_request_detail) {
      rawDetailCache.value = {
        ...rawDetailCache.value,
        [key]: response.data.selected_request_detail,
      }
      rawError.value = false
    } else {
      rawError.value = true
    }
  } catch {
    if (alive && seq === rawSeq && taskId.value === tid) {
      rawError.value = true
    }
  } finally {
    if (alive && seq === rawSeq) {
      rawLoading.value = false
    }
  }
}

async function copyRawJson() {
  if (!formattedRawJson.value) return
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(formattedRawJson.value)
      notice.success(tr('copied'))
    } else {
      notice.error(tr('copy_failed'))
    }
  } catch {
    notice.error(tr('copy_failed'))
  }
}

// Timeline filtering & event inspection
const eventFilterOptions = computed(() => [
  { value: 'all', label: tr('filter_all') },
  { value: 'tool', label: tr('filter_tool') },
  { value: 'context', label: tr('filter_context') },
  { value: 'agent', label: tr('filter_agent') },
  { value: 'error', label: tr('filter_error') },
  { value: 'message', label: tr('filter_message') },
])

const matchesEventFilter = (entry, filter) => {
  if (filter === 'all') return true
  if (filter === 'tool') return entry.kind === 'tool' || entry.kind === 'approval_requested' || entry.kind === 'approval_resolved'
  if (filter === 'context') return ['memory_compact_started', 'memory_compact_completed', 'context_compaction_failed'].includes(entry.kind)
  if (filter === 'agent') return entry.kind === 'sub_agent'
  if (filter === 'error') return entryDanger(entry)
  if (filter === 'message') return ['assistant', 'reasoning', 'question', 'user'].includes(entry.kind)
  return true
}

const filteredTimeline = computed(() => {
  const query = eventSearch.value.trim().toLowerCase()
  return summary.value.timeline.filter(entry => {
    if (cycleFilter.value !== null && entry.cycle !== cycleFilter.value) return false
    if (!matchesEventFilter(entry, eventFilter.value)) return false
    if (!query) return true
    const haystack = [
      eventTitle(entry),
      entry.kind,
      entry.tool_name,
      entry.display_name,
      entry.error_code,
      entry.status,
      entry.text,
      entry.child_session_id,
    ].filter(Boolean).join(' ').toLowerCase()
    return haystack.includes(query)
  })
})

function inspectCycleInTimeline(cycle) {
  cycleFilter.value = cycle
  eventFilter.value = 'all'
  eventSearch.value = ''
  selectedEvent.value = null
  activeTab.value = 'timeline'
}

function focusNoteworthy(item) {
  if (item.category === 'compaction') {
    const matched = compactionComparisons.value.find(comp => (
      comp.id === item.id || (item.cycle != null && comp.cycle === item.cycle)
    )) || comparableCompactions.value.at(-1)
    if (matched) {
      openCompactionComparison(matched)
      return
    }
  }
  if (item.category === 'tool' && item.entry) {
    selectedEvent.value = item.entry
    cycleFilter.value = item.cycle
    eventFilter.value = 'all'
    eventSearch.value = ''
    activeTab.value = 'timeline'
    return
  }
  if (item.category === 'sub_agent' && item.entry) {
    selectedAgentId.value = item.childSessionId || ''
    activeTab.value = 'agents'
    return
  }
  selectedEvent.value = item.entry || null
  cycleFilter.value = null
  eventFilter.value = 'all'
  eventSearch.value = ''
  activeTab.value = 'timeline'
}

// Agents tab helpers
const selectedAgentLane = computed(() => (
  summary.value.agentLanes.find(lane => lane.id === selectedAgentId.value)
  || summary.value.agentLanes.find(lane => !lane.isParent)
  || summary.value.agentLanes[0]
  || null
))

const agentObservedByParent = computed(() => {
  const lane = selectedAgentLane.value
  if (!lane || lane.isParent) return false
  if (lane.entry?.isRunning) return false
  return Boolean(lane.finalOutput || lane.error || lane.endedAt)
})

const subtasksForTree = computed(() => summary.value.subtasks.map((child, idx) => ({
  ...child,
  title: child.title || child.agent_name || `${t('workspace.taskAgentSpace.sub_agent')} #${idx + 1}`,
})))

function onSubtaskTreeSelect(subtask) {
  const id = subtask?.child_session_id || subtask?.task_id || subtask?.id || ''
  if (id) selectedAgentId.value = id
  emit('open-subtask', subtask)
}

// API hydration with stale-response & unmount protection
let alive = true
let contextSeq = 0
let inspectorSeq = 0

async function loadContext() {
  const tid = taskId.value
  if (!alive || !tid || !canLoadContext.value || props.contextSnapshot) return false
  const seq = ++contextSeq
  internalContextLoading.value = true
  try {
    const response = await taskAgentAPI('task_context', { task_id: tid })
    if (!alive || seq !== contextSeq || taskId.value !== tid) return false
    if (response?.status === 200 && response?.data?.context) {
      contextPayload.value = response.data
      contextError.value = false
      readAt.value = new Date().toISOString()
      return true
    }
    contextError.value = true
    return false
  } catch {
    if (alive && seq === contextSeq && taskId.value === tid) {
      contextError.value = true
    }
    return false
  } finally {
    if (alive && seq === contextSeq) {
      internalContextLoading.value = false
    }
  }
}

async function loadInspector() {
  const tid = taskId.value
  if (!alive || !tid || props.inspectorData) return false
  const seq = ++inspectorSeq
  inspectorLoading.value = true
  try {
    const response = await taskAgentAPI('task_inspector', { task_id: tid })
    if (!alive || seq !== inspectorSeq || taskId.value !== tid) return false
    if (response?.status === 200 && response?.data) {
      inspectorPayload.value = response.data
      inspectorError.value = false
      readAt.value = new Date().toISOString()
      return true
    }
    inspectorError.value = true
    return false
  } catch {
    if (alive && seq === inspectorSeq && taskId.value === tid) {
      inspectorError.value = true
    }
    return false
  } finally {
    if (alive && seq === inspectorSeq) {
      inspectorLoading.value = false
    }
  }
}

function refreshAll() {
  emit('refresh')
  emit('refresh-context')
  readAt.value = new Date().toISOString()
  if (canLoadContext.value) void loadContext()
  if (taskId.value) void loadInspector()
}

watch(selectedKey, () => {
  openContextItems.value = []
  rawDrawerOpen.value = false
  if (customBaselineKey.value === selectedKey.value) {
    customBaselineKey.value = ''
  }
})

watch(taskId, () => {
  contextSeq++
  inspectorSeq++
  rawSeq++
  contextPayload.value = null
  contextError.value = false
  internalContextLoading.value = false
  inspectorPayload.value = null
  inspectorError.value = false
  inspectorLoading.value = false
  rawDetailCache.value = {}
  rawDrawerOpen.value = false
  selectedKey.value = ''
  selectedCycleKey.value = ''
  chartRange.value = null
  activeCompactionId.value = ''
  compactionDismissed.value = false
  compareEnabled.value = false
  customBaselineKey.value = ''
  contextCategoryFilter.value = 'all'
  contextItemSearch.value = ''
  openContextItems.value = []
  selectedEvent.value = null
  cycleFilter.value = null
  eventFilter.value = 'all'
  eventSearch.value = ''
  sidebarSearch.value = ''
  selectedAgentId.value = ''
  compactionFeedback.value = ''
  readAt.value = new Date().toISOString()
  if (props.active) {
    if (canLoadContext.value) void loadContext()
    if (taskId.value) void loadInspector()
  }
}, { immediate: true })

watch(() => props.active, isActive => {
  if (!isActive) return
  if (canLoadContext.value && !contextPayload.value && !internalContextLoading.value) {
    void loadContext()
  }
  if (taskId.value && !inspectorPayload.value && !inspectorLoading.value && !props.inspectorData) {
    void loadInspector()
  }
})

watch(() => [props.detail?.token_usage?.reported_calls, activeTask.value?.status], () => {
  readAt.value = new Date().toISOString()
  if (!props.active) return
  const liveCalls = contextPayload.value?.token_usage?.reported_calls ?? -1
  const nextCalls = props.detail?.token_usage?.reported_calls ?? 0
  if (canLoadContext.value && !internalContextLoading.value && (!contextPayload.value || nextCalls > liveCalls)) {
    void loadContext()
  }
  if (taskId.value && !inspectorLoading.value && !props.inspectorData) {
    const loadedCalls = inspectorPayload.value?.requests?.length ?? -1
    if (!inspectorPayload.value || nextCalls > loadedCalls) {
      void loadInspector()
    }
  }
})

onBeforeUnmount(() => {
  alive = false
  contextSeq++
  inspectorSeq++
  rawSeq++
})

defineExpose({
  activeTab,
  summary,
  contextPayload,
  inspectorPayload,
  contextLoading: isContextBusy,
  contextError,
  trendMode,
  selectedKey,
  eventFilter,
  cycleFilter,
  showThreshold,
  showMarkers,
  loadContext,
  loadInspector,
  refreshAll,
})
</script>

<template>
  <section class="task-inspector" aria-live="polite" data-test="task-inspector">
    <header class="inspector-header">
      <div class="inspector-mark" aria-hidden="true"><RadarThree :size="19" /></div>
      <div class="inspector-heading-main">
        <div class="heading-title-row">
          <h2>{{ tr('title') }}</h2>
          <span v-if="dataSource !== 'none'" class="source-pill">
            {{ tr(dataSource === 's1_ledger' ? 'source_s1_ledger' : 'source_events') }}
          </span>
        </div>
        <p :title="activeTask?.title">{{ activeTask?.title || tr('subtitle') }}</p>
      </div>
      <div class="inspector-header-actions">
        <span class="inspector-freshness vv-mono">{{ tr('read_at', { time: formatClock(readAt) }) }}</span>
        <IconButton size="small" :text="tr('data_info')" :aria-label="tr('data_info')" @click="infoOpen = true">
          <template #icon><Info :size="16" /></template>
        </IconButton>
        <IconButton size="small" :text="tr('settings_title')" :aria-label="tr('settings_title')" @click="settingsOpen = true">
          <template #icon><Setting :size="16" /></template>
        </IconButton>
        <IconButton size="small" :loading="isAnyLoading" :text="tr('refresh')" :aria-label="tr('refresh')" @click="refreshAll">
          <template #icon><Refresh :size="16" /></template>
        </IconButton>
      </div>
    </header>

    <nav class="inspector-nav" :aria-label="tr('title')">
      <button
        v-for="item in navs"
        :key="item.id"
        type="button"
        :class="{ selected: activeTab === item.id }"
        :aria-current="activeTab === item.id ? 'page' : undefined"
        :data-inspector-view="item.id"
        @click="activeTab = item.id"
      >
        <component :is="item.icon" :size="15" />
        <span>{{ tr(item.id) }}</span>
      </button>
    </nav>

    <main class="inspector-content">
      <!-- OVERVIEW -->
      <section v-if="activeTab === 'overview'" class="inspector-section" :aria-label="tr('overview')">
        <div class="inspector-metrics vv-tabular">
          <div>
            <span>{{ tr('duration') }}</span>
            <strong class="vv-mono">{{ formatDuration(kpiWallMs) }}</strong>
            <small>{{ tr('wall_clock_detail') }}</small>
          </div>
          <div>
            <span>{{ tr('requests') }}</span>
            <strong class="vv-mono">{{ formatCount(kpiRequestCount) }}</strong>
            <small>
              {{ formatCount(summary.cycleCount) }} {{ tr('cycles') }}
              <template v-if="kpiAuxiliaryCount > 0"> · +{{ kpiAuxiliaryCount }}</template>
              <template v-if="summary.usage.cacheMissingCalls > 0"> · {{ t('workspace.taskAgentSpace.context_cache_partial') }}</template>
            </small>
          </div>
          <div>
            <span>{{ tr('cumulative_input') }}</span>
            <strong class="vv-mono">{{ formatCompact(kpiCumulativeInput) }}</strong>
            <small>
              {{ tr('output_summary', { output: formatCompact(kpiCumulativeOutput) }) }}
              <template v-if="summary.usage.cacheHitRate !== null"> · {{ tr('cache_hit_short', { rate: formatPercent(summary.usage.cacheHitRate) }) }}</template>
            </small>
          </div>
          <div>
            <span>{{ tr('latest_context') }}</span>
            <strong class="vv-mono">
              {{ formatCompact(kpiLatestContext.tokens) }}
              <small v-if="effectiveContextWindow"> / {{ formatCompact(effectiveContextWindow) }}</small>
            </strong>
            <small>
              {{ kpiLatestContext.source === 'provider'
                ? tr('provider_input')
                : kpiLatestContext.source === 'estimate'
                  ? tr('current_estimate_source')
                  : kpiLatestContext.source === 'last_request'
                    ? tr('last_request_source')
                    : tr('unavailable') }}
              · {{ tr('compaction_count', { count: kpiCompactionCount }) }}
            </small>
          </div>
        </div>

        <div class="overview-facts vv-tabular">
          <span>{{ tr('cycles') }} <b class="vv-mono">{{ formatCount(summary.cycleCount) }}</b></span>
          <span>{{ tr('tool_count') }} <b class="vv-mono">{{ formatCount(summary.tools.length) }}</b></span>
          <span>{{ tr('subtask_count') }} <b class="vv-mono">{{ formatCount(summary.subtasks.length) }}</b></span>
          <span>{{ tr('failure_count') }} <b class="vv-mono" :class="{ danger: summary.failureCount > 0 }">{{ formatCount(summary.failureCount) }}</b></span>
          <span v-if="summary.usage.totalTokens !== null">{{ tr('total_tokens') }} <b class="vv-mono">{{ formatCompact(summary.usage.totalTokens) }}</b></span>
          <span v-if="effectiveInspector?.model || activeTask?.model">Model <b class="vv-mono">{{ effectiveInspector?.model || activeTask?.model }}</b></span>
        </div>

        <div class="overview-explorer" :class="{ 'has-items': hasRequestSeries || summary.cycleRows.length > 0 }">
          <aside
            v-if="hasRequestSeries || summary.cycleRows.length > 0"
            class="overview-sidebar"
            :aria-label="tr(hasRequestSeries ? 'select_request' : 'select_cycle')"
          >
            <div class="overview-sidebar-heading">
              <strong>{{ tr(hasRequestSeries ? 'select_request' : 'select_cycle') }}</strong>
              <span class="vv-mono">{{ formatCount(hasRequestSeries ? primaryRequests.length : summary.cycleRows.length) }}</span>
            </div>
            <a-input
              v-model:value="sidebarSearch"
              size="small"
              allow-clear
              class="overview-sidebar-search"
              :placeholder="tr(hasRequestSeries ? 'search_requests' : 'search_cycles')"
              :aria-label="tr(hasRequestSeries ? 'search_requests' : 'search_cycles')"
            >
              <template #prefix><Search :size="13" class="search-prefix-icon" /></template>
            </a-input>

            <div class="overview-sidebar-scroll">
              <template v-if="hasRequestSeries">
                <button
                  v-for="row in filteredPrimaryRequests"
                  :key="row.key"
                  type="button"
                  class="overview-sidebar-row"
                  :class="{ selected: selectedKey === row.key }"
                  :aria-current="selectedKey === row.key ? 'true' : undefined"
                  @click="selectedKey = row.key"
                >
                  <span class="sidebar-row-top">
                    <strong>#{{ row.seq }}</strong>
                    <span class="vv-mono" :class="{ danger: row.outcome === 'failed' }">
                      {{ formatCompact(row.inputTokens ?? row.estimatedTokens) }}
                      <em v-if="row.inputTokens === null && row.estimatedTokens !== null" class="est-badge">{{ tr('estimated') }}</em>
                    </span>
                  </span>
                  <span class="sidebar-row-sub">{{ row.model || tr('requests') }}</span>
                  <span class="sidebar-row-meta vv-mono">
                    {{ formatClock(row.started_at) }}
                    <template v-if="row.cycle != null"> · {{ tr('cycle_number', { cycle: row.cycle }) }}</template>
                  </span>
                </button>
                <p v-if="!filteredPrimaryRequests.length" class="inspector-empty compact">{{ tr('no_matching_items') }}</p>
              </template>

              <template v-else>
                <button
                  v-for="row in filteredCycleRows"
                  :key="row.id"
                  type="button"
                  class="overview-sidebar-row"
                  :class="{ selected: selectedCycleKey === row.id }"
                  :aria-current="selectedCycleKey === row.id ? 'true' : undefined"
                  @click="selectedCycleKey = row.id"
                >
                  <span class="sidebar-row-top">
                    <strong>{{ tr('cycle_number', { cycle: row.cycle }) }}</strong>
                    <span class="vv-mono" :class="{ danger: row.errorCount > 0 }">
                      {{ row.toolCount }} {{ tr('tools') }}<template v-if="row.errorCount"> · !{{ row.errorCount }}</template>
                    </span>
                  </span>
                  <span class="sidebar-row-meta vv-mono">
                    {{ formatClock(row.startedAt) }}
                    <template v-if="row.toolDurationMs != null"> · {{ formatDuration(row.toolDurationMs) }}</template>
                  </span>
                </button>
                <p v-if="!filteredCycleRows.length" class="inspector-empty compact">{{ tr('no_matching_items') }}</p>
              </template>
            </div>
          </aside>

          <div class="overview-detail">
            <div class="surface-panel">
              <TaskInspectorTrend
                v-model:mode="trendMode"
                v-model:range="chartRange"
                :requests="primaryRequests"
                :cycle-rows="summary.cycleRows"
                :selected-key="hasRequestSeries ? selectedKey : selectedCycleKey"
                :thresholds="effectiveThresholds"
                :compaction-comparisons="compactionComparisons"
                :show-threshold="showThreshold"
                :show-markers="showMarkers"
                :active="active && activeTab === 'overview'"
                :total-reported-calls="summary.requestCount"
                @select-request="key => { selectedKey = key }"
                @select-cycle="id => { selectedCycleKey = id }"
                @inspect-compaction="openCompactionComparison"
              />
            </div>

            <!-- Selected request/cycle strip -->
            <div v-if="hasRequestSeries ? selectedPrimaryRequest : selectedCycleRow" class="selected-strip" role="status">
              <template v-if="hasRequestSeries && selectedPrimaryRequest">
                <strong class="vv-mono">#{{ selectedPrimaryRequest.seq }}</strong>
                <span>{{ selectedPrimaryRequest.model || tr('requests') }}</span>
                <span class="vv-mono">{{ formatClock(selectedPrimaryRequest.started_at) }}</span>
                <span>
                  {{ tr(selectedPrimaryRequest.inputTokens !== null ? 'provider_input' : 'estimated_context') }}
                  <b class="vv-mono">{{ formatCompact(selectedPrimaryRequest.inputTokens ?? selectedPrimaryRequest.estimatedTokens) }}</b>
                </span>
                <span v-if="selectedPrimaryRequest.duration_ms != null" class="vv-mono">
                  {{ formatDuration(selectedPrimaryRequest.duration_ms) }}
                </span>
              </template>
              <template v-else-if="selectedCycleRow">
                <strong>{{ tr('cycle_number', { cycle: selectedCycleRow.cycle }) }}</strong>
                <span class="vv-mono">{{ formatClock(selectedCycleRow.startedAt) }}</span>
                <span>{{ tr('tool_count') }} <b class="vv-mono">{{ selectedCycleRow.toolCount }}</b></span>
                <span v-if="selectedCycleRow.errorCount" class="danger">{{ tr('failure_count') }} <b class="vv-mono">{{ selectedCycleRow.errorCount }}</b></span>
                <span v-if="selectedCycleRow.toolDurationMs != null" class="vv-mono">{{ formatDuration(selectedCycleRow.toolDurationMs) }}</span>
              </template>

              <div class="stepper">
                <IconButton
                  size="small"
                  :disabled="hasRequestSeries ? selectedPrimaryIndex <= 0 : selectedCycleIndex <= 0"
                  :text="tr('previous_item')"
                  :aria-label="tr('previous_item')"
                  @click="stepOverviewSelection(-1)"
                >
                  <template #icon><Left :size="14" /></template>
                </IconButton>
                <IconButton
                  size="small"
                  :disabled="hasRequestSeries
                    ? (selectedPrimaryIndex < 0 || selectedPrimaryIndex >= primaryRequests.length - 1)
                    : (selectedCycleIndex < 0 || selectedCycleIndex >= summary.cycleRows.length - 1)"
                  :text="tr('next_item')"
                  :aria-label="tr('next_item')"
                  @click="stepOverviewSelection(1)"
                >
                  <template #icon><Right :size="14" /></template>
                </IconButton>
              </div>
              <button
                type="button"
                class="strip-link"
                @click="hasRequestSeries
                  ? selectRequestAndInspect(selectedPrimaryRequest?.key)
                  : inspectCycleInTimeline(selectedCycleRow.cycle)"
              >
                <span>{{ hasRequestSeries ? tr('inspect_context') : tr('view_cycle_events') }}</span>
                <Right :size="13" />
              </button>
            </div>

            <!-- Compaction Before-vs-After Comparison Card -->
            <section v-if="activeCompaction && activeCompaction.comparable" class="compaction-comparison surface-panel">
              <div class="inspector-section-title">
                <div class="compaction-title-group">
                  <h3>{{ tr('inspect_compaction') }}</h3>
                  <span v-if="activeCompaction.savedTokens !== null" class="saved-pill vv-mono" :class="{ positive: activeCompaction.savedTokens > 0 }">
                    {{ activeCompaction.savedTokens > 0
                      ? tr('compaction_saved', {
                          tokens: formatCompact(activeCompaction.savedTokens),
                          percent: formatPercent(activeCompaction.savedRatio),
                        })
                      : formatSigned(activeCompaction.deltaTokens) }}
                  </span>
                </div>
                <IconButton size="small" :text="tr('close_detail')" :aria-label="tr('close_detail')" @click="dismissCompactionComparison">
                  <template #icon><Close :size="14" /></template>
                </IconButton>
              </div>

              <div class="comparison-sides">
                <div class="comparison-side">
                  <span class="side-eyebrow">{{ tr('compaction_before') }} · #{{ activeCompaction.beforeRequest.seq }}</span>
                  <strong class="vv-mono">{{ formatCount(activeCompaction.beforeTokens) }}</strong>
                  <small class="vv-mono">
                    {{ tr('cached_input') }} {{ formatCount(inputUsage(activeCompaction.beforeRequest).cached) }}
                    · {{ tr('uncached_input') }} {{ formatCount(inputUsage(activeCompaction.beforeRequest).uncached) }}
                  </small>
                  <div class="inspector-composition" aria-hidden="true">
                    <span
                      v-for="cat in activeCompaction.beforeDistribution.categories"
                      :key="cat"
                      :style="{
                        width: `${activeCompaction.beforeDistribution.total > 0 ? ((activeCompaction.beforeDistribution.parts[cat] || 0) / activeCompaction.beforeDistribution.total) * 100 : 0}%`,
                        background: CONTEXT_COLORS[cat],
                      }"
                    />
                  </div>
                </div>
                <div class="comparison-side">
                  <span class="side-eyebrow">{{ tr('compaction_after') }} · #{{ activeCompaction.afterRequest.seq }}</span>
                  <strong class="vv-mono">{{ formatCount(activeCompaction.afterTokens) }}</strong>
                  <small class="vv-mono">
                    {{ tr('cached_input') }} {{ formatCount(inputUsage(activeCompaction.afterRequest).cached) }}
                    · {{ tr('uncached_input') }} {{ formatCount(inputUsage(activeCompaction.afterRequest).uncached) }}
                  </small>
                  <div class="inspector-composition" aria-hidden="true">
                    <span
                      v-for="cat in activeCompaction.afterDistribution.categories"
                      :key="cat"
                      :style="{
                        width: `${activeCompaction.afterDistribution.total > 0 ? ((activeCompaction.afterDistribution.parts[cat] || 0) / activeCompaction.afterDistribution.total) * 100 : 0}%`,
                        background: CONTEXT_COLORS[cat],
                      }"
                    />
                  </div>
                </div>
              </div>

              <p class="compaction-delta-line">
                {{ tr('adjacent_request_delta') }}:
                <b class="vv-mono">{{ formatSignedCount(activeCompaction.deltaTokens) }}</b>
                <template v-if="activeCompaction.replacedMessageCount != null">
                  · {{ tr('replaced_messages', { count: activeCompaction.replacedMessageCount }) }}
                </template>
              </p>
              <div v-if="activeCompaction.categoryDiff.some(d => d.delta !== 0)" class="compaction-cat-deltas">
                <span
                  v-for="row in activeCompaction.categoryDiff.filter(d => d.delta !== 0)"
                  :key="row.category"
                  class="compaction-cat-chip"
                >
                  <i :style="{ background: row.color }"></i>
                  <span>{{ tr(`category_${row.category}`) }}</span>
                  <b class="vv-mono" :class="{ positive: row.delta < 0, danger: row.delta > 0 }">{{ formatSigned(row.delta) }}</b>
                </span>
              </div>
              <p class="inspector-description">{{ tr('adjacent_request_note') }}</p>

              <div class="compaction-card-actions">
                <a-button size="small" type="primary" ghost @click="compareCompactionInContext(activeCompaction)">
                  {{ tr('compare_context_details') }}
                </a-button>
              </div>
            </section>

            <!-- Overview 2-column grid: Context Composition + Noteworthy Events -->
            <div class="inspector-overview-grid">
              <section class="overview-column surface-panel">
                <div class="inspector-section-title">
                  <h3>
                    {{ tr('context_composition') }}
                    <span v-if="selectedPrimaryRequest" class="vv-mono heading-seq">#{{ selectedPrimaryRequest.seq }}</span>
                  </h3>
                  <span>
                    {{ selectedPrimaryRequest?.distribution?.reported
                      ? tr('provider_input')
                      : (selectedPrimaryRequest?.distribution?.total > 0 || summary.context.hasComposition)
                        ? tr('estimated')
                        : tr('last_request_source') }}
                  </span>
                </div>

                <TaskInspectorComposition
                  v-if="(selectedPrimaryRequest?.distribution?.total > 0) || summary.context.hasComposition"
                  :request="selectedPrimaryRequest?.distribution?.total > 0 ? selectedPrimaryRequest : null"
                  :context-snapshot="summary.context"
                  :active="active && activeTab === 'overview'"
                  @select-category="onCompositionCategorySelect"
                />

                <div v-else class="context-fallback">
                  <div class="context-meter">
                    <span :style="{ width: `${liveContextMeter.percent}%` }" />
                  </div>
                  <div class="context-facts vv-mono">
                    <span>{{ formatCompact(liveContextMeter.used) }} tokens</span>
                    <span>
                      <template v-if="liveContextMeter.win">
                        {{ formatCompact(liveContextMeter.win) }} {{ tr('context_window') }}
                        <template v-if="liveContextMeter.ratio !== null"> · {{ formatPercent(liveContextMeter.ratio) }}</template>
                      </template>
                      <template v-else>{{ tr('unavailable') }}</template>
                    </span>
                  </div>
                  <p v-if="contextNoticeKey" class="inspector-description">
                    {{ tr(contextNoticeKey) }}
                    <button v-if="contextError" type="button" class="inline-retry" @click="loadContext">{{ tr('retry') }}</button>
                  </p>
                </div>

                <div v-if="((selectedPrimaryRequest?.distribution?.total > 0) || summary.context.hasComposition) && effectiveContextWindow" class="context-window-bar">
                  <div class="context-meter">
                    <span :style="{ width: `${liveContextMeter.percent}%` }" />
                  </div>
                  <div class="context-facts vv-mono">
                    <span>{{ formatCompact(liveContextMeter.used) }} / {{ formatCompact(effectiveContextWindow) }}</span>
                    <span>{{ formatPercent(liveContextMeter.ratio) }}</span>
                  </div>
                </div>

                <div class="inspector-section-title sub-heading">
                  <h3>{{ tr('token_usage') }}</h3>
                  <span class="vv-mono">{{ formatCompact(summary.usage.totalTokens) }}</span>
                </div>
                <dl class="inspector-facts">
                  <div><dt>{{ tr('input_tokens') }}</dt><dd class="vv-mono">{{ formatCount(kpiCumulativeInput) }}</dd></div>
                  <div><dt>{{ tr('output_tokens') }}</dt><dd class="vv-mono">{{ formatCount(kpiCumulativeOutput) }}</dd></div>
                  <div><dt>{{ tr('reasoning_tokens') }}</dt><dd class="vv-mono">{{ formatCount(summary.usage.reasoningTokens) }}</dd></div>
                  <div><dt>{{ tr('cache_tokens') }}</dt><dd class="vv-mono">{{ formatCount(summary.usage.cacheReadTokens) }}</dd></div>
                  <div><dt>{{ tr('cache_hit_rate') }}</dt><dd class="vv-mono">{{ formatPercent(summary.usage.cacheHitRate) }}</dd></div>
                </dl>
              </section>

              <section class="overview-column surface-panel">
                <div class="inspector-section-title">
                  <h3>{{ tr('noteworthy') }}</h3>
                  <span class="vv-mono">{{ tr('loaded_count', { count: summary.noteworthy.length }) }}</span>
                </div>
                <div v-if="summary.noteworthy.length" class="noteworthy-list">
                  <button
                    v-for="item in summary.noteworthy.slice(0, 12)"
                    :key="item.id"
                    type="button"
                    class="noteworthy-event"
                    :data-noteworthy="item.category"
                    @click="focusNoteworthy(item)"
                  >
                    <Caution v-if="item.severity === 'danger'" :size="15" class="danger" />
                    <CheckOne v-else :size="15" />
                    <span>
                      <strong>{{ noteworthyTitle(item) }}</strong>
                      <small>{{ noteworthySubtitle(item) }}</small>
                    </span>
                    <Right :size="13" />
                  </button>
                </div>
                <p v-else class="inspector-empty">{{ tr('no_noteworthy') }}</p>
              </section>
            </div>
          </div>
        </div>
      </section>

      <!-- TIMELINE -->
      <section v-else-if="activeTab === 'timeline'" class="inspector-section" :aria-label="tr('timeline')">
        <div class="inspector-section-title">
          <h3>{{ tr('observed_events') }}</h3>
          <span class="vv-mono">{{ tr('loaded_count', { count: filteredTimeline.length }) }}</span>
        </div>
        <p class="inspector-description">{{ tr('timeline_hint') }}</p>

        <div class="timeline-toolbar">
          <a-input
            v-model:value="eventSearch"
            size="small"
            allow-clear
            :placeholder="tr('search_events')"
            :aria-label="tr('search_events')"
          >
            <template #prefix><Search :size="13" class="search-prefix-icon" /></template>
          </a-input>
          <div class="event-filters">
            <a-segmented v-model:value="eventFilter" size="small" :options="eventFilterOptions" />
          </div>
          <button v-if="cycleFilter !== null" type="button" class="cycle-chip" @click="cycleFilter = null">
            <span>{{ tr('clear_cycle_filter', { cycle: cycleFilter }) }}</span>
            <Close :size="12" />
          </button>
        </div>

        <section v-if="selectedEvent" class="event-detail" role="region" :aria-label="tr('event_detail')">
          <div class="inspector-section-title">
            <h3>{{ eventTitle(selectedEvent) }}</h3>
            <IconButton size="small" :text="tr('close_detail')" :aria-label="tr('close_detail')" @click="selectedEvent = null">
              <template #icon><Close :size="14" /></template>
            </IconButton>
          </div>
          <p class="event-detail-meta">
            <span class="vv-mono">{{ formatStamp(selectedEvent.created_at) }}</span>
            <template v-if="selectedEvent.cycle != null"> · {{ tr('cycle_number', { cycle: selectedEvent.cycle }) }}</template>
            · {{ statusLabel(selectedEvent) }}
            <template v-if="selectedEvent.duration_ms != null"> · <span class="vv-mono">{{ formatDuration(selectedEvent.duration_ms) }}</span></template>
            <template v-if="selectedEvent.error_code"> · <code class="danger">{{ selectedEvent.error_code }}</code></template>
          </p>
          <p v-if="selectedEvent.text" class="event-detail-text">{{ selectedEvent.text }}</p>
          <pre v-else-if="selectedEvent.arguments && Object.keys(selectedEvent.arguments).length">{{ JSON.stringify(selectedEvent.arguments, null, 2) }}</pre>
          <pre v-if="selectedEvent.result?.preview">{{ selectedEvent.result.preview }}</pre>
          <div class="event-detail-actions">
            <button v-if="selectedEvent.kind === 'tool'" type="button" class="action-link-btn" @click="emit('open-tool', selectedEvent)">
              {{ tr('open_tool') }}
            </button>
            <button v-if="selectedEvent.kind === 'sub_agent'" type="button" class="action-link-btn" @click="emit('open-subtask', selectedEvent)">
              {{ tr('open_subtask') }}
            </button>
            <button v-if="selectedEvent.turn_id" type="button" class="action-link-btn" @click="emit('open-turn', selectedEvent.turn_id)">
              {{ tr('col_cycle') }} · {{ selectedEvent.turn_id.slice(0, 12) }}
            </button>
          </div>
        </section>

        <div v-if="filteredTimeline.length" class="inspector-table-wrapper">
          <table class="inspector-table">
            <thead>
              <tr>
                <th>{{ tr('col_time') }}</th>
                <th>{{ tr('col_event') }}</th>
                <th>{{ tr('col_cycle') }}</th>
                <th>{{ tr('col_status') }}</th>
                <th>{{ tr('col_duration') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="entry in filteredTimeline"
                :key="entry.id"
                :class="{ 'selected-event': selectedEvent?.id === entry.id }"
              >
                <td class="vv-mono">{{ formatClock(entry.created_at) }}</td>
                <td>
                  <button type="button" class="table-link-btn" @click="selectedEvent = entry">
                    {{ eventTitle(entry) }}
                  </button>
                  <small v-if="entry.kind === 'tool' && (entry.error_code || entry.summary)">
                    {{ [entry.error_code, entry.summary].filter(Boolean).join(' · ') }}
                  </small>
                  <small v-else-if="entry.kind === 'error' && entry.text">{{ entry.text.slice(0, 120) }}</small>
                </td>
                <td class="vv-mono">{{ entry.cycle ?? '—' }}</td>
                <td :class="{ danger: entryDanger(entry) }">{{ statusLabel(entry) }}</td>
                <td class="vv-mono">{{ entry.duration_ms != null ? formatDuration(entry.duration_ms) : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ tr('no_data') }}</p>

        <div class="inspector-section-title ledger-title">
          <h3>{{ tr('tool_ledger') }}</h3>
          <span class="vv-mono">{{ formatCount(summary.tools.length) }}</span>
        </div>
        <p class="inspector-description">{{ tr('tool_ledger_hint') }}</p>
        <div v-if="summary.tools.length" class="inspector-table-wrapper">
          <table class="inspector-table">
            <thead>
              <tr>
                <th>{{ tr('col_tool') }}</th>
                <th>{{ tr('col_cycle') }}</th>
                <th>{{ tr('col_status') }}</th>
                <th>{{ tr('col_duration') }}</th>
                <th>{{ tr('col_summary') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="tool in summary.tools" :key="tool.id">
                <td>
                  <button type="button" class="table-link-btn" @click="emit('open-tool', tool)">
                    {{ toolLabel(tool) }}
                  </button>
                </td>
                <td class="vv-mono">{{ tool.cycle ?? '—' }}</td>
                <td :class="{ danger: tool.isFailed }">{{ statusLabel(tool) }}</td>
                <td class="vv-mono">{{ formatDuration(tool.durationMs) }}</td>
                <td class="summary-cell">{{ tool.error_code || tool.summary || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ t('workspace.taskAgentSpace.no_tools') }}</p>
      </section>

      <!-- CONTEXT -->
      <section v-else-if="activeTab === 'context'" class="inspector-section" :aria-label="tr('context')">
        <!-- Live Context Window Meter & Manual Compaction Bar -->
        <div class="live-context-bar surface-panel">
          <div class="live-context-main">
            <div class="live-context-heading">
              <strong>{{ tr('context_window') }}</strong>
              <span class="vv-mono live-context-ratio">
                {{ formatCompact(liveContextMeter.used) }}
                <template v-if="liveContextMeter.win"> / {{ formatCompact(liveContextMeter.win) }}</template>
                <template v-if="liveContextMeter.ratio !== null"> ({{ formatPercent(liveContextMeter.ratio) }})</template>
              </span>
              <span v-if="compactionFeedback" class="compact-feedback">{{ compactionFeedback }}</span>
            </div>
            <div class="context-meter with-threshold">
              <span class="meter-fill" :style="{ width: `${liveContextMeter.percent}%` }" />
              <i
                v-if="liveContextMeter.thresholdPercent != null"
                class="meter-threshold-tick"
                :style="{ left: `${liveContextMeter.thresholdPercent}%` }"
                :title="`${tr('compaction_threshold')}: ${formatCompact(summary.context.compactionThreshold)}`"
              />
            </div>
          </div>
          <div class="live-context-actions">
            <IconButton size="small" :loading="isContextBusy" :text="tr('refresh')" :aria-label="tr('refresh')" @click="loadContext(); loadInspector()">
              <template #icon><Refresh :size="15" /></template>
            </IconButton>
            <a-button
              size="small"
              type="primary"
              ghost
              :loading="compacting"
              :disabled="!canManualCompact"
              @click="triggerCompactContext"
            >
              <template #icon><OffScreenOne :size="14" /></template>
              {{ compacting ? tr('compacting_context') : tr('compact_context_btn') }}
            </a-button>
          </div>
        </div>

        <div v-if="contextNoticeKey" class="inspector-notice">
          <Info :size="15" />
          <span>
            {{ tr(contextNoticeKey) }}
            <button v-if="contextError" type="button" class="inline-retry" @click="loadContext">{{ tr('retry') }}</button>
          </span>
        </div>

        <!-- WSL 2-Column Request & Context Workbench -->
        <template v-if="allRequests.length > 0">
          <div class="workbench-header">
            <h3>{{ tr('inspect_request') }}</h3>
            <a-checkbox
              v-if="defaultPreviousRequest || customBaselineKey"
              v-model:checked="compareEnabled"
              class="compare-checkbox"
            >
              {{ tr('compare_previous') }}
            </a-checkbox>
          </div>

          <div class="context-mobile-picker">
            <a-select
              v-model:value="selectedKey"
              size="small"
              class="request-picker-select"
              :options="workbenchRequestOptions"
              show-search
              :filter-option="(input, option) => option.label.toLowerCase().includes(input.toLowerCase())"
            />
          </div>

          <div class="context-workbench">
            <aside class="context-request-sidebar" :aria-label="tr('requests')">
              <div class="context-request-heading">
                <strong>{{ tr('requests') }}</strong>
                <span class="vv-mono">{{ tr('loaded_requests', { loaded: allRequests.length }) }}</span>
              </div>
              <div class="context-request-scroll">
                <button
                  v-for="row in allRequests"
                  :key="row.key"
                  type="button"
                  class="context-request-row"
                  :class="{ selected: selectedKey === row.key }"
                  :data-request-id="row.key"
                  :aria-current="selectedKey === row.key ? 'true' : undefined"
                  @click="selectedKey = row.key"
                >
                  <span class="context-request-label">
                    <strong>{{ row.cycle != null ? tr('cycle_number', { cycle: row.cycle }) : `#${row.seq}` }}</strong>
                    <span class="vv-mono" :class="{ danger: row.outcome === 'failed' }">
                      {{ formatCompact(inputUsage(row).input ?? estimatedInput(row)) }}
                    </span>
                  </span>
                  <span class="context-request-time vv-mono">
                    <span>{{ formatClock(row.started_at) }}</span>
                    <span>#{{ row.seq }}</span>
                  </span>
                  <span v-if="row.purpose && row.purpose !== 'primary'" class="context-request-purpose">
                    {{ tr(`purpose_${row.purpose}`) }}
                  </span>
                </button>
              </div>
            </aside>

            <div class="context-detail">
              <template v-if="selectedWorkbenchRequest">
                <div class="selected-request-bar">
                  <div class="selected-request-info">
                    <h4>
                      <span class="vv-mono">#{{ selectedWorkbenchRequest.seq }}</span>
                      · {{ selectedWorkbenchRequest.model || tr('requests') }}
                    </h4>
                    <div class="selected-request-meta">
                      <code>{{ selectedWorkbenchRequest.key }}</code>
                      <span v-if="selectedWorkbenchRequest.purpose" class="meta-chip">
                        {{ tr(`purpose_${selectedWorkbenchRequest.purpose}`) }}
                      </span>
                      <span v-if="selectedWorkbenchRequest.duration_ms != null" class="vv-mono">
                        {{ formatDuration(selectedWorkbenchRequest.duration_ms) }}
                      </span>
                    </div>
                  </div>
                  <a-button size="small" @click="openRawMessagesDrawer">
                    <template #icon><Code :size="14" /></template>
                    {{ tr('view_raw_messages') }}
                  </a-button>
                </div>

                <div class="inspector-metrics context-metrics vv-tabular">
                  <div>
                    <span>{{ tr('estimated_context') }}</span>
                    <strong class="vv-mono">{{ formatCount(estimatedInput(selectedWorkbenchRequest)) }}</strong>
                    <small>{{ tr('context_items_count', { count: selectedWorkbenchRequest.items?.length ?? 0 }) }}</small>
                  </div>
                  <div>
                    <span>{{ tr('token_usage') }}</span>
                    <strong class="vv-mono">
                      {{ formatCompact(selectedWorkbenchUsage.input) }} / {{ formatCompact(selectedWorkbenchUsage.output) }}
                    </strong>
                    <small>{{ tr('token_usage_hint') }}</small>
                  </div>
                  <div>
                    <span>{{ tr('cache_hit_rate') }}</span>
                    <strong class="vv-mono">{{ selectedCacheRate }}</strong>
                    <small class="vv-mono">
                      <template v-if="selectedWorkbenchUsage.cached !== null && selectedWorkbenchUsage.input !== null">
                        {{ formatCompact(selectedWorkbenchUsage.cached) }} / {{ formatCompact(selectedWorkbenchUsage.input) }}
                      </template>
                      <template v-else>{{ tr('usage_not_recorded') }}</template>
                    </small>
                  </div>
                </div>

                <template v-if="selectedWorkbenchDist.total > 0">
                  <div class="inspector-composition" :aria-label="tr('context_composition')">
                    <span
                      v-for="cat in selectedWorkbenchDist.categories"
                      :key="cat"
                      :style="{
                        width: `${((selectedWorkbenchDist.parts[cat] || 0) / selectedWorkbenchDist.total) * 100}%`,
                        background: CONTEXT_COLORS[cat],
                      }"
                      :title="`${tr(`category_${cat}`)}: ${formatCount(selectedWorkbenchDist.parts[cat] || 0)}`"
                    />
                  </div>
                  <div class="inspector-legend">
                    <span v-for="cat in selectedWorkbenchDist.categories" :key="cat">
                      <i :style="{ background: CONTEXT_COLORS[cat] }"></i>
                      {{ tr(`category_${cat}`) }}
                      <b class="vv-mono">{{ formatCompact(selectedWorkbenchDist.parts[cat] || 0) }}</b>
                    </span>
                  </div>
                </template>

                <!-- Per-category diff table when comparing -->
                <div v-if="compareEnabled && baselineRequest" class="context-diff-box">
                  <div class="context-diff-banner">
                    <span>{{ tr('context_diff_summary', { before: baselineRequest.seq }) }}</span>
                    <strong class="vv-mono" :class="{ danger: workbenchTotalDelta > 0, positive: workbenchTotalDelta < 0 }">
                      {{ formatSignedCount(workbenchTotalDelta) }} tokens
                    </strong>
                  </div>
                  <div class="inspector-table-wrapper">
                    <table class="inspector-table compact-table">
                      <thead>
                        <tr>
                          <th>{{ tr('category') }}</th>
                          <th class="vv-mono">#{{ baselineRequest.seq }}</th>
                          <th class="vv-mono">#{{ selectedWorkbenchRequest.seq }}</th>
                          <th>{{ tr('change_from_previous') }}</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in workbenchCategoryDiff" :key="row.category">
                          <td>
                            <span class="cat-dot-label">
                              <i :style="{ background: row.color }"></i>
                              {{ tr(`category_${row.category}`) }}
                            </span>
                          </td>
                          <td class="vv-mono">{{ formatCount(row.before) }}</td>
                          <td class="vv-mono">{{ formatCount(row.after) }}</td>
                          <td class="vv-mono" :class="{ danger: row.delta > 0, positive: row.delta < 0 }">
                            {{ formatSignedCount(row.delta) }}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <!-- Category filter pills + search -->
                <div class="context-items-controls">
                  <div class="category-pills" role="tablist">
                    <button
                      type="button"
                      class="cat-pill"
                      :class="{ active: contextCategoryFilter === 'all' }"
                      @click="contextCategoryFilter = 'all'"
                    >
                      <span>{{ tr('all_categories') }}</span>
                      <small class="vv-mono">{{ workbenchCategoryCounts.all }}</small>
                    </button>
                    <button
                      v-for="cat in ALL_CONTEXT_CATEGORIES.filter(c => c !== 'unclassified' || workbenchCategoryCounts.unclassified > 0)"
                      :key="cat"
                      type="button"
                      class="cat-pill"
                      :class="{ active: contextCategoryFilter === cat }"
                      @click="contextCategoryFilter = cat"
                    >
                      <i :style="{ background: CONTEXT_COLORS[cat] }"></i>
                      <span>{{ tr(`category_${cat}`) }}</span>
                      <small class="vv-mono">{{ workbenchCategoryCounts[cat] || 0 }}</small>
                    </button>
                  </div>
                  <a-input
                    v-model:value="contextItemSearch"
                    size="small"
                    allow-clear
                    class="context-item-search"
                    :placeholder="tr('search_context_items')"
                    :aria-label="tr('search_context_items')"
                  >
                    <template #prefix><Search :size="13" class="search-prefix-icon" /></template>
                  </a-input>
                </div>

                <!-- Collapsible Context Items -->
                <a-collapse
                  v-if="filteredContextItems.length"
                  :key="selectedWorkbenchRequest.key"
                  v-model:active-key="openContextItems"
                  ghost
                  class="context-items-collapse"
                >
                  <a-collapse-panel
                    v-for="item in filteredContextItems"
                    :key="`${selectedWorkbenchRequest.key}:${item.index}`"
                    class="context-item-panel"
                  >
                    <template #header>
                      <div class="context-item-heading">
                        <i :style="{ background: CONTEXT_COLORS[item.category] || CONTEXT_COLORS.unclassified }"></i>
                        <strong class="context-item-title">
                          {{ tr(`category_${item.category}`) }}
                          <span class="role-chip">{{ item.tool_name || item.role }}</span>
                          <span v-if="item.tool_calls_count > 0" class="role-chip">
                            {{ tr('tool_calls_count', { count: item.tool_calls_count }) }}
                          </span>
                        </strong>
                        <span class="context-item-preview-inline">{{ item.preview || tr('context_item_preview_empty') }}</span>
                        <span class="vv-mono context-item-tokens">{{ formatCompact(item.estimated_tokens) }}</span>
                      </div>
                    </template>
                    <div class="context-item-body">
                      <div class="context-item-meta">
                        <span class="vv-mono">#{{ item.index }}</span>
                        <span>{{ item.role }}</span>
                        <code v-if="item.tool_call_id">{{ item.tool_call_id }}</code>
                        <button
                          v-if="(item.category === 'results' || item.tool_call_id || item.tool_name) && findToolForContextItem(item)"
                          type="button"
                          class="table-link-btn"
                          @click="emit('open-tool', findToolForContextItem(item))"
                        >
                          {{ tr('open_source_tool') }}
                        </button>
                      </div>
                      <pre class="context-item-preview-full">{{ item.preview || tr('context_item_preview_empty') }}</pre>
                    </div>
                  </a-collapse-panel>
                </a-collapse>
                <p v-else class="inspector-empty compact">
                  {{ selectedWorkbenchRequest.items?.length ? tr('no_matching_items') : tr('no_context_items') }}
                </p>
              </template>
            </div>
          </div>
        </template>

        <!-- Fallback live snapshot breakdown when no per-request ledger exists -->
        <template v-else-if="summary.context.hasComposition">
          <div class="surface-panel snapshot-fallback-panel">
            <div class="inspector-composition" :aria-label="tr('context_composition')">
              <span
                v-for="part in summary.context.parts"
                :key="part.key"
                :style="{ width: `${part.share * 100}%`, background: part.color }"
                :title="`${tr(`part_${part.key}`)}: ${formatCount(part.value)} (${formatPercent(part.share)})`"
              />
            </div>
            <div class="inspector-legend">
              <span v-for="part in summary.context.parts" :key="part.key">
                <i :style="{ background: part.color }"></i>
                {{ tr(`part_${part.key}`) }}
                <b class="vv-mono">{{ formatCount(part.value) }}</b>
                <small class="vv-mono">({{ formatPercent(part.share) }})</small>
              </span>
            </div>
            <p class="inspector-description">{{ tr('context_allocation_note') }}</p>
          </div>
        </template>

        <!-- Context Limits & Compaction History -->
        <dl class="inspector-facts context-facts-list">
          <div><dt>{{ tr('context_window') }}</dt><dd class="vv-mono">{{ formatCount(effectiveContextWindow) }}</dd></div>
          <div><dt>{{ tr('compaction_threshold') }}</dt><dd class="vv-mono">{{ formatCount(summary.context.compactionThreshold) }}</dd></div>
          <div><dt>{{ tr('max_output_tokens') }}</dt><dd class="vv-mono">{{ formatCount(summary.context.maxOutputTokens) }}</dd></div>
          <div><dt>{{ tr('output_reserve') }}</dt><dd class="vv-mono">{{ formatCount(summary.context.outputReserve) }}</dd></div>
          <div><dt>{{ tr('context_version') }}</dt><dd class="vv-mono" :title="summary.context.contextVersion || ''">{{ summary.context.contextVersion ? summary.context.contextVersion.slice(0, 16) : '—' }}</dd></div>
          <div v-if="summary.context.lastCompaction">
            <dt>{{ tr('last_compaction') }}</dt>
            <dd>
              {{ formatStamp(summary.context.lastCompaction.createdAt) }}
              <template v-if="summary.context.lastCompaction.replacedMessageCount != null">
                · {{ tr('replaced_messages', { count: summary.context.lastCompaction.replacedMessageCount }) }}
              </template>
            </dd>
          </div>
        </dl>

        <div class="inspector-section-title ledger-title">
          <h3>{{ tr('compaction_history') }}</h3>
          <span class="vv-mono">{{ formatCount(summary.context.compactionEvents.length) }}</span>
        </div>
        <div v-if="summary.context.compactionEvents.length" class="inspector-table-wrapper">
          <table class="inspector-table">
            <thead>
              <tr>
                <th>{{ tr('col_time') }}</th>
                <th>{{ tr('col_event') }}</th>
                <th>{{ tr('col_cycle') }}</th>
                <th>{{ tr('col_status') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="event in summary.context.compactionEvents" :key="event.id">
                <td class="vv-mono">{{ formatStamp(event.created_at) }}</td>
                <td>{{ eventTitle(event) }}</td>
                <td class="vv-mono">{{ event.cycle ?? '—' }}</td>
                <td :class="{ danger: entryDanger(event) }">{{ statusLabel(event) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ tr('no_compactions') }}</p>
      </section>

      <!-- AGENTS -->
      <section v-else-if="activeTab === 'agents'" class="inspector-section" :aria-label="tr('agents')">
        <div class="inspector-section-title">
          <h3>{{ tr('agents') }}</h3>
          <span class="vv-mono">{{ formatCount(summary.agentLanes.length) }}</span>
        </div>
        <p class="inspector-description">{{ tr('agents_hint') }}</p>

        <div v-if="summary.agentLanes.length" class="agent-cards">
          <button
            v-for="lane in summary.agentLanes"
            :key="lane.id"
            type="button"
            class="agent-card"
            :class="{ selected: selectedAgentLane?.id === lane.id }"
            @click="selectedAgentId = lane.id"
          >
            <small>{{ tr(lane.isParent ? 'parent_task' : 'child_task') }} · {{ lane.isParent ? taskStatusLabel(lane.status) : statusLabel(lane.entry) }}</small>
            <strong>{{ lane.isParent ? (lane.agentName || lane.title || tr('parent_task')) : `${t('workspace.taskAgentSpace.sub_agent')} #${lane.index}` }}</strong>
            <span v-if="lane.isParent" class="agent-meta">{{ lane.model || '—' }} · {{ tr('reported_calls_hint', { count: formatCount(lane.requestCount ?? 0) }) }}</span>
            <span v-else class="agent-meta vv-mono">{{ lane.childSessionId || lane.id }}</span>
            <span v-if="lane.isParent" class="agent-token-pair vv-tabular">
              {{ tr('input_tokens') }} <b class="vv-mono">{{ formatCompact(lane.inputTokens) }}</b> · {{ tr('output_tokens') }} <b class="vv-mono">{{ formatCompact(lane.outputTokens) }}</b>
            </span>
            <span v-else class="agent-token-pair vv-mono">{{ formatStamp(lane.createdAt) }}</span>
          </button>
        </div>

        <template v-if="summary.subtasks.length">
          <div class="inspector-section-title lane-heading">
            <h3>{{ tr('collaboration_lanes') }}</h3>
          </div>
          <div class="agent-lanes surface-panel">
            <div v-for="lane in summary.agentLanes" :key="lane.id" class="agent-lane">
              <span class="lane-label">{{ lane.isParent ? (lane.agentName || tr('parent_task')) : `${t('workspace.taskAgentSpace.sub_agent')} #${lane.index}` }}</span>
              <div class="lane-track">
                <a-tooltip :title="`${formatClock(lane.createdAt)} → ${lane.endedAt ? formatClock(lane.endedAt) : tr('in_progress')}`">
                  <button
                    type="button"
                    class="lane-segment"
                    :class="{ 'is-parent': lane.isParent, danger: !lane.isParent && lane.entry?.isFailed, active: selectedAgentLane?.id === lane.id }"
                    :style="{ left: `${lane.left}%`, width: `${Math.min(lane.width, 100 - lane.left)}%` }"
                    :aria-label="lane.isParent ? tr('parent_task') : `${t('workspace.taskAgentSpace.sub_agent')} #${lane.index}`"
                    @click="selectedAgentId = lane.id"
                  />
                </a-tooltip>
              </div>
            </div>
          </div>
        </template>

        <!-- 3-Step Handoff Pipeline for selected sub-agent -->
        <section v-if="selectedAgentLane && !selectedAgentLane.isParent" class="agent-handoff surface-panel">
          <div class="inspector-section-title">
            <h3>{{ t('workspace.taskAgentSpace.sub_agent') }} #{{ selectedAgentLane.index }}</h3>
            <button type="button" class="action-link-btn" @click="emit('open-subtask', selectedAgentLane.entry)">
              {{ tr('open_subtask') }}
            </button>
          </div>
          <p class="event-detail-meta">
            <span class="vv-mono">{{ selectedAgentLane.childSessionId }}</span>
            · {{ statusLabel(selectedAgentLane.entry) }}
            <template v-if="selectedAgentLane.cycle != null"> · {{ tr('cycle_number', { cycle: selectedAgentLane.cycle }) }}</template>
          </p>

          <div class="handoff-steps">
            <div class="handoff-step">
              <strong>{{ tr('child_created') }}</strong>
              <span class="vv-mono">{{ formatClock(selectedAgentLane.createdAt) }}</span>
            </div>
            <Right :size="15" class="handoff-arrow" aria-hidden="true" />
            <div class="handoff-step">
              <strong>{{ tr('child_finished') }}</strong>
              <span class="vv-mono">{{ selectedAgentLane.endedAt ? formatClock(selectedAgentLane.endedAt) : tr('in_progress') }}</span>
            </div>
            <Right :size="15" class="handoff-arrow" aria-hidden="true" />
            <div class="handoff-step">
              <strong>{{ tr(agentObservedByParent ? 'parent_observed' : 'parent_unobserved') }}</strong>
              <button
                v-if="latestPrimaryRequest"
                type="button"
                class="table-link-btn"
                @click="selectRequestAndInspect(latestPrimaryRequest.key)"
              >
                {{ tr('inspect_parent_input') }}
              </button>
              <span v-else>{{ statusLabel(selectedAgentLane.entry) }}</span>
            </div>
          </div>

          <p v-if="selectedAgentLane.error" class="event-detail-text danger">{{ selectedAgentLane.error }}</p>
          <p v-else-if="selectedAgentLane.finalOutput" class="event-detail-text">{{ selectedAgentLane.finalOutput }}</p>
        </section>

        <!-- Parent task + WorkspaceSubtaskTree -->
        <div class="inspector-parent-card">
          <MindMapping :size="18" class="parent-icon" />
          <div class="parent-info">
            <strong>{{ activeTask?.title || tr('parent_task') }}</strong>
            <code v-if="taskId">{{ taskId }}</code>
          </div>
        </div>

        <WorkspaceSubtaskTree
          :subtasks="subtasksForTree"
          :selected-key="selectedAgentId"
          :searchable="true"
          :empty-text="t('workspace.taskAgentSpace.no_subtasks')"
          @select="onSubtaskTreeSelect"
        />

        <template v-if="summary.childMcpRuns.length">
          <div class="inspector-section-title ledger-title">
            <h3>{{ tr('child_mcp_runs') }}</h3>
            <span class="vv-mono">{{ formatCount(summary.childMcpRuns.length) }}</span>
          </div>
          <div class="inspector-table-wrapper">
            <table class="inspector-table">
              <thead>
                <tr>
                  <th>{{ tr('col_tool') }}</th>
                  <th>{{ tr('col_status') }}</th>
                  <th>{{ tr('col_summary') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="run in summary.childMcpRuns" :key="run.id">
                  <td><button type="button" class="table-link-btn" @click="emit('open-tool', run)">{{ toolLabel(run) }}</button></td>
                  <td :class="{ danger: run.isFailed }">{{ statusLabel(run) }}</td>
                  <td class="summary-cell">{{ run.error_code || run.mcp_run?.unknown_reason || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </section>

      <!-- TIMING -->
      <section v-else class="inspector-section" :aria-label="tr('timing')">
        <TaskInspectorTiming
          :detail="detail"
          :task="activeTask"
          :summary="summary"
          :requests="allRequests"
          :loading="isAnyLoading"
          :active="active && activeTab === 'timing'"
          @refresh="refreshAll"
          @inspect-request="key => selectRequestAndInspect(key)"
          @open-tool="tool => emit('open-tool', tool)"
          @open-subtask="child => emit('open-subtask', child)"
          @inspect-cycle="inspectCycleInTimeline"
        />
      </section>
    </main>

    <!-- Raw Messages JSON Drawer -->
    <a-drawer
      v-model:open="rawDrawerOpen"
      :title="tr('raw_messages_title')"
      width="min(920px, 96vw)"
      @close="rawDrawerOpen = false"
    >
      <p class="inspector-description">{{ tr('raw_messages_note') }}</p>
      <p v-if="activeRawDetail?.truncated" class="inspector-description warning-text">
        {{ tr('raw_messages_truncated') }}
      </p>
      <p v-if="rawLoading" class="inspector-empty compact">{{ t('common.loading') || 'Loading…' }}</p>
      <p v-else-if="rawError || !activeRawDetail" class="inspector-empty compact">
        {{ tr('raw_messages_unavailable') }}
      </p>
      <template v-else>
        <div class="raw-drawer-toolbar">
          <a-button size="small" @click="copyRawJson">
            <template #icon><Copy :size="14" /></template>
            {{ tr('copy_json') }}
          </a-button>
        </div>
        <pre class="raw-json-pre vv-mono">{{ formattedRawJson }}</pre>
      </template>
    </a-drawer>

    <!-- Inspector Settings Drawer -->
    <a-drawer
      v-model:open="settingsOpen"
      :title="tr('settings_title')"
      :width="360"
      @close="settingsOpen = false"
    >
      <div class="inspector-settings">
        <label class="setting-row">
          <span>{{ tr('show_threshold') }}</span>
          <a-switch v-model:checked="showThreshold" />
        </label>
        <label class="setting-row">
          <span>{{ tr('show_compactions') }}</span>
          <a-switch v-model:checked="showMarkers" />
        </label>
        <p class="inspector-description">{{ tr('settings_scope') }}</p>
        <div>
          <a-button size="small" @click="resetSettings">{{ tr('reset_settings') }}</a-button>
        </div>
      </div>
    </a-drawer>

    <!-- Data Guide Modal -->
    <a-modal v-model:open="infoOpen" :title="tr('data_info')" :footer="null">
      <dl class="inspector-guide">
        <dt>{{ tr('info_usage_title') }}</dt>
        <dd>{{ tr('info_usage_body') }}</dd>
        <dt>{{ tr('info_context_title') }}</dt>
        <dd>{{ tr('info_context_body') }}</dd>
        <dt>{{ tr('info_trend_title') }}</dt>
        <dd>{{ tr('info_trend_body') }}</dd>
      </dl>
    </a-modal>
  </section>
</template>

<style scoped>
.task-inspector {
  container-type: inline-size;
  container-name: task-inspector;
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
  font-family: var(--vv-font-sans);
}

.inspector-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 24px 14px;
  background: var(--vv-bg-surface);
  border-bottom: 1px solid var(--vv-border);
  flex-shrink: 0;
}

.inspector-mark {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.inspector-heading-main {
  flex: 1;
  min-width: 0;
}

.heading-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.inspector-heading-main h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--vv-text);
}

.source-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-tertiary);
  font-size: 10px;
  font-weight: 500;
}

.inspector-heading-main p {
  margin: 3px 0 0;
  overflow: hidden;
  color: var(--vv-text-tertiary);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inspector-header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  flex-shrink: 0;
}

.inspector-freshness {
  margin-right: 6px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  white-space: nowrap;
}

.inspector-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 24px;
  background: var(--vv-bg-surface);
  border-bottom: 1px solid var(--vv-border);
  overflow-x: auto;
  flex-shrink: 0;
}

.inspector-nav button {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 5px 0;
  padding: 7px 11px;
  border: 0;
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text-secondary);
  font: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out);
}

.inspector-nav button:hover {
  background: var(--vv-bg-hover);
  color: var(--vv-text);
}

.inspector-nav button.selected {
  color: var(--vv-accent-strong);
  font-weight: 600;
}

.inspector-nav button.selected::after {
  content: '';
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: -5px;
  height: 2px;
  border-radius: 1px;
  background: var(--vv-accent);
}

.inspector-content {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 20px 24px 36px;
}

.inspector-section {
  max-width: 1120px;
  margin: 0 auto;
}

.surface-panel {
  padding: 16px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.danger {
  color: var(--vv-danger) !important;
}

.positive {
  color: var(--vv-success) !important;
}

.warning-text {
  color: var(--vv-warning) !important;
}

.inspector-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.inspector-metrics.context-metrics {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.inspector-metrics > div {
  min-width: 0;
  padding: 13px 15px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
}

.inspector-metrics span {
  display: block;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.inspector-metrics strong {
  display: block;
  margin: 6px 0;
  font-size: 21px;
  font-weight: 600;
  line-height: 1.25;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.inspector-metrics strong > small {
  display: inline;
  font-size: 12px;
  font-weight: 400;
  color: var(--vv-text-tertiary);
}

.inspector-metrics > div > small {
  display: block;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  line-height: 1.55;
}

.overview-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
  margin: 0 0 18px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.overview-facts b {
  margin-left: 4px;
  color: var(--vv-text);
  font-weight: 600;
}

.overview-explorer.has-items {
  display: grid;
  grid-template-columns: 192px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}

.overview-detail {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.overview-sidebar {
  position: sticky;
  top: 0;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  overflow: hidden;
  background: var(--vv-bg-surface);
}

.overview-sidebar-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 12px 8px;
  font-size: 12px;
}

.overview-sidebar-heading > span {
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.overview-sidebar-search {
  width: calc(100% - 20px);
  margin: 0 10px 10px;
}

.search-prefix-icon {
  color: var(--vv-text-tertiary);
}

.overview-sidebar-scroll {
  max-height: 460px;
  overflow: auto;
  scrollbar-width: thin;
}

.overview-sidebar-row {
  display: block;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-top: 1px solid var(--vv-border-subtle);
  border-left: 3px solid transparent;
  background: transparent;
  color: var(--vv-text);
  text-align: left;
  cursor: pointer;
  transition: background-color 140ms var(--ease-out);
}

.overview-sidebar-row:hover {
  background: var(--vv-bg-hover);
}

.overview-sidebar-row.selected {
  background: var(--vv-bg-active);
  border-left-color: var(--vv-accent);
}

.overview-sidebar-row.selected strong {
  color: var(--vv-accent-strong);
}

.sidebar-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
}

.est-badge {
  font-style: normal;
  font-size: 9px;
  margin-left: 3px;
  color: var(--vv-text-tertiary);
}

.sidebar-row-sub,
.sidebar-row-meta {
  display: block;
  margin-top: 3px;
  overflow: hidden;
  color: var(--vv-text-tertiary);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.selected-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 10px 14px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
  font-size: 12px;
}

.selected-strip > span {
  color: var(--vv-text-secondary);
}

.selected-strip > span b {
  color: var(--vv-text);
  font-weight: 600;
}

.stepper {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
}

.strip-link,
.inline-retry,
.table-link-btn,
.action-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--vv-accent-strong);
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
}

.strip-link:hover,
.inline-retry:hover,
.table-link-btn:hover,
.action-link-btn:hover {
  text-decoration: underline;
}

.inline-retry {
  margin-left: 8px;
}

/* Compaction Before-vs-After Card */
.compaction-comparison {
  border-color: rgba(189, 134, 147, 0.35);
}

.compaction-title-group {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.saved-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 11px;
  font-weight: 600;
}

.saved-pill.positive {
  background: var(--vv-success-soft);
  color: var(--vv-success);
}

.comparison-sides {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
  margin: 12px 0;
}

.comparison-side {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.side-eyebrow {
  display: block;
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.comparison-side strong {
  display: block;
  margin: 5px 0 4px;
  font-size: 18px;
  font-weight: 600;
  color: var(--vv-text);
}

.comparison-side small {
  display: block;
  font-size: 10px;
  color: var(--vv-text-tertiary);
}

.compaction-delta-line {
  margin: 6px 0 4px;
  font-size: 12px;
  color: var(--vv-text-secondary);
}

.compaction-delta-line b {
  color: var(--vv-text);
}

.compaction-cat-deltas {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 6px;
}

.compaction-cat-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  font-size: 10px;
  color: var(--vv-text-secondary);
}

.compaction-cat-chip i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
}

.compaction-card-actions {
  margin-top: 8px;
}

.inspector-overview-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 18px;
}

.overview-column {
  min-width: 0;
}

.inspector-section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 8px;
}

.inspector-section-title h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--vv-text);
}

.heading-seq {
  margin-left: 5px;
  font-size: 12px;
  font-weight: 500;
  color: var(--vv-text-tertiary);
}

.inspector-section-title > span {
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.inspector-description {
  margin: 4px 0 12px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  line-height: 1.65;
}

.sub-heading {
  margin-top: 20px;
}

.ledger-title {
  margin-top: 24px;
}

.context-meter {
  position: relative;
  height: 7px;
  margin: 10px 0 6px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--vv-bg-muted);
}

.context-meter > span,
.context-meter .meter-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--vv-accent);
  transition: width 220ms var(--ease-out);
}

.meter-threshold-tick {
  position: absolute;
  top: -1px;
  bottom: -1px;
  width: 2px;
  background: var(--vv-warning);
}

.context-facts {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.context-window-bar {
  margin-top: 4px;
}

.inspector-composition {
  display: flex;
  height: 12px;
  gap: 1px;
  margin: 10px 0 8px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--vv-bg-muted);
}

.inspector-composition > span {
  min-width: 2px;
  height: 100%;
}

.inspector-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 6px 0 12px;
  color: var(--vv-text-secondary);
  font-size: 11px;
}

.inspector-legend > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.inspector-legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.inspector-legend b {
  font-weight: 600;
  color: var(--vv-text);
}

.inspector-facts {
  margin: 8px 0 0;
}

.inspector-facts > div {
  display: flex;
  align-items: baseline;
  gap: 14px;
  padding: 8px 0;
  border-bottom: 1px solid var(--vv-border-subtle);
  font-size: 12px;
}

.inspector-facts > div:last-child {
  border-bottom: 0;
}

.inspector-facts dt {
  color: var(--vv-text-tertiary);
}

.inspector-facts dd {
  margin: 0 0 0 auto;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.noteworthy-event {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 10px 6px;
  border: 0;
  border-bottom: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text);
  text-align: left;
  cursor: pointer;
}

.noteworthy-event:hover {
  background: var(--vv-bg-hover);
  color: var(--vv-accent-strong);
}

.noteworthy-event > svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--vv-text-tertiary);
}

.noteworthy-event > span {
  flex: 1;
  min-width: 0;
}

.noteworthy-event strong {
  display: block;
  font-size: 12px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.noteworthy-event small {
  display: block;
  margin-top: 3px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

/* Context Tab Live Bar & Workbench */
.live-context-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.live-context-main {
  flex: 1;
  min-width: 0;
}

.live-context-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  font-size: 12px;
}

.live-context-ratio {
  color: var(--vv-text-secondary);
}

.compact-feedback {
  font-size: 11px;
  color: var(--vv-accent-strong);
}

.live-context-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.workbench-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 4px 0 10px;
}

.workbench-header h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.compare-checkbox {
  font-size: 12px;
  color: var(--vv-text-secondary);
}

.context-mobile-picker {
  display: none;
  margin-bottom: 10px;
}

.request-picker-select {
  width: 100%;
}

.context-workbench {
  display: grid;
  grid-template-columns: 184px minmax(0, 1fr);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
  overflow: hidden;
  margin-bottom: 20px;
}

.context-request-sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--vv-border);
  background: var(--vv-bg-subtle);
}

.context-request-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 11px 12px;
  border-bottom: 1px solid var(--vv-border);
  font-size: 12px;
}

.context-request-heading > span {
  font-size: 10px;
  color: var(--vv-text-tertiary);
}

.context-request-scroll {
  max-height: 540px;
  overflow-y: auto;
  scrollbar-width: thin;
}

.context-request-row {
  display: block;
  width: 100%;
  padding: 10px 11px;
  border: 0;
  border-left: 3px solid transparent;
  border-bottom: 1px solid var(--vv-border-subtle);
  background: transparent;
  color: var(--vv-text);
  text-align: left;
  cursor: pointer;
}

.context-request-row:hover {
  background: var(--vv-bg-hover);
}

.context-request-row.selected {
  background: var(--vv-bg-surface);
  border-left-color: var(--vv-accent);
  color: var(--vv-accent-strong);
}

.context-request-label,
.context-request-time {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.context-request-label {
  font-size: 12px;
}

.context-request-time {
  margin-top: 4px;
  font-size: 10px;
  color: var(--vv-text-tertiary);
}

.context-request-purpose {
  display: inline-block;
  margin-top: 4px;
  padding: 1px 6px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-muted);
  color: var(--vv-text-secondary);
  font-size: 9px;
}

.context-detail {
  min-width: 0;
  padding: 16px 18px;
}

.selected-request-bar {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.selected-request-info h4 {
  margin: 0 0 4px;
  font-size: 14px;
  font-weight: 600;
  color: var(--vv-text);
}

.selected-request-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.selected-request-meta code {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 10px;
}

.meta-chip {
  padding: 1px 7px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
  font-size: 10px;
  font-weight: 500;
}

.context-diff-box {
  margin: 14px 0 16px;
  padding: 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.context-diff-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--vv-text-secondary);
}

.cat-dot-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.cat-dot-label i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

.context-items-controls {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 16px 0 12px;
}

.category-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.cat-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
  transition: border-color 140ms var(--ease-out), background-color 140ms var(--ease-out);
}

.cat-pill i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
}

.cat-pill small {
  color: var(--vv-text-tertiary);
  font-size: 10px;
}

.cat-pill:hover {
  border-color: var(--vv-border-strong);
  color: var(--vv-text);
}

.cat-pill.active {
  border-color: var(--vv-accent);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.context-items-collapse :deep(.ant-collapse-item) {
  margin-bottom: 8px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
  overflow: hidden;
}

.context-items-collapse :deep(.ant-collapse-header) {
  padding: 9px 12px !important;
  align-items: center !important;
}

.context-items-collapse :deep(.ant-collapse-content-box) {
  padding: 0 !important;
}

.context-item-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  width: 100%;
  font-size: 11px;
}

.context-item-heading i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.context-item-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  color: var(--vv-text);
  white-space: nowrap;
  flex-shrink: 0;
}

.role-chip {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 10px;
  font-weight: 400;
}

.context-item-preview-inline {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--vv-text-tertiary);
}

.context-item-tokens {
  color: var(--vv-text-secondary);
  font-weight: 500;
  flex-shrink: 0;
}

.context-item-body {
  padding: 10px 12px 12px;
  border-top: 1px solid var(--vv-border-subtle);
  background: var(--vv-bg-subtle);
}

.context-item-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-bottom: 8px;
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.context-item-preview-full {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  font-family: var(--vv-font-mono);
  font-size: 11px;
  line-height: 1.6;
  max-height: 260px;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.snapshot-fallback-panel {
  margin-bottom: 16px;
}

/* Timeline Tab */
.timeline-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 12px 0 16px;
}

.timeline-toolbar > .ant-input-affix-wrapper {
  flex: 1;
  min-width: 180px;
}

.event-filters {
  max-width: 100%;
  overflow-x: auto;
}

.cycle-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text);
  font-size: 11px;
  cursor: pointer;
}

.event-detail {
  margin: 12px 0 16px;
  padding: 14px 16px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.event-detail-meta {
  margin: 4px 0 10px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.event-detail-text {
  margin: 8px 0;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.event-detail pre {
  margin: 10px 0;
  padding: 10px 12px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-subtle);
  font-family: var(--vv-font-mono);
  font-size: 11px;
  line-height: 1.6;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.event-detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 10px;
}

.inspector-table-wrapper {
  overflow-x: auto;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.inspector-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.inspector-table th,
.inspector-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--vv-border-subtle);
  text-align: left;
  vertical-align: top;
}

.inspector-table.compact-table th,
.inspector-table.compact-table td {
  padding: 7px 10px;
  font-size: 11px;
}

.inspector-table tr:last-child td {
  border-bottom: 0;
}

.inspector-table th {
  color: var(--vv-text-tertiary);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
  background: var(--vv-bg-subtle);
}

.inspector-table td small {
  display: block;
  margin-top: 3px;
  color: var(--vv-text-tertiary);
  font-size: 10px;
  overflow-wrap: anywhere;
}

.inspector-table tr.selected-event {
  background: var(--vv-bg-active);
}

.summary-cell {
  max-width: 260px;
  overflow: hidden;
  color: var(--vv-text-tertiary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Agents Tab */
.agent-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
  margin: 14px 0 18px;
}

.agent-card {
  display: block;
  padding: 14px 16px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms var(--ease-out), background-color 140ms var(--ease-out);
}

.agent-card:hover {
  background: var(--vv-bg-hover);
}

.agent-card.selected {
  border-color: var(--vv-accent);
  box-shadow: 0 0 0 1px var(--vv-accent);
}

.agent-card small,
.agent-card .agent-meta,
.agent-card .agent-token-pair {
  display: block;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.agent-card strong {
  display: block;
  margin: 7px 0 5px;
  font-size: 14px;
  font-weight: 600;
}

.agent-card .agent-token-pair {
  margin-top: 8px;
}

.agent-card .agent-token-pair b {
  color: var(--vv-text);
  font-weight: 600;
}

.lane-heading {
  margin-top: 20px;
}

.agent-lanes {
  margin: 10px 0 18px;
}

.agent-lane {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 8px 0;
}

.lane-label {
  width: 118px;
  flex-shrink: 0;
  font-size: 11px;
  color: var(--vv-text-secondary);
  overflow-wrap: anywhere;
}

.lane-track {
  position: relative;
  flex: 1;
  min-width: 0;
  height: 22px;
  border-radius: 4px;
  background: var(--vv-bg-subtle);
}

.lane-segment {
  position: absolute;
  top: 3px;
  height: 16px;
  min-width: 5px;
  padding: 0;
  border: 0;
  border-radius: 3px;
  background: #469ab5;
  opacity: 0.82;
  cursor: pointer;
  transition: opacity 120ms var(--ease-out);
}

.lane-segment:hover,
.lane-segment.active {
  opacity: 1;
}

.lane-segment.is-parent {
  background: #647587;
}

.lane-segment.danger {
  background: var(--vv-danger);
}

.agent-handoff {
  margin: 14px 0 18px;
}

.handoff-steps {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 14px 0;
}

.handoff-step {
  flex: 1;
  min-width: 0;
  padding: 11px 13px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.handoff-step strong {
  display: block;
  margin-bottom: 5px;
  font-size: 11px;
  font-weight: 600;
  color: var(--vv-text);
}

.handoff-step span {
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.handoff-arrow {
  color: var(--vv-text-tertiary);
  flex-shrink: 0;
}

.inspector-parent-card {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 18px 0 12px;
  padding: 12px 14px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.parent-icon {
  color: var(--vv-accent-strong);
  flex-shrink: 0;
}

.parent-info {
  min-width: 0;
}

.parent-info strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
}

.parent-info code {
  font-size: 10px;
  color: var(--vv-text-tertiary);
}

.inspector-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 12px 0 16px;
  padding: 11px 13px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
  color: var(--vv-text-secondary);
  font-size: 11px;
  line-height: 1.65;
}

.inspector-notice > svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--vv-text-tertiary);
}

.inspector-empty {
  padding: 20px 0;
  color: var(--vv-text-tertiary);
  font-size: 12px;
  text-align: center;
}

.inspector-empty.compact {
  padding: 14px 10px;
  margin: 0;
}

/* Drawers & Guide Modal */
.raw-drawer-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 10px;
}

.raw-json-pre {
  margin: 0;
  padding: 14px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
  color: var(--vv-text);
  font-size: 11px;
  line-height: 1.6;
  max-height: calc(100vh - 230px);
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.inspector-settings {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.setting-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  font-size: 13px;
  color: var(--vv-text);
}

.inspector-guide dt {
  margin: 14px 0 4px;
  font-weight: 600;
  font-size: 13px;
}

.inspector-guide dt:first-child {
  margin-top: 0;
}

.inspector-guide dd {
  margin: 0;
  color: var(--vv-text-secondary);
  font-size: 12px;
  line-height: 1.7;
}

@container task-inspector (max-width: 900px) {
  .overview-explorer.has-items {
    grid-template-columns: 170px minmax(0, 1fr);
    gap: 14px;
  }

  .inspector-overview-grid,
  .comparison-sides {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container task-inspector (max-width: 680px) {
  .inspector-header,
  .inspector-nav {
    padding-inline: 16px;
  }

  .inspector-content {
    padding: 16px 16px 28px;
  }

  .inspector-freshness {
    display: none;
  }

  .inspector-metrics,
  .inspector-metrics.context-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .overview-explorer.has-items {
    display: block;
  }

  .overview-sidebar {
    position: static;
    margin-bottom: 16px;
  }

  .overview-sidebar-scroll {
    max-height: 180px;
  }

  .context-request-sidebar {
    display: none;
  }

  .context-mobile-picker {
    display: block;
  }

  .context-workbench {
    grid-template-columns: minmax(0, 1fr);
  }

  .handoff-steps {
    flex-direction: column;
    align-items: stretch;
  }

  .handoff-arrow {
    align-self: center;
    transform: rotate(90deg);
  }

  .live-context-bar {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
