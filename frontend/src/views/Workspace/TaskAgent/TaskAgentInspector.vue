<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { theme } from 'ant-design-vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart, CustomChart, PieChart } from 'echarts/charts'
import { DataZoomComponent, GraphicComponent, GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { graphic } from 'echarts/core'
import VChart from 'vue-echarts'
import IconButton from '@/components/IconButton.vue'
import {
  Caution, CheckOne, Close, Data, Info, Left, LoadingFour,
  MindMapping, RadarThree, Refresh, Right, Robot, Time, Timeline, Tool,
} from '@/icons'
import { taskAgentAPI } from '@/api/taskAgent'
import { formatTaskTime } from '@/utils/taskAgentPresentation'
import {
  INSPECTOR_CONTEXT_COLORS,
  buildTaskInsightSummary,
  formatInspectorCompact,
  formatInspectorDuration,
  toolStatusKey,
} from '@/utils/taskAgentTimeline'

use([CanvasRenderer, BarChart, CustomChart, PieChart, DataZoomComponent, GridComponent, TooltipComponent, MarkLineComponent, GraphicComponent])

const props = defineProps({
  detail: { type: Object, default: null },
  task: { type: Object, default: null },
  active: { type: Boolean, default: true },
})
const emit = defineEmits(['refresh', 'open-tool', 'open-subtask'])

const { t, te, locale } = useI18n()
const { token } = theme.useToken()
const tr = (key, values) => t(`workspace.taskAgentSpace.task_insight_${key}`, values || {})

const activeTab = ref('overview')
const contextPayload = ref(null)
const contextLoading = ref(false)
const contextError = ref(false)
const readAt = ref(new Date().toISOString())
const infoOpen = ref(false)

const trendMode = ref('total')
const cycleChartMode = ref('activity')
const sidebarSearch = ref('')
const selectedKey = ref('')

const eventFilter = ref('all')
const eventSearch = ref('')
const cycleFilter = ref(null)
const selectedEvent = ref(null)
const selectedAgentId = ref('')

const navs = [
  { id: 'overview', icon: RadarThree },
  { id: 'timeline', icon: Timeline },
  { id: 'context', icon: Data },
  { id: 'agents', icon: MindMapping },
  { id: 'timing', icon: Time },
]

const summary = computed(() => buildTaskInsightSummary(props.detail, props.task, contextPayload.value))

const canLoadContext = computed(() => (
  Boolean(props.task?.tid)
  && !props.detail?.archived
  && !props.detail?.start_pending
  && props.task?.status !== 'PENDING'
))

const contextNoticeKey = computed(() => {
  if (props.detail?.archived) return 'context_archived_note'
  if (props.detail?.start_pending || props.task?.status === 'PENDING') return 'context_pending_note'
  if (contextError.value) return 'context_load_failed'
  return ''
})

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch])
const formatCount = value => (typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString(locale.value) : '—')
const formatCompact = value => formatInspectorCompact(value)
const formatPercent = ratio => (typeof ratio === 'number' && Number.isFinite(ratio)
  ? new Intl.NumberFormat(locale.value, { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(ratio)
  : '—')
const formatSigned = value => (typeof value === 'number' && Number.isFinite(value)
  ? `${value > 0 ? '+' : value < 0 ? '−' : ''}${formatCompact(Math.abs(value))}`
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

// Explorer selection (per-request if available, otherwise per-cycle).
const explorerItems = computed(() => (
  summary.value.hasPerRequestSeries ? summary.value.modelRequests : summary.value.cycleRows
))

const filteredExplorerItems = computed(() => {
  const query = sidebarSearch.value.trim().toLowerCase()
  if (!query) return explorerItems.value
  if (summary.value.hasPerRequestSeries) {
    return explorerItems.value.filter(row => (
      `#${row.seq} ${row.operation || ''} ${row.cycle ?? ''} ${row.error_code || ''}`.toLowerCase().includes(query)
    ))
  }
  return explorerItems.value.filter(row => {
    const toolNames = row.entries.filter(item => item.kind === 'tool').map(item => `${toolLabel(item)} ${item.tool_name || ''}`).join(' ')
    return `${row.cycle} ${tr('cycle_number', { cycle: row.cycle })} ${toolNames}`.toLowerCase().includes(query)
  })
})

watch(explorerItems, rows => {
  if (!rows.length) {
    selectedKey.value = ''
    return
  }
  if (!rows.some(row => row.id === selectedKey.value)) {
    selectedKey.value = rows.at(-1).id
  }
}, { immediate: true })

const selectedExplorerIndex = computed(() => explorerItems.value.findIndex(row => row.id === selectedKey.value))
const selectedExplorerItem = computed(() => (
  selectedExplorerIndex.value >= 0 ? explorerItems.value[selectedExplorerIndex.value] : explorerItems.value.at(-1) || null
))

const stepExplorer = delta => {
  const next = selectedExplorerIndex.value + delta
  if (next >= 0 && next < explorerItems.value.length) {
    selectedKey.value = explorerItems.value[next].id
  }
}

const hasCycleDurationData = computed(() => summary.value.cycleRows.some(row => row.toolDurationMs !== null))

watch(hasCycleDurationData, hasData => {
  if (!hasData && cycleChartMode.value === 'duration') cycleChartMode.value = 'activity'
})

// ECharts option for Overview Trend Chart (Per-Request Token Trend OR Per-Cycle Execution Activity).
const trendOption = computed(() => {
  const mutedColor = token.value.colorTextSecondary || '#82909a'
  const lineColor = token.value.colorBorderSecondary || '#e4e8eb'
  const accentColor = token.value.colorPrimary || '#469ab5'

  if (summary.value.hasPerRequestSeries) {
    const rows = summary.value.modelRequests
    const isDelta = trendMode.value === 'delta'
    const selectedIndex = rows.findIndex(row => row.id === selectedKey.value)
    const threshold = summary.value.context.compactionThreshold
    const series = isDelta
      ? [{
          id: 'request-delta',
          name: tr('trend_delta'),
          type: 'bar',
          barMaxWidth: 30,
          data: rows.map(row => ({
            value: row.delta,
            itemStyle: {
              color: row.delta != null && row.delta < 0
                ? INSPECTOR_CONTEXT_COLORS.modelDeltaNegative
                : INSPECTOR_CONTEXT_COLORS.modelDeltaPositive,
              opacity: row.id === selectedKey.value ? 1 : 0.72,
            },
          })),
        }]
      : [{
          id: 'request-input',
          name: tr('input_tokens'),
          type: 'bar',
          barMaxWidth: 30,
          data: rows.map(row => ({
            value: row.inputTokens,
            itemStyle: {
              color: row.failed ? INSPECTOR_CONTEXT_COLORS.toolError : INSPECTOR_CONTEXT_COLORS.modelInput,
              opacity: row.id === selectedKey.value ? 1 : 0.72,
            },
          })),
        }]

    const markLines = []
    if (selectedIndex >= 0) {
      markLines.push({
        xAxis: selectedIndex,
        lineStyle: { color: accentColor, type: 'solid' },
        label: { formatter: `#${rows[selectedIndex].seq}`, color: accentColor, position: 'end', fontSize: 10 },
      })
    }
    if (!isDelta && threshold) {
      markLines.push({
        yAxis: threshold,
        lineStyle: { color: INSPECTOR_CONTEXT_COLORS.summary, type: 'dashed' },
        label: { formatter: `${tr('compaction_threshold')} ${formatCompact(threshold)}`, position: 'insideEndTop', color: INSPECTOR_CONTEXT_COLORS.summary, fontSize: 10 },
      })
    }
    if (markLines.length) series[0].markLine = { z: 1, symbol: 'none', data: markLines }

    return {
      animation: false,
      textStyle: { fontFamily: 'inherit' },
      grid: { left: 48, right: 16, top: 28, bottom: 32 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: '#25282b',
        borderWidth: 0,
        textStyle: { color: '#fff', fontSize: 11 },
        formatter: params => {
          const idx = params?.[0]?.dataIndex
          const row = rows[idx]
          if (!row) return ''
          return `<div style="min-width:170px">
            <div style="font-weight:600;margin-bottom:6px">#${row.seq} · ${escapeHtml(row.operation || tr('requests'))}</div>
            <div>${escapeHtml(tr('input_tokens'))}: <b>${formatCount(row.inputTokens)}</b></div>
            <div>${escapeHtml(tr('output_tokens'))}: <b>${formatCount(row.outputTokens)}</b></div>
            ${row.cacheReadTokens != null ? `<div>${escapeHtml(tr('cache_tokens'))}: <b>${formatCount(row.cacheReadTokens)}</b></div>` : ''}
            ${row.delta != null ? `<div>${escapeHtml(tr('trend_delta'))}: <b>${formatSigned(row.delta)}</b></div>` : ''}
          </div>`
        },
      },
      xAxis: {
        type: 'category',
        data: rows.map(row => `#${row.seq}`),
        axisLine: { lineStyle: { color: lineColor } },
        axisLabel: { color: mutedColor, fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: lineColor, opacity: 0.55 } },
        axisLabel: { color: mutedColor, fontSize: 10, formatter: value => formatCompact(value) },
      },
      series,
    }
  }

  // Per-cycle real execution activity chart (when desktop backend only provides aggregate token_usage).
  const rows = summary.value.cycleRows
  const selectedIndex = rows.findIndex(row => row.id === selectedKey.value)
  const isDuration = cycleChartMode.value === 'duration' && hasCycleDurationData.value
  const series = isDuration
    ? [{
        id: 'cycle-duration',
        name: tr('series_tool_duration'),
        type: 'bar',
        barMaxWidth: 30,
        data: rows.map(row => ({
          value: row.toolDurationMs ?? 0,
          itemStyle: {
            color: row.errorCount > 0 ? INSPECTOR_CONTEXT_COLORS.toolError : INSPECTOR_CONTEXT_COLORS.tools,
            opacity: row.id === selectedKey.value ? 1 : 0.72,
          },
        })),
      }]
    : [
        {
          id: 'cycle-tool-ok',
          name: tr('series_tool_ok'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.toolSuccess },
          data: rows.map(row => ({ value: row.toolSuccessCount + row.toolRunningCount, itemStyle: { opacity: row.id === selectedKey.value ? 1 : 0.74 } })),
        },
        {
          id: 'cycle-error',
          name: tr('series_tool_error'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.toolError },
          data: rows.map(row => ({ value: row.errorCount, itemStyle: { opacity: row.id === selectedKey.value ? 1 : 0.8 } })),
        },
        {
          id: 'cycle-sub-agent',
          name: tr('series_sub_agent'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.subAgent },
          data: rows.map(row => ({ value: row.subAgentCount, itemStyle: { opacity: row.id === selectedKey.value ? 1 : 0.74 } })),
        },
        {
          id: 'cycle-compaction',
          name: tr('series_compaction'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.compaction },
          data: rows.map(row => ({ value: row.compactionCount, itemStyle: { opacity: row.id === selectedKey.value ? 1 : 0.74 } })),
        },
      ]

  if (selectedIndex >= 0 && series[0]) {
    series[0].markLine = {
      z: 1,
      symbol: 'none',
      data: [{
        xAxis: selectedIndex,
        lineStyle: { color: accentColor, type: 'solid' },
        label: { formatter: tr('cycle_number', { cycle: rows[selectedIndex].cycle }), color: accentColor, position: 'end', fontSize: 10 },
      }],
    }
  }

  return {
    animation: false,
    textStyle: { fontFamily: 'inherit' },
    grid: { left: 44, right: 16, top: 28, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: '#25282b',
      borderWidth: 0,
      textStyle: { color: '#fff', fontSize: 11 },
      formatter: params => {
        const idx = params?.[0]?.dataIndex
        const row = rows[idx]
        if (!row) return ''
        return `<div style="min-width:170px">
          <div style="font-weight:600;margin-bottom:6px">${escapeHtml(tr('cycle_number', { cycle: row.cycle }))} · ${escapeHtml(formatClock(row.startedAt))}</div>
          <div>${escapeHtml(tr('tool_count'))}: <b>${row.toolCount}</b> (${escapeHtml(tr('series_tool_ok'))} ${row.toolSuccessCount})</div>
          ${row.errorCount ? `<div>${escapeHtml(tr('series_tool_error'))}: <b>${row.errorCount}</b></div>` : ''}
          ${row.subAgentCount ? `<div>${escapeHtml(tr('series_sub_agent'))}: <b>${row.subAgentCount}</b></div>` : ''}
          ${row.compactionCount ? `<div>${escapeHtml(tr('series_compaction'))}: <b>${row.compactionCount}</b></div>` : ''}
          ${row.toolDurationMs != null ? `<div>${escapeHtml(tr('series_tool_duration'))}: <b>${escapeHtml(formatDuration(row.toolDurationMs))}</b></div>` : ''}
        </div>`
      },
    },
    xAxis: {
      type: 'category',
      data: rows.map(row => `#${row.cycle}`),
      axisLine: { lineStyle: { color: lineColor } },
      axisLabel: { color: mutedColor, fontSize: 10 },
    },
    yAxis: {
      type: 'value',
      minInterval: isDuration ? undefined : 1,
      splitLine: { lineStyle: { color: lineColor, opacity: 0.55 } },
      axisLabel: {
        color: mutedColor,
        fontSize: 10,
        formatter: value => (isDuration ? formatDuration(value) : String(value)),
      },
    },
    series,
  }
})

const onTrendClick = event => {
  if (event?.componentType !== 'series') return
  const row = explorerItems.value[event.dataIndex]
  if (row) selectedKey.value = row.id
}

// ECharts Donut option for Context Composition (real task_context estimates.parts).
const compositionOption = computed(() => {
  const ctx = summary.value.context
  if (!ctx.hasComposition) return null
  return {
    animation: false,
    tooltip: {
      trigger: 'item',
      backgroundColor: '#25282b',
      borderWidth: 0,
      textStyle: { color: '#fff', fontSize: 11 },
      formatter: params => {
        const part = ctx.parts[params.dataIndex]
        if (!part) return ''
        return `<div><strong>${escapeHtml(tr(`part_${part.key}`))}</strong><div>${formatCount(part.value)} tokens · ${formatPercent(part.share)}</div></div>`
      },
    },
    series: [{
      type: 'pie',
      stillShowZeroSum: false,
      radius: ['62%', '82%'],
      center: ['50%', '50%'],
      label: { show: false },
      emphasis: { scaleSize: 4 },
      data: ctx.parts.map(part => ({
        name: tr(`part_${part.key}`),
        value: part.value,
        itemStyle: { color: part.color },
      })),
    }],
    graphic: [
      {
        type: 'text',
        left: 'center',
        top: '39%',
        silent: true,
        style: {
          text: formatCompact(ctx.compositionTotal),
          fill: token.value.colorText || '#262626',
          fontSize: 17,
          fontWeight: 600,
        },
      },
      {
        type: 'text',
        left: 'center',
        top: '58%',
        silent: true,
        style: {
          text: tr('estimated'),
          fill: token.value.colorTextSecondary || '#82909a',
          fontSize: 10,
        },
      },
    ],
  }
})

// Timeline filtering & event inspection.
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

const inspectCycleInTimeline = cycle => {
  cycleFilter.value = cycle
  eventFilter.value = 'all'
  eventSearch.value = ''
  selectedEvent.value = null
  activeTab.value = 'timeline'
}

const focusNoteworthy = item => {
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

const selectedAgentLane = computed(() => (
  summary.value.agentLanes.find(lane => lane.id === selectedAgentId.value)
  || summary.value.agentLanes.find(lane => !lane.isParent)
  || summary.value.agentLanes[0]
  || null
))

const toolBreakdownColors = ['#469ab5', '#6aab9c', '#8c80ac', '#d1a456', '#bd8693', '#647587']

// Timing waterfall. The timeline is the only source of truth available in the
// desktop runtime, so bars are created from recorded timestamps and durations.
const timingGroup = ref('cycles')
const timingIncludeChildren = ref(true)
const timingSelectedSpan = ref(null)
const timingDetailsOpen = ref(false)
const timingChart = ref(null)
const timingColors = {
  task: '#809bb6', cycle: '#a0acb5', llm: '#647587', llm_wait: '#469ab5', llm_stream: '#8c80ac', llm_first_chunk: '#469ab5', llm_after_chunk: '#8c80ac', tool: '#6aab9c', tool_queue: '#b7ad84',
  assistant: '#469ab5', context: '#d1a456', child: '#82a6a0', error: '#bd8693',
  cycle_prepare: '#8f9ba5', cycle_tail: '#bd8693', handoff: '#d1a456', startup: '#a0acb5', parallel: '#a098b4', unattributed: '#b2b7bf', async_wait: '#71a3a4',
}
const timingTimestamp = value => {
  if (typeof value === 'number' && Number.isFinite(value)) return value > 1e12 ? value : value * 1000
  if (typeof value !== 'string' || !value.trim()) return null
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : null
}
const timingEntryStart = entry => timingTimestamp(
  entry?.started_at ?? entry?.start_time ?? entry?.created_at ?? entry?.timestamp,
)
const timingEntryDuration = entry => {
  const value = entry?.duration_ms ?? entry?.durationMs ?? entry?.elapsed_ms
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null
}
const timingKind = entry => {
  if (entry?.kind === 'tool') return entryDanger(entry) ? 'error' : 'tool'
  if (entry?.kind === 'sub_agent') return 'child'
  if (entry?.kind === 'reasoning') return 'reasoning'
  if (entry?.kind === 'assistant') return 'assistant'
  if (['memory_compact_started', 'memory_compact_completed', 'context_compaction_failed'].includes(entry?.kind)) return 'context'
  if (entry?.kind === 'model_success' || entry?.kind === 'model_failure') return entry.kind === 'model_failure' ? 'error' : 'assistant'
  return 'cycle'
}
const timingTitle = entry => {
  const kind = timingKind(entry)
  if (kind === 'tool') return toolLabel(entry)
  if (kind === 'error') return eventTitle(entry)
  if (kind === 'reasoning') return tr('timing_reasoning')
  if (kind === 'assistant') return tr('timing_assistant')
  if (kind === 'context') return tr('timing_context')
  if (kind === 'child') return tr('timing_child')
  return entry?.kind || tr('cycle_timing_table')
}
const timingData = computed(() => {
  const raw = props.detail?.timing
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.segments)) return null
  const normalizeSpan = (span, index) => {
    const start = timingTimestamp(span?.start)
    const end = timingTimestamp(span?.end)
    if (start === null || end === null || end < start) return null
    return {
      ...span,
      id: span.id || `timing-span:${index}`,
      start,
      // Preserve a measured 0 ms span. ECharts gives it a one-pixel hit area
      // when rendered, while the detail view still reports the real duration.
      end,
      confirmed: span.confirmed !== false,
      title: span.title || tr(`timing_${span.kind}`),
    }
  }
  const spans = (raw.spans || []).map(normalizeSpan).filter(Boolean)
  const segments = raw.segments.map(normalizeSpan).filter(Boolean)
  const cycles = (raw.cycles || []).map((cycle, index) => ({
    ...cycle,
    cycle_index: cycle.cycle_index ?? cycle.cycle,
    start: timingTimestamp(cycle.start),
    end: timingTimestamp(cycle.end),
    id: cycle.id || `timing-cycle:${index}`,
  })).filter(cycle => cycle.start !== null && cycle.end !== null && cycle.end >= cycle.start)
  const requests = Array.isArray(raw.requests) ? raw.requests : []
  const tools = Array.isArray(raw.tools) ? raw.tools : []
  const children = Array.isArray(raw.children) ? raw.children : []
  const origin = timingTimestamp(raw.origin) ?? timingTimestamp(raw.start) ?? segments[0]?.start ?? 0
  const start = timingTimestamp(raw.start) ?? origin
  const end = timingTimestamp(raw.end) ?? Math.max(start, ...segments.map(span => span.end), start)
  return {
    ...raw,
    origin,
    start,
    end,
    spans,
    segments,
    cycles,
    requests,
    tools,
    children,
  }
})
const timingSpanLabel = span => {
  if (span?.child) return span.child.title || span.child.agent_name || t('workspace.taskAgentSpace.sub_agent')
  if (span?.request_id) {
    const request = timingData.value?.requests.find(item => item.request_id === span.request_id)
    return request ? `#${request.seq ?? '—'} · ${request.model || tr('requests')}` : tr('requests')
  }
  if (span?.execution_id) {
    const tool = timingData.value?.tools.find(item => item.execution_id === span.execution_id)
    return tool ? toolLabel(tool) : tr('tool_executions')
  }
  return span?.title || (span?.kind ? tr(`timing_${span.kind}`) : tr('timing_waterfall'))
}
const timingSourceSpan = span => {
  if (!span || !timingData.value) return span
  if (span.sourceSpan) return span.sourceSpan
  const reference = Array.isArray(span.refs) ? span.refs[0] : span.ref
  return reference ? timingData.value.spans.find(item => item.id === reference) || span : span
}
const timingStages = computed(() => {
  const totals = timingData.value?.totals
  if (!totals || typeof totals !== 'object') return []
  return Object.entries(totals)
    .filter(([, value]) => typeof value === 'number' && Number.isFinite(value) && value > 0)
    .map(([kind, value]) => ({ kind, value }))
    .sort((a, b) => b.value - a.value)
})
const timingGaps = computed(() => {
  const spans = [...(timingData.value?.spans || []), ...(timingData.value?.segments || [])]
  const gapKinds = new Set(['cycle_prepare', 'cycle_tail', 'handoff', 'async_wait', 'tool_queue', 'unattributed', 'startup', 'parallel'])
  const seen = new Set()
  return spans.filter(span => gapKinds.has(span.kind)
    && span.end - span.start >= 1000
    && !seen.has(span.id) && seen.add(span.id))
    .sort((a, b) => (b.end - b.start) - (a.end - a.start)).slice(0, 8)
})
const timingMedian = key => {
  const values = (timingData.value?.requests || []).map(item => item[key]).filter(value => typeof value === 'number' && Number.isFinite(value)).sort((a, b) => a - b)
  if (!values.length) return null
  return (values[Math.floor((values.length - 1) / 2)] + values[Math.floor(values.length / 2)]) / 2
}
const timingSelectedDetails = computed(() => {
  const span = timingSelectedSpan.value
  if (!span || !timingData.value) return null
  const source = timingSourceSpan(span)
  if (source.request_id) return timingData.value.requests.find(row => row.request_id === source.request_id) || null
  if (source.execution_id) return timingData.value.tools.find(row => row.execution_id === source.execution_id) || null
  return null
})
const timingPlot = computed(() => {
  const data = timingData.value
  if (data) {
    const lanes = [tr('timing_main_task')]
    const laneIds = new Map([['main', 0]])
    const lane = (key, label) => {
      if (!laneIds.has(key)) { laneIds.set(key, lanes.length); lanes.push(label) }
      return laneIds.get(key)
    }
    const mainBars = data.segments.map((span, index) => ({ ...span, id: span.id || `segment:${index}`, sourceSpan: timingSourceSpan(span), lane: 0, title: timingSpanLabel(timingSourceSpan(span)) }))
    const bars = [...mainBars]
    if (timingGroup.value === 'cycles') {
      for (const cycle of data.cycles) {
        const cycleLane = lane(`cycle:${cycle.cycle_index}`, tr('cycle_number', { cycle: cycle.cycle_index }))
        for (const segment of data.segments) {
          const start = Math.max(cycle.start, segment.start)
          const end = Math.min(cycle.end, segment.end)
          if (end > start) bars.push({ ...segment, id: `${segment.id}:cycle:${cycle.cycle_index}`, sourceSpan: timingSourceSpan(segment), start, end, lane: cycleLane, title: timingSpanLabel(timingSourceSpan(segment)) })
        }
      }
    } else {
      const requests = new Map(data.requests.map(row => [row.request_id, row]))
      const tools = new Map(data.tools.map(row => [row.execution_id, row]))
      for (const span of data.spans) {
        const request = requests.get(span.request_id)
        const tool = tools.get(span.execution_id)
        const key = request ? `request:${request.request_id}` : tool ? `tool:${tool.execution_id}` : `cycle:${span.cycle_index}`
        const label = request ? `#${request.seq ?? '—'} · ${request.model || tr('requests')}` : tool ? `${tr('cycle_number', { cycle: tool.cycle_index })} · ${toolLabel(tool)}` : `${tr('cycle_number', { cycle: span.cycle_index })} · ${tr('timing_gaps')}`
        bars.push({ ...span, sourceSpan: timingSourceSpan(span), lane: lane(key, label), title: label })
      }
    }
    if (timingIncludeChildren.value) {
      for (const child of data.children) {
        const childStart = timingTimestamp(child.start ?? child.created_at ?? child.started_at)
        const childEnd = timingTimestamp(child.end ?? child.updated_at ?? child.completed_at ?? child.completed_at)
        if (childStart === null || childEnd === null || childEnd < childStart) continue
        const childLane = lane(`child:${child.id || child.child_session_id}`, child.title || child.agent_name || t('workspace.taskAgentSpace.sub_agent'))
        bars.push({ id: `child:${child.id || child.child_session_id}`, start: childStart, end: childEnd, lane: childLane, kind: 'child', title: child.title || child.agent_name || t('workspace.taskAgentSpace.sub_agent'), child, confirmed: child.confirmed !== false })
      }
    }
    return { origin: data.origin, start: data.start, end: data.end, lanes, bars }
  }
  const entries = summary.value.timeline
    .map((entry, index) => ({ entry, index, start: timingEntryStart(entry), duration: timingEntryDuration(entry) }))
    .filter(item => item.start !== null)
    .sort((a, b) => a.start - b.start || a.index - b.index)
  const taskStart = timingTimestamp(summary.value.timeline[0]?.created_at) ?? timingTimestamp(props.task?.created_at)
  const activeTaskStart = taskStart ?? entries[0]?.start
  if (activeTaskStart === undefined || activeTaskStart === null || !entries.length) return { origin: 0, start: 0, end: 0, lanes: [], bars: [] }
  const cycleMap = new Map()
  const eventRows = entries.map((item, index) => {
    const end = item.duration === null ? item.start + 1 : item.start + item.duration
    const row = { ...item, end: Math.max(item.start + 1, end), kind: timingKind(item.entry), title: timingTitle(item.entry), confirmed: item.duration !== null }
    if (Number.isFinite(item.entry?.cycle)) {
      const cycle = Number(item.entry.cycle)
      const current = cycleMap.get(cycle)
      if (!current) cycleMap.set(cycle, { cycle, start: item.start, end: row.end, events: [row] })
      else { current.start = Math.min(current.start, item.start); current.end = Math.max(current.end, row.end); current.events.push(row) }
    }
    return row
  })
  const lastRecordedEnd = Math.max(...eventRows.map(row => row.end), activeTaskStart + 1)
  const taskEnd = timingTimestamp(props.task?.updated_at ?? props.task?.complete_time) ?? lastRecordedEnd
  const end = Math.max(activeTaskStart + 1, taskEnd, lastRecordedEnd)
  const lanes = [tr('timing_main_task')]
  const laneIds = new Map([['task', 0]])
  const lane = (id, label) => {
    if (!laneIds.has(id)) { laneIds.set(id, lanes.length); lanes.push(label) }
    return laneIds.get(id)
  }
  const bars = [{ id: 'task', start: activeTaskStart, end, lane: 0, kind: 'task', title: tr('timing_main_task'), confirmed: Boolean(props.task?.updated_at || props.task?.complete_time) }]
  if (timingGroup.value === 'cycles') {
    for (const cycle of [...cycleMap.values()].sort((a, b) => a.cycle - b.cycle)) {
      const cycleLane = lane(`cycle:${cycle.cycle}`, tr('cycle_number', { cycle: cycle.cycle }))
      for (const item of cycle.events) bars.push({ ...item, id: `${item.entry.id || item.index}:cycle`, lane: cycleLane })
    }
  } else {
    for (const item of eventRows) {
      const entry = item.entry
      const key = `${entry.kind}:${entry.id || item.index}`
      bars.push({ ...item, id: key, lane: lane(key, item.title) })
    }
  }
  if (timingIncludeChildren.value) {
    for (const child of summary.value.subtasks) {
      const childStart = timingTimestamp(child.created_at)
      if (childStart === null) continue
      const childEnd = timingTimestamp(child.updated_at ?? child.completed_at) ?? (child.isRunning ? Date.now() : childStart + 1)
      if (childEnd < childStart) continue
      const childLane = lane(`child:${child.child_session_id || child.id}`, child.title || t('workspace.taskAgentSpace.sub_agent'))
      bars.push({ id: `child:${child.child_session_id || child.id}`, start: childStart, end: Math.max(childStart + 1, childEnd), lane: childLane, kind: 'child', title: child.title || t('workspace.taskAgentSpace.sub_agent'), entry: child, confirmed: Boolean(child.updated_at || child.completed_at) })
    }
  }
  return { origin: activeTaskStart, start: activeTaskStart, end, lanes, bars }
})
const timingOption = computed(() => {
  const plot = timingPlot.value
  if (!plot.bars.length) return {}
  return {
    animation: false,
    grid: { left: 132, right: 24, top: 12, bottom: 64 },
    tooltip: {
      trigger: 'item',
      confine: true,
      formatter: params => {
        const span = plot.bars[params.dataIndex]
        if (!span) return ''
        const status = span.confirmed ? formatDuration(span.end - span.start) : tr('timing_unmeasured')
        return `<strong>${escapeHtml(span.title)}</strong><br>${escapeHtml(formatClock(span.start))} → ${escapeHtml(formatClock(span.end))}<br>${escapeHtml(status)}`
      },
    },
    xAxis: { type: 'value', min: plot.start - plot.origin, max: Math.max(1, plot.end - plot.origin), axisLabel: { color: token.value.colorTextSecondary, fontSize: 10, formatter: value => formatDuration(value) }, splitLine: { lineStyle: { color: token.value.colorBorderSecondary } } },
    yAxis: { type: 'category', inverse: true, data: plot.lanes, axisTick: { show: false }, axisLine: { show: false }, axisLabel: { width: 120, overflow: 'truncate', color: token.value.colorTextSecondary, fontSize: 10 } },
    dataZoom: [{ type: 'slider', xAxisIndex: 0, filterMode: 'weakFilter', bottom: 8, height: 24, showDataShadow: false, borderColor: token.value.colorBorderSecondary, fillerColor: 'rgba(21,158,188,.12)' }, { type: 'slider', yAxisIndex: 0, filterMode: 'weakFilter', right: 0, top: 10, bottom: 64, width: 9, startValue: 0, endValue: Math.min(12, plot.lanes.length - 1), show: plot.lanes.length > 13, showDetail: false }],
    series: [{ type: 'custom', encode: { x: [1, 2], y: 0 }, data: plot.bars.map(span => [span.lane, span.start - plot.origin, span.end - plot.origin]), renderItem: (params, api) => {
      const span = plot.bars[params.dataIndex]
      const left = api.coord([api.value(1), api.value(0)]), right = api.coord([api.value(2), api.value(0)])
      const height = Math.min(22, api.size([0, 1])[1] * 0.62)
      const shape = graphic.clipRectByRect({ x: left[0], y: left[1] - height / 2, width: Math.max(1, right[0] - left[0]), height }, params.coordSys)
      return shape ? { type: 'rect', shape, style: { fill: timingColors[span.kind] || timingColors.cycle, opacity: span.confirmed ? 1 : 0.46, stroke: span.confirmed ? undefined : token.value.colorTextSecondary, lineDash: span.confirmed ? undefined : [3, 2] }, emphasis: { style: { stroke: token.value.colorText, lineWidth: 1.5 } } } : null
    } }],
  }
})
const timingChartClick = event => {
  if (event?.componentType !== 'series') return
  const span = timingPlot.value.bars[event.dataIndex]
  if (!span) return
  selectTimingSpan(span)
}
const timingRequestSpan = request => {
  if (!request) return null
  const existing = timingData.value?.spans.find(span => span.request_id === request.request_id)
  if (existing) return existing
  const start = timingTimestamp(request.start ?? request.started_at) ?? timingData.value?.start ?? 0
  const duration = typeof request.duration_ms === 'number' && Number.isFinite(request.duration_ms) ? request.duration_ms : 1
  const end = timingTimestamp(request.end ?? request.ended_at) ?? start + Math.max(1, duration)
  return { id: `request:${request.request_id || request.seq || 'unknown'}`, request_id: request.request_id, kind: 'llm', start, end: Math.max(start + 1, end), confirmed: request.duration_ms != null || request.end != null || request.ended_at != null, title: timingSpanLabel(request) }
}
const timingToolEntry = span => {
  const source = timingSourceSpan(span)
  return summary.value.tools.find(tool => tool.execution_id === source?.execution_id || tool.tool_call_id === source?.tool_call_id) || timingSelectedDetails.value
}
const inspectTimingRequest = request => {
  selectedKey.value = request?.id || request?.request_id || ''
  activeTab.value = 'context'
  timingDetailsOpen.value = false
}
const selectTimingSpan = (span, zoom = false) => {
  if (!span) return
  timingSelectedSpan.value = span
  timingDetailsOpen.value = true
  if (zoom && timingChart.value && timingPlot.value.end > timingPlot.value.start) {
    timingChart.value.dispatchAction({ type: 'dataZoom', dataZoomIndex: 0, startValue: Math.max(timingPlot.value.start, span.start - 500) - timingPlot.value.origin, endValue: Math.min(timingPlot.value.end, span.end + 500) - timingPlot.value.origin })
  }
}

// Context fetching with stale-response & unmount protection.
let alive = true
let contextSeq = 0

const loadContext = async () => {
  const tid = props.task?.tid
  if (!alive || !tid || !canLoadContext.value) return false
  const seq = ++contextSeq
  contextLoading.value = true
  try {
    const response = await taskAgentAPI('task_context', { task_id: tid })
    if (!alive || seq !== contextSeq || props.task?.tid !== tid) return false
    if (response?.status === 200 && response?.data?.context) {
      contextPayload.value = response.data
      contextError.value = false
      readAt.value = new Date().toISOString()
      return true
    }
    contextError.value = true
    return false
  } catch {
    if (alive && seq === contextSeq && props.task?.tid === tid) {
      contextError.value = true
    }
    return false
  } finally {
    if (alive && seq === contextSeq) {
      contextLoading.value = false
    }
  }
}

const refreshAll = () => {
  emit('refresh')
  readAt.value = new Date().toISOString()
  if (canLoadContext.value) void loadContext()
}

watch(() => props.task?.tid, () => {
  contextSeq++
  contextPayload.value = null
  contextError.value = false
  contextLoading.value = false
  selectedKey.value = ''
  selectedEvent.value = null
  cycleFilter.value = null
  eventFilter.value = 'all'
  eventSearch.value = ''
  sidebarSearch.value = ''
  selectedAgentId.value = ''
  timingSelectedSpan.value = null
  timingDetailsOpen.value = false
  timingGroup.value = 'cycles'
  readAt.value = new Date().toISOString()
  if (props.active && canLoadContext.value) void loadContext()
}, { immediate: true })

watch(() => props.active, isActive => {
  if (isActive && canLoadContext.value && !contextPayload.value && !contextLoading.value) {
    void loadContext()
  }
})

watch(() => [props.detail?.token_usage?.reported_calls, props.task?.status], () => {
  readAt.value = new Date().toISOString()
  if (props.active && canLoadContext.value && !contextLoading.value) {
    const liveCalls = contextPayload.value?.token_usage?.reported_calls ?? -1
    const nextCalls = props.detail?.token_usage?.reported_calls ?? 0
    if (!contextPayload.value || nextCalls > liveCalls) {
      void loadContext()
    }
  }
})

onBeforeUnmount(() => {
  alive = false
  contextSeq++
})

defineExpose({
  activeTab,
  summary,
  contextPayload,
  contextLoading,
  contextError,
  trendMode,
  cycleChartMode,
  selectedKey,
  eventFilter,
  cycleFilter,
  loadContext,
  refreshAll,
})
</script>

<template>
  <section class="task-inspector" aria-live="polite" data-test="task-inspector">
    <header class="inspector-header">
      <div class="inspector-mark" aria-hidden="true"><RadarThree :size="20" /></div>
      <div class="inspector-heading-main">
        <h2>{{ tr('title') }}</h2>
        <p :title="task?.title">{{ task?.title || tr('subtitle') }}</p>
      </div>
      <div class="inspector-header-actions">
        <IconButton size="small" :text="tr('data_info')" :aria-label="tr('data_info')" @click="infoOpen = true">
          <template #icon><Info :size="16" /></template>
        </IconButton>
        <IconButton size="small" :loading="contextLoading" :text="tr('refresh')" :aria-label="tr('refresh')" @click="refreshAll">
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
      <span class="inspector-read-time">{{ tr('read_at', { time: formatClock(readAt) }) }}</span>
    </nav>

    <main class="inspector-content">
      <!-- OVERVIEW -->
      <section v-if="activeTab === 'overview'" class="inspector-section" :aria-label="tr('overview')">
        <div class="inspector-metrics">
          <div>
            <span>{{ tr('duration') }}</span>
            <strong class="mono">{{ formatDuration(summary.timing.wallMs) }}</strong>
            <small>{{ tr('wall_clock_detail') }}</small>
          </div>
          <div>
            <span>{{ tr('requests') }}</span>
            <strong class="mono">{{ formatCount(summary.requestCount) }}</strong>
            <small>
              {{ formatCount(summary.cycleCount) }} {{ tr('cycles') }}
              <template v-if="summary.usage.cacheMissingCalls > 0"> · {{ t('workspace.taskAgentSpace.context_cache_partial') }}</template>
            </small>
          </div>
          <div>
            <span>{{ tr('cumulative_input') }}</span>
            <strong class="mono">{{ formatCompact(summary.usage.inputTokens) }}</strong>
            <small>
              {{ tr('output_summary', { output: formatCompact(summary.usage.outputTokens) }) }}
              <template v-if="summary.usage.cacheHitRate !== null"> · {{ tr('cache_hit_short', { rate: formatPercent(summary.usage.cacheHitRate) }) }}</template>
            </small>
          </div>
          <div>
            <span>{{ tr('latest_context') }}</span>
            <strong class="mono">
              {{ formatCompact(summary.context.latestTokens) }}
              <small v-if="summary.context.window"> / {{ formatCompact(summary.context.window) }}</small>
            </strong>
            <small>
              {{ summary.context.latestSource === 'estimate' ? tr('current_estimate_source') : summary.context.latestSource === 'last_request' ? tr('last_request_source') : tr('unavailable') }}
              · {{ tr('compaction_count', { count: summary.context.completedCompactionCount }) }}
            </small>
          </div>
        </div>

        <div class="overview-facts">
          <span>{{ tr('cycles') }} <b class="mono">{{ formatCount(summary.cycleCount) }}</b></span>
          <span>{{ tr('tool_count') }} <b class="mono">{{ formatCount(summary.tools.length) }}</b></span>
          <span>{{ tr('subtask_count') }} <b class="mono">{{ formatCount(summary.subtasks.length) }}</b></span>
          <span>{{ tr('failure_count') }} <b class="mono" :class="{ danger: summary.failureCount > 0 }">{{ formatCount(summary.failureCount) }}</b></span>
          <span v-if="summary.usage.totalTokens !== null">{{ tr('total_tokens') }} <b class="mono">{{ formatCompact(summary.usage.totalTokens) }}</b></span>
        </div>

        <div class="overview-explorer" :class="{ 'has-items': explorerItems.length > 0 }">
          <aside v-if="explorerItems.length" class="overview-sidebar" :aria-label="tr(summary.hasPerRequestSeries ? 'select_request' : 'select_cycle')">
            <div class="overview-sidebar-heading">
              <strong>{{ tr(summary.hasPerRequestSeries ? 'select_request' : 'select_cycle') }}</strong>
              <span class="mono">{{ formatCount(explorerItems.length) }}</span>
            </div>
            <a-input
              v-model:value="sidebarSearch"
              size="small"
              allow-clear
              class="overview-sidebar-search"
              :placeholder="tr(summary.hasPerRequestSeries ? 'search_requests' : 'search_cycles')"
              :aria-label="tr(summary.hasPerRequestSeries ? 'search_requests' : 'search_cycles')"
            />
            <div class="overview-sidebar-scroll">
              <button
                v-for="row in filteredExplorerItems"
                :key="row.id"
                type="button"
                class="overview-sidebar-row"
                :class="{ selected: selectedKey === row.id }"
                :aria-current="selectedKey === row.id ? 'true' : undefined"
                @click="selectedKey = row.id"
              >
                <template v-if="summary.hasPerRequestSeries">
                  <span class="sidebar-row-top">
                    <strong>#{{ row.seq }}</strong>
                    <span class="mono" :class="{ danger: row.failed }">{{ formatCompact(row.inputTokens) }}</span>
                  </span>
                  <span class="sidebar-row-sub">{{ row.operation || tr('requests') }}</span>
                  <span class="sidebar-row-meta">{{ formatClock(row.created_at) }}<template v-if="row.cycle != null"> · {{ tr('cycle_number', { cycle: row.cycle }) }}</template></span>
                </template>
                <template v-else>
                  <span class="sidebar-row-top">
                    <strong>{{ tr('cycle_number', { cycle: row.cycle }) }}</strong>
                    <span class="mono" :class="{ danger: row.errorCount > 0 }">
                      {{ row.toolCount }} {{ tr('tools') }}<template v-if="row.errorCount"> · !{{ row.errorCount }}</template>
                    </span>
                  </span>
                  <span class="sidebar-row-meta">
                    {{ formatClock(row.startedAt) }}
                    <template v-if="row.toolDurationMs != null"> · {{ formatDuration(row.toolDurationMs) }}</template>
                  </span>
                </template>
              </button>
              <p v-if="!filteredExplorerItems.length" class="inspector-empty compact">{{ tr('no_matching_items') }}</p>
            </div>
          </aside>

          <div class="overview-detail">
            <!-- Trend chart -->
            <div class="trend-block">
              <div class="trend-heading">
                <div>
                  <h3>{{ summary.hasPerRequestSeries ? tr('request_trend') : tr('cycle_trend_title') }}</h3>
                  <p>{{ summary.hasPerRequestSeries ? tr('request_trend_hint') : tr('cycle_trend_hint') }}</p>
                </div>
                <a-segmented
                  v-if="summary.hasPerRequestSeries"
                  v-model:value="trendMode"
                  size="small"
                  :options="[{ label: tr('trend_total'), value: 'total' }, { label: tr('trend_delta'), value: 'delta' }]"
                />
                <a-segmented
                  v-else-if="explorerItems.length && hasCycleDurationData"
                  v-model:value="cycleChartMode"
                  size="small"
                  :options="[{ label: tr('cycle_mode_activity'), value: 'activity' }, { label: tr('cycle_mode_duration'), value: 'duration' }]"
                />
              </div>

              <template v-if="explorerItems.length">
                <VChart
                  v-if="active"
                  class="inspector-chart"
                  :option="trendOption"
                  autoresize
                  @click="onTrendClick"
                />
                <div v-if="!summary.hasPerRequestSeries && cycleChartMode === 'activity'" class="inspector-legend">
                  <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.toolSuccess }"></i>{{ tr('series_tool_ok') }}</span>
                  <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.toolError }"></i>{{ tr('series_tool_error') }}</span>
                  <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.subAgent }"></i>{{ tr('series_sub_agent') }}</span>
                  <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.compaction }"></i>{{ tr('series_compaction') }}</span>
                </div>
                <div v-if="!summary.hasPerRequestSeries" class="inspector-notice">
                  <Info :size="15" />
                  <span>{{ tr('per_request_unavailable', { calls: formatCount(summary.requestCount ?? 0) }) }}</span>
                </div>
              </template>
              <div v-else class="inspector-notice">
                <Info :size="15" />
                <span>{{ tr('per_request_unavailable_no_calls') }}</span>
              </div>
            </div>

            <!-- Selected item strip -->
            <div v-if="selectedExplorerItem" class="selected-strip" role="status">
              <template v-if="summary.hasPerRequestSeries">
                <strong>#{{ selectedExplorerItem.seq }}</strong>
                <span>{{ selectedExplorerItem.operation || tr('requests') }}</span>
                <span class="mono">{{ formatClock(selectedExplorerItem.created_at) }}</span>
                <span>{{ tr('input_tokens') }} <b class="mono">{{ formatCompact(selectedExplorerItem.inputTokens) }}</b></span>
              </template>
              <template v-else>
                <strong>{{ tr('cycle_number', { cycle: selectedExplorerItem.cycle }) }}</strong>
                <span class="mono">{{ formatClock(selectedExplorerItem.startedAt) }}</span>
                <span>{{ tr('tool_count') }} <b class="mono">{{ selectedExplorerItem.toolCount }}</b></span>
                <span v-if="selectedExplorerItem.errorCount" class="danger">{{ tr('failure_count') }} <b class="mono">{{ selectedExplorerItem.errorCount }}</b></span>
                <span v-if="selectedExplorerItem.toolDurationMs != null" class="mono">{{ formatDuration(selectedExplorerItem.toolDurationMs) }}</span>
              </template>
              <div class="stepper">
                <IconButton size="small" :disabled="selectedExplorerIndex <= 0" :text="tr('previous_item')" :aria-label="tr('previous_item')" @click="stepExplorer(-1)">
                  <template #icon><Left :size="14" /></template>
                </IconButton>
                <IconButton size="small" :disabled="selectedExplorerIndex < 0 || selectedExplorerIndex >= explorerItems.length - 1" :text="tr('next_item')" :aria-label="tr('next_item')" @click="stepExplorer(1)">
                  <template #icon><Right :size="14" /></template>
                </IconButton>
              </div>
              <button
                type="button"
                class="strip-link"
                @click="summary.hasPerRequestSeries ? (activeTab = 'context') : inspectCycleInTimeline(selectedExplorerItem.cycle)"
              >
                <span>{{ summary.hasPerRequestSeries ? tr('inspect_context') : tr('view_cycle_events') }}</span>
                <Right :size="13" />
              </button>
            </div>

            <!-- Overview 2-column grid: Context Composition + Noteworthy Events -->
            <div class="inspector-overview-grid">
              <section class="overview-column">
                <div class="inspector-section-title">
                  <h3>{{ tr('context_composition') }}</h3>
                  <span>{{ summary.context.hasComposition ? tr('estimated') : tr('last_request_source') }}</span>
                </div>

                <div v-if="summary.context.hasComposition" class="composition-detail">
                  <VChart
                    v-if="active && compositionOption"
                    class="composition-donut"
                    :option="compositionOption"
                    autoresize
                    @click="activeTab = 'context'"
                  />
                  <div class="composition-parts">
                    <button
                      v-for="part in summary.context.parts"
                      :key="part.key"
                      type="button"
                      class="composition-part"
                      @click="activeTab = 'context'"
                    >
                      <span><i :style="{ background: part.color }"></i>{{ tr(`part_${part.key}`) }}</span>
                      <span class="mono">{{ formatCount(part.value) }}</span>
                      <small class="mono">{{ formatPercent(part.share) }}</small>
                    </button>
                  </div>
                </div>
                <div v-else class="context-fallback">
                  <div class="context-meter">
                    <span :style="{ width: `${summary.context.clampedPercent ?? 0}%` }" />
                  </div>
                  <div class="context-facts">
                    <span class="mono">{{ formatCompact(summary.context.latestTokens) }} tokens</span>
                    <span class="mono">
                      <template v-if="summary.context.window">
                        {{ formatCompact(summary.context.window) }} {{ tr('context_window') }}
                        <template v-if="summary.context.usageRatio !== null"> · {{ formatPercent(summary.context.usageRatio) }}</template>
                      </template>
                      <template v-else>{{ tr('unavailable') }}</template>
                    </span>
                  </div>
                  <p v-if="contextNoticeKey" class="inspector-description">
                    {{ tr(contextNoticeKey) }}
                    <button v-if="contextError" type="button" class="inline-retry" @click="loadContext">{{ tr('retry') }}</button>
                  </p>
                </div>

                <div v-if="summary.context.hasComposition && summary.context.window" class="context-window-bar">
                  <div class="context-meter"><span :style="{ width: `${summary.context.clampedPercent ?? 0}%` }" /></div>
                  <div class="context-facts">
                    <span class="mono">{{ formatCompact(summary.context.latestTokens) }} / {{ formatCompact(summary.context.window) }}</span>
                    <span class="mono">{{ formatPercent(summary.context.usageRatio) }}</span>
                  </div>
                </div>

                <!-- Token Usage Facts -->
                <div class="inspector-section-title sub-heading">
                  <h3>{{ tr('token_usage') }}</h3>
                  <span class="mono">{{ formatCompact(summary.usage.totalTokens) }}</span>
                </div>
                <dl class="inspector-facts">
                  <div><dt>{{ tr('input_tokens') }}</dt><dd class="mono">{{ formatCount(summary.usage.inputTokens) }}</dd></div>
                  <div><dt>{{ tr('output_tokens') }}</dt><dd class="mono">{{ formatCount(summary.usage.outputTokens) }}</dd></div>
                  <div><dt>{{ tr('reasoning_tokens') }}</dt><dd class="mono">{{ formatCount(summary.usage.reasoningTokens) }}</dd></div>
                  <div><dt>{{ tr('cache_tokens') }}</dt><dd class="mono">{{ formatCount(summary.usage.cacheReadTokens) }}</dd></div>
                  <div><dt>{{ tr('cache_hit_rate') }}</dt><dd class="mono">{{ formatPercent(summary.usage.cacheHitRate) }}</dd></div>
                </dl>
              </section>

              <section class="overview-column">
                <div class="inspector-section-title">
                  <h3>{{ tr('noteworthy') }}</h3>
                  <span class="mono">{{ tr('loaded_count', { count: summary.noteworthy.length }) }}</span>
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
          <span class="mono">{{ tr('loaded_count', { count: filteredTimeline.length }) }}</span>
        </div>
        <p class="inspector-description">{{ tr('timeline_hint') }}</p>

        <div class="timeline-toolbar">
          <a-input
            v-model:value="eventSearch"
            size="small"
            allow-clear
            :placeholder="tr('search_events')"
            :aria-label="tr('search_events')"
          />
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
            <span class="mono">{{ formatStamp(selectedEvent.created_at) }}</span>
            <template v-if="selectedEvent.cycle != null"> · {{ tr('cycle_number', { cycle: selectedEvent.cycle }) }}</template>
            · {{ statusLabel(selectedEvent) }}
            <template v-if="selectedEvent.duration_ms != null"> · <span class="mono">{{ formatDuration(selectedEvent.duration_ms) }}</span></template>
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
                <td class="mono">{{ formatClock(entry.created_at) }}</td>
                <td>
                  <button type="button" class="table-link-btn" @click="selectedEvent = entry">
                    {{ eventTitle(entry) }}
                  </button>
                  <small v-if="entry.kind === 'tool' && (entry.error_code || entry.summary)">
                    {{ [entry.error_code, entry.summary].filter(Boolean).join(' · ') }}
                  </small>
                  <small v-else-if="entry.kind === 'error' && entry.text">{{ entry.text.slice(0, 120) }}</small>
                </td>
                <td class="mono">{{ entry.cycle ?? '—' }}</td>
                <td :class="{ danger: entryDanger(entry) }">{{ statusLabel(entry) }}</td>
                <td class="mono">{{ entry.duration_ms != null ? formatDuration(entry.duration_ms) : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ tr('no_data') }}</p>

        <!-- Tool Execution Ledger -->
        <div class="inspector-section-title ledger-title">
          <h3>{{ tr('tool_ledger') }}</h3>
          <span class="mono">{{ formatCount(summary.tools.length) }}</span>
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
                <td class="mono">{{ tool.cycle ?? '—' }}</td>
                <td :class="{ danger: tool.isFailed }">{{ statusLabel(tool) }}</td>
                <td class="mono">{{ formatDuration(tool.durationMs) }}</td>
                <td class="summary-cell">{{ tool.error_code || tool.summary || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ t('workspace.taskAgentSpace.no_tools') }}</p>
      </section>

      <!-- CONTEXT -->
      <section v-else-if="activeTab === 'context'" class="inspector-section" :aria-label="tr('context')">
        <div class="inspector-section-title">
          <h3>{{ tr('context') }}</h3>
          <IconButton size="small" :loading="contextLoading" :text="tr('refresh')" :aria-label="tr('refresh')" @click="loadContext">
            <template #icon><Refresh :size="15" /></template>
          </IconButton>
        </div>
        <p class="inspector-description">{{ tr('context_hint') }}</p>

        <div class="inspector-metrics context-metrics">
          <div>
            <span>{{ tr('latest_context') }}</span>
            <strong class="mono">{{ formatCount(summary.context.latestTokens) }}</strong>
            <small>
              <template v-if="summary.context.counts">
                {{ tr('visible_messages') }} {{ formatCount(summary.context.counts.modelVisibleMessages) }} · {{ tr('raw_history') }} {{ formatCount(summary.context.counts.rawHistoryMessages) }}
              </template>
              <template v-else>{{ summary.context.latestSource === 'last_request' ? tr('last_request_source') : tr('unavailable') }}</template>
            </small>
          </div>
          <div>
            <span>{{ tr('token_usage') }}</span>
            <strong class="mono">{{ formatCompact(summary.usage.inputTokens) }} / {{ formatCompact(summary.usage.outputTokens) }}</strong>
            <small>{{ tr('token_usage_hint') }}</small>
          </div>
          <div>
            <span>{{ tr('cache_hit_rate') }}</span>
            <strong class="mono">{{ formatPercent(summary.usage.cacheHitRate) }}</strong>
            <small v-if="summary.usage.cacheReadTokens !== null && summary.usage.cacheInputTokens !== null">
              {{ formatCompact(summary.usage.cacheReadTokens) }} / {{ formatCompact(summary.usage.cacheInputTokens) }}
            </small>
            <small v-else>{{ tr('unavailable') }}</small>
          </div>
        </div>

        <div v-if="contextNoticeKey" class="inspector-notice">
          <Info :size="15" />
          <span>
            {{ tr(contextNoticeKey) }}
            <button v-if="contextError" type="button" class="inline-retry" @click="loadContext">{{ tr('retry') }}</button>
          </span>
        </div>

        <template v-if="summary.context.hasComposition">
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
              <b class="mono">{{ formatCount(part.value) }}</b>
              <small class="mono">({{ formatPercent(part.share) }})</small>
            </span>
          </div>
          <p class="inspector-description">{{ tr('context_allocation_note') }}</p>
        </template>

        <dl class="inspector-facts context-facts-list">
          <div><dt>{{ tr('context_window') }}</dt><dd class="mono">{{ formatCount(summary.context.window) }}</dd></div>
          <div><dt>{{ tr('compaction_threshold') }}</dt><dd class="mono">{{ formatCount(summary.context.compactionThreshold) }}</dd></div>
          <div><dt>{{ tr('max_output_tokens') }}</dt><dd class="mono">{{ formatCount(summary.context.maxOutputTokens) }}</dd></div>
          <div><dt>{{ tr('output_reserve') }}</dt><dd class="mono">{{ formatCount(summary.context.outputReserve) }}</dd></div>
          <div><dt>{{ tr('context_version') }}</dt><dd class="mono" :title="summary.context.contextVersion || ''">{{ summary.context.contextVersion ? summary.context.contextVersion.slice(0, 16) : '—' }}</dd></div>
          <div v-if="summary.context.compactionStatus">
            <dt>{{ tr('compaction') }}</dt>
            <dd>{{ te(`workspace.taskAgentSpace.context_compact_${summary.context.compactionStatus.status}`) ? t(`workspace.taskAgentSpace.context_compact_${summary.context.compactionStatus.status}`) : summary.context.compactionStatus.status }}</dd>
          </div>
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
          <span class="mono">{{ formatCount(summary.context.compactionEvents.length) }}</span>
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
                <td class="mono">{{ formatStamp(event.created_at) }}</td>
                <td>{{ eventTitle(event) }}</td>
                <td class="mono">{{ event.cycle ?? '—' }}</td>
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
          <span class="mono">{{ formatCount(summary.agentLanes.length) }}</span>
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
            <span v-else class="agent-meta mono">{{ lane.childSessionId || lane.id }}</span>
            <span v-if="lane.isParent" class="agent-token-pair">
              {{ tr('input_tokens') }} <b class="mono">{{ formatCompact(lane.inputTokens) }}</b> · {{ tr('output_tokens') }} <b class="mono">{{ formatCompact(lane.outputTokens) }}</b>
            </span>
            <span v-else class="agent-token-pair">{{ formatStamp(lane.createdAt) }}</span>
          </button>
        </div>

        <template v-if="summary.subtasks.length">
          <div class="inspector-section-title lane-heading">
            <h3>{{ tr('collaboration_lanes') }}</h3>
          </div>
          <div class="agent-lanes">
            <div v-for="lane in summary.agentLanes" :key="lane.id" class="agent-lane">
              <span>{{ lane.isParent ? (lane.agentName || tr('parent_task')) : `${t('workspace.taskAgentSpace.sub_agent')} #${lane.index}` }}</span>
              <div class="lane-track">
                <button
                  type="button"
                  class="lane-segment"
                  :class="{ 'is-parent': lane.isParent, danger: !lane.isParent && lane.entry?.isFailed }"
                  :style="{ left: `${lane.left}%`, width: `${Math.min(lane.width, 100 - lane.left)}%` }"
                  :title="`${formatClock(lane.createdAt)} → ${lane.endedAt ? formatClock(lane.endedAt) : tr('in_progress')}`"
                  @click="selectedAgentId = lane.id"
                />
              </div>
            </div>
          </div>
        </template>

        <section v-if="selectedAgentLane && !selectedAgentLane.isParent" class="agent-handoff">
          <div class="inspector-section-title">
            <h3>{{ t('workspace.taskAgentSpace.sub_agent') }} #{{ selectedAgentLane.index }}</h3>
            <button type="button" class="action-link-btn" @click="emit('open-subtask', selectedAgentLane.entry)">
              {{ tr('open_subtask') }}
            </button>
          </div>
          <p class="event-detail-meta">
            <span class="mono">{{ selectedAgentLane.childSessionId }}</span>
            · {{ statusLabel(selectedAgentLane.entry) }}
            <template v-if="selectedAgentLane.cycle != null"> · {{ tr('cycle_number', { cycle: selectedAgentLane.cycle }) }}</template>
          </p>
          <p v-if="selectedAgentLane.error" class="event-detail-text danger">{{ selectedAgentLane.error }}</p>
          <p v-else-if="selectedAgentLane.finalOutput" class="event-detail-text">{{ selectedAgentLane.finalOutput }}</p>
        </section>

        <p v-if="!summary.subtasks.length" class="inspector-empty">{{ t('workspace.taskAgentSpace.no_subtasks') }}</p>

        <template v-if="summary.childMcpRuns.length">
          <div class="inspector-section-title ledger-title">
            <h3>{{ tr('child_mcp_runs') }}</h3>
            <span class="mono">{{ formatCount(summary.childMcpRuns.length) }}</span>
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
        <div class="inspector-section-title">
          <h3>{{ tr('timing_title') }}</h3>
          <IconButton size="small" :loading="contextLoading" :text="tr('refresh')" :aria-label="tr('refresh')" @click="refreshAll">
            <template #icon><Refresh :size="15" /></template>
          </IconButton>
        </div>
        <p class="inspector-description">{{ tr('timing_hint') }}</p>

        <div class="inspector-metrics">
          <div>
            <span>{{ tr('duration') }}</span>
            <strong class="mono">{{ formatDuration(timingData ? timingData.task_wall_ms : summary.timing.wallMs) }}</strong>
            <small>{{ tr(timingData ? 'timing_task_wall' : 'wall_clock_detail') }}</small>
          </div>
          <div>
            <span>{{ tr(timingData ? 'timing_llm_work' : 'tool_work') }}</span>
            <strong class="mono">{{ formatDuration(timingData ? timingData.llm_work_ms : summary.timing.toolDurationTotalMs) }}</strong>
            <small>{{ tr(timingData ? 'timing_cumulative' : 'measured_tools', timingData ? {} : { measured: summary.timing.measuredToolCount, total: summary.tools.length }) }}</small>
          </div>
          <div>
            <span>{{ tr(timingData ? 'timing_tool_work' : 'requests') }}</span>
            <strong class="mono">{{ formatDuration(timingData ? timingData.tool_work_ms : summary.timing.modelDurationTotalMs) }}</strong>
            <small>{{ tr(timingData ? 'timing_launch_separate' : 'llm_timing_note') }}</small>
          </div>
          <div>
            <span>{{ tr(timingData ? 'timing_ttft_median' : 'cycles') }}</span>
            <strong class="mono">{{ timingData ? (timingMedian('first_token_ms') == null ? tr('timing_not_captured') : formatDuration(timingMedian('first_token_ms'))) : formatCount(summary.cycleCount) }}</strong>
            <small>{{ timingData ? tr('timing_ttft_coverage', { count: timingData.ttft_samples || 0, total: timingData.requests.length }) : tr('cycle_count') }}</small>
          </div>
        </div>

        <div v-if="timingData" class="timing-reference-summary">
          <section>
            <div class="inspector-section-title"><h3>{{ tr('timing_wall_breakdown') }}</h3></div>
            <p class="inspector-description">{{ tr('timing_wall_scope', { duration: formatDuration(timingData.wall_ms) }) }}</p>
            <div class="timing-strip timing-wall-strip" :aria-label="tr('timing_wall_breakdown')">
              <button v-for="stage in timingStages" :key="stage.kind" type="button" :style="{ flex: stage.value, background: timingColors[stage.kind] || timingColors.unattributed }" :title="`${tr(`timing_${stage.kind}`)} · ${formatDuration(stage.value)}`" :aria-label="`${tr(`timing_${stage.kind}`)} · ${formatDuration(stage.value)}`" @click="selectTimingSpan(timingData.spans.find(span => span.kind === stage.kind) || timingData.segments.find(span => span.kind === stage.kind))" />
            </div>
            <div class="timing-stage-list">
              <div v-for="stage in timingStages" :key="stage.kind">
                <span><i :style="{ background: timingColors[stage.kind] || timingColors.unattributed }"></i>{{ tr(`timing_${stage.kind}`) }}</span>
                <b class="mono">{{ formatDuration(stage.value) }}</b>
                <small class="mono">{{ timingData.wall_ms > 0 ? formatPercent(stage.value / timingData.wall_ms) : '—' }}</small>
              </div>
            </div>
          </section>
          <section>
            <div class="inspector-section-title"><h3>{{ tr('timing_focus') }}</h3></div>
            <p class="inspector-description">{{ tr('timing_focus_help') }}</p>
            <button v-for="span in timingGaps" :key="span.id" type="button" class="timing-gap" @click="selectTimingSpan(span, true)">
              <span><strong>{{ span.cycle_index != null ? tr('cycle_number', { cycle: span.cycle_index }) + ' · ' : '' }}{{ tr(`timing_${span.kind}`) }}</strong><small>{{ formatClock(span.start) }} → {{ formatClock(span.end) }}</small></span>
              <b class="mono">{{ formatDuration(span.end - span.start) }}</b>
            </button>
            <p v-if="!timingGaps.length" class="inspector-empty compact">{{ tr('timing_no_gaps') }}</p>
          </section>
        </div>

        <div v-else class="timing-summary">
          <section>
            <div class="inspector-section-title"><h3>{{ tr('tool_breakdown') }}</h3></div>
            <template v-if="summary.timing.toolDurationTotalMs !== null && summary.timing.toolBreakdown.length">
              <div class="timing-strip" aria-hidden="true">
                <span
                  v-for="(group, idx) in summary.timing.toolBreakdown.filter(item => item.totalMs > 0)"
                  :key="group.key"
                  :style="{ flexGrow: group.totalMs, background: toolBreakdownColors[idx % toolBreakdownColors.length] }"
                  :title="`${toolLabel(group)}: ${formatDuration(group.totalMs)}`"
                />
              </div>
              <div class="timing-stage-list">
                <div v-for="(group, idx) in summary.timing.toolBreakdown" :key="group.key">
                  <span>
                    <i :style="{ background: toolBreakdownColors[idx % toolBreakdownColors.length] }"></i>
                    {{ toolLabel(group) }}
                    <small class="count-tag">×{{ group.count }}</small>
                  </span>
                  <b class="mono">{{ formatDuration(group.totalMs) }}</b>
                  <small class="mono">{{ group.totalMs != null ? formatPercent(group.share) : '—' }}</small>
                </div>
              </div>
            </template>
            <p v-else class="inspector-empty">{{ tr('no_tool_duration') }}</p>
          </section>

          <section>
            <div class="inspector-section-title"><h3>{{ tr('slowest_tools') }}</h3></div>
            <div v-if="summary.timing.slowestTools.length" class="slowest-list">
              <button
                v-for="tool in summary.timing.slowestTools"
                :key="tool.id"
                type="button"
                class="timing-gap"
                @click="emit('open-tool', tool)"
              >
                <span>
                  <strong>{{ toolLabel(tool) }}</strong>
                  <small>
                    <template v-if="tool.cycle != null">{{ tr('cycle_number', { cycle: tool.cycle }) }} · </template>
                    {{ formatClock(tool.created_at) }}
                    <template v-if="tool.summary"> · {{ tool.summary }}</template>
                  </small>
                </span>
                <b class="mono" :class="{ danger: tool.isFailed }">{{ formatDuration(tool.durationMs) }}</b>
              </button>
            </div>
            <p v-else class="inspector-empty">{{ tr('no_tool_duration') }}</p>
          </section>
        </div>

        <div class="timing-chart-heading">
          <div>
            <h3>{{ tr('timing_waterfall') }}</h3>
            <p class="inspector-description">{{ tr('timing_waterfall_hint') }}</p>
          </div>
          <div class="timing-chart-controls">
            <a-segmented
              v-model:value="timingGroup"
              :options="[
                { label: tr('timing_group_cycles'), value: 'cycles' },
                { label: tr('timing_group_calls'), value: 'calls' },
              ]"
            />
            <label class="timing-children-toggle">
              <a-switch v-model:checked="timingIncludeChildren" size="small" />
              {{ tr('timing_show_children') }}
            </label>
            <IconButton size="small" :text="tr('timing_full_range')" @click="timingChart?.dispatchAction({ type: 'dataZoom', dataZoomIndex: 0, start: 0, end: 100 })">
              <template #icon><Timeline :size="14" /></template>
            </IconButton>
          </div>
        </div>
        <div v-if="active && timingPlot.bars.length" class="timing-waterfall-scroll">
          <VChart
            ref="timingChart"
            class="timing-waterfall"
            :option="timingOption"
            autoresize
            :style="{ height: `${Math.max(250, Math.min(620, timingPlot.lanes.length * 34 + 100))}px` }"
            :aria-label="tr('timing_waterfall')"
            @click="timingChartClick"
          />
        </div>
        <p v-else class="inspector-empty">{{ tr('no_data') }}</p>
        <div v-if="timingSelectedSpan" class="timing-selected-detail">
          <strong>{{ timingSpanLabel(timingSourceSpan(timingSelectedSpan)) }}</strong>
          <span>{{ formatClock(timingSelectedSpan.start) }} → {{ formatClock(timingSelectedSpan.end) }}</span>
          <span class="mono">{{ timingSelectedSpan.confirmed ? formatDuration(timingSelectedSpan.end - timingSelectedSpan.start) : tr('timing_unmeasured') }}</span>
        </div>

        <template v-if="timingData">
          <div class="inspector-section-title ledger-title">
            <h3>{{ tr('timing_request_details') }}</h3>
            <span class="mono">{{ formatCount(timingData.requests.length) }}</span>
          </div>
          <div v-if="timingData.requests.length" class="inspector-table-wrapper">
            <table class="inspector-table timing-request-table">
              <thead><tr><th>{{ tr('requests') }}</th><th>{{ tr('timing_total') }}</th><th>TTFT</th><th>TTFC</th><th>{{ tr('timing_first_text') }}</th><th></th></tr></thead>
              <tbody>
                <tr v-for="request in timingData.requests" :key="request.request_id">
                  <td><strong>#{{ request.seq ?? '—' }} · {{ request.model || '—' }}</strong><small>{{ tr('cycle_number', { cycle: request.cycle_index ?? '—' }) }} · {{ request.operation || request.purpose || '—' }}</small></td>
                  <td class="mono">{{ formatDuration(request.duration_ms) }}</td>
                  <td class="mono">{{ formatDuration(request.first_token_ms) }}</td>
                  <td class="mono">{{ formatDuration(request.first_chunk_ms) }}</td>
                  <td class="mono">{{ formatDuration(request.first_text_ms) }}</td>
                  <td><button type="button" class="table-link-btn" @click="inspectTimingRequest(request)">{{ tr('inspect_request') }}</button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="inspector-empty">{{ tr('no_data') }}</p>
        </template>

        <div class="inspector-section-title ledger-title">
          <h3>{{ tr('cycle_timing_table') }}</h3>
          <span class="mono">{{ formatCount(summary.cycleRows.length) }}</span>
        </div>
        <div v-if="summary.cycleRows.length" class="inspector-table-wrapper">
          <table class="inspector-table">
            <thead>
              <tr>
                <th>{{ tr('col_cycle') }}</th>
                <th>{{ tr('col_time') }}</th>
                <th>{{ tr('span') }}</th>
                <th>{{ tr('tool_count') }}</th>
                <th>{{ tr('tool_work') }}</th>
                <th>{{ tr('failure_count') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in summary.cycleRows" :key="row.id">
                <td>
                  <button type="button" class="table-link-btn" @click="inspectCycleInTimeline(row.cycle)">
                    {{ tr('cycle_number', { cycle: row.cycle }) }}
                  </button>
                </td>
                <td class="mono">{{ formatClock(row.startedAt) }}</td>
                <td class="mono">{{ formatDuration(row.spanMs) }}</td>
                <td class="mono">{{ row.toolCount }}</td>
                <td class="mono">{{ formatDuration(row.toolDurationMs) }}</td>
                <td class="mono" :class="{ danger: row.errorCount > 0 }">{{ row.errorCount }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="inspector-empty">{{ tr('no_data') }}</p>
      </section>
    </main>

    <a-drawer v-model:open="timingDetailsOpen" :title="timingSelectedSpan ? timingSpanLabel(timingSourceSpan(timingSelectedSpan)) : tr('timing_waterfall')" :width="420" @close="timingDetailsOpen = false">
      <template v-if="timingSelectedSpan">
        <dl class="timing-detail-facts">
          <div><dt>{{ tr('timing_start') }}</dt><dd class="mono">{{ formatClock(timingSelectedSpan.start) }}</dd></div>
          <div><dt>{{ tr('timing_end') }}</dt><dd class="mono">{{ timingSelectedSpan.confirmed === false ? tr('timing_unclosed') : formatClock(timingSelectedSpan.end) }}</dd></div>
          <div><dt>{{ tr('timing_total') }}</dt><dd class="mono">{{ timingSelectedSpan.confirmed === false ? tr('timing_unmeasured') : formatDuration(timingSelectedSpan.end - timingSelectedSpan.start) }}</dd></div>
          <div v-if="timingSelectedSpan.cycle_index != null"><dt>{{ tr('cycle') }}</dt><dd class="mono">{{ timingSelectedSpan.cycle_index }}</dd></div>
          <div v-if="timingSelectedDetails"><dt>{{ timingSelectedDetails.model ? tr('requests') : tr('tool') }}</dt><dd>{{ timingSelectedDetails.model || timingSelectedDetails.tool_name || '—' }}</dd></div>
          <div v-if="timingSelectedDetails?.status"><dt>{{ tr('status') }}</dt><dd>{{ timingSelectedDetails.status }}</dd></div>
        </dl>
        <div class="timing-detail-actions">
          <button v-if="timingSourceSpan(timingSelectedSpan).request_id" type="button" class="table-link-btn" @click="inspectTimingRequest(timingSelectedDetails)">{{ tr('inspect_request') }}</button>
          <button v-if="timingSourceSpan(timingSelectedSpan).execution_id && timingToolEntry(timingSelectedSpan)" type="button" class="table-link-btn" @click="emit('open-tool', timingToolEntry(timingSelectedSpan)); timingDetailsOpen = false">{{ tr('open_source_tool') }}</button>
          <button v-if="timingSelectedSpan.child" type="button" class="table-link-btn" @click="emit('open-subtask', timingSelectedSpan.child); timingDetailsOpen = false">{{ tr('open_subtask') }}</button>
        </div>
      </template>
    </a-drawer>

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
  --inspector-line: var(--border-color-base, #e4e8eb);
  --inspector-chrome: var(--gray-background, #f6f7f9);
  --inspector-hover: var(--more-hover-background, #f1f4f6);
  --inspector-muted: var(--site-secondary-text-color, #82909a);
  --inspector-text: var(--site-text-color, #1f2329);
  --inspector-bg: var(--component-background, #ffffff);
  --inspector-accent: var(--color-primary, #28c5e5);
  container-type: inline-size;
  container-name: task-inspector;
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  background: var(--inspector-bg);
  color: var(--inspector-text);
}

.inspector-header {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 20px 24px 16px;
  border-bottom: 1px solid var(--inspector-line);
  flex-shrink: 0;
}

.inspector-mark {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
  color: var(--inspector-accent);
}

.inspector-heading-main {
  flex: 1;
  min-width: 0;
}

.inspector-heading-main h2 {
  margin: 0 0 4px;
  font-size: 19px;
  font-weight: 600;
  line-height: 1.35;
}

.inspector-heading-main p {
  margin: 0;
  overflow: hidden;
  color: var(--inspector-muted);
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

.inspector-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 24px;
  border-bottom: 1px solid var(--inspector-line);
  overflow-x: auto;
  flex-shrink: 0;
}

.inspector-nav button {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 6px 0;
  padding: 7px 11px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--inspector-muted);
  font: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
}

.inspector-nav button:hover {
  background: var(--inspector-chrome);
  color: var(--inspector-text);
}

.inspector-nav button.selected {
  color: var(--inspector-accent);
  font-weight: 500;
}

.inspector-nav button.selected::after {
  content: '';
  position: absolute;
  left: 11px;
  right: 11px;
  bottom: -6px;
  height: 2px;
  border-radius: 1px;
  background: var(--inspector-accent);
}

.inspector-read-time {
  margin-left: auto;
  color: var(--inspector-muted);
  font-size: 11px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.inspector-content {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 22px 24px 36px;
}

.inspector-section {
  max-width: 1080px;
  margin: 0 auto;
}

.mono, code {
  font-family: Consolas, "SFMono-Regular", Menlo, monospace;
  font-variant-numeric: tabular-nums;
}

.danger {
  color: var(--error-color, #b4453c) !important;
}

.inspector-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding-bottom: 20px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--inspector-line);
}

.inspector-metrics.context-metrics {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.inspector-metrics > div {
  min-width: 0;
  padding-left: 18px;
  border-left: 1px solid var(--inspector-line);
}

.inspector-metrics > div:first-child {
  padding-left: 0;
  border-left: 0;
}

.inspector-metrics span {
  display: block;
  color: var(--inspector-muted);
  font-size: 11px;
}

.inspector-metrics strong {
  display: block;
  margin: 7px 0;
  font-size: 23px;
  font-weight: 500;
  line-height: 1.3;
  overflow-wrap: anywhere;
}

.inspector-metrics strong > small {
  display: inline;
  font-size: 12px;
  font-weight: 400;
  color: var(--inspector-muted);
}

.inspector-metrics > div > small {
  display: block;
  color: var(--inspector-muted);
  font-size: 11px;
  line-height: 1.6;
}

.overview-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 24px;
  margin: -8px 0 22px;
  color: var(--inspector-muted);
  font-size: 11px;
}

.overview-facts b {
  margin-left: 5px;
  color: var(--inspector-text);
  font-weight: 500;
}

.overview-explorer.has-items {
  display: grid;
  grid-template-columns: 184px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

.overview-detail {
  min-width: 0;
}

.overview-sidebar {
  position: sticky;
  top: 0;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
  overflow: hidden;
  background: var(--inspector-bg);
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
  color: var(--inspector-muted);
  font-size: 11px;
}

.overview-sidebar-search {
  width: calc(100% - 20px);
  margin: 0 10px 10px;
}

.overview-sidebar-scroll {
  max-height: 440px;
  overflow: auto;
  scrollbar-width: thin;
}

.overview-sidebar-row {
  display: block;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-top: 1px solid var(--inspector-line);
  border-left: 3px solid transparent;
  background: transparent;
  color: var(--inspector-text);
  text-align: left;
  cursor: pointer;
}

.overview-sidebar-row:hover {
  background: var(--inspector-hover);
}

.overview-sidebar-row.selected {
  background: var(--inspector-hover);
  border-left-color: var(--inspector-accent);
}

.overview-sidebar-row.selected strong {
  color: var(--inspector-accent);
}

.sidebar-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
}

.sidebar-row-sub,
.sidebar-row-meta {
  display: block;
  margin-top: 4px;
  overflow: hidden;
  color: var(--inspector-muted);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trend-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.trend-heading h3,
.inspector-section-title h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.trend-heading p,
.inspector-description {
  margin: 6px 0 14px;
  color: var(--inspector-muted);
  font-size: 11px;
  line-height: 1.75;
}

.inspector-chart {
  width: 100%;
  height: 250px;
}

.inspector-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin: 8px 0 14px;
  color: var(--inspector-muted);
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
  font-weight: 500;
  color: var(--inspector-text);
}

.inspector-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 12px 0 16px;
  padding: 11px 13px;
  border: 1px solid var(--inspector-line);
  border-radius: 5px;
  color: var(--inspector-muted);
  font-size: 11px;
  line-height: 1.7;
}

.inspector-notice > svg {
  flex-shrink: 0;
  margin-top: 2px;
}

.selected-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin: 14px 0 6px;
  padding: 12px 0;
  border-block: 1px solid var(--inspector-line);
  font-size: 12px;
}

.selected-strip > span {
  color: var(--inspector-muted);
}

.selected-strip > span b {
  color: var(--inspector-text);
  font-weight: 500;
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
  color: var(--inspector-accent);
  font: inherit;
  font-size: 11px;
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

.inspector-overview-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 28px;
  margin-top: 22px;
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

.inspector-section-title > span {
  color: var(--inspector-muted);
  font-size: 11px;
}

.sub-heading {
  margin-top: 24px;
}

.ledger-title {
  margin-top: 28px;
}

.composition-detail {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 14px 0 12px;
  min-width: 0;
}

.composition-donut {
  width: 132px;
  height: 148px;
  flex-shrink: 0;
}

.composition-parts {
  flex: 1;
  min-width: 0;
}

.composition-part {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 6px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--inspector-text);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
}

.composition-part:hover {
  background: var(--inspector-hover);
}

.composition-part > span:first-child {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: 1;
  min-width: 0;
  text-align: left;
}

.composition-part i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.composition-part small {
  width: 44px;
  text-align: right;
  color: var(--inspector-muted);
  font-size: 10px;
}

.context-meter {
  height: 7px;
  margin: 12px 0 8px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--inspector-chrome);
}

.context-meter span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--inspector-accent);
}

.context-facts {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  color: var(--inspector-muted);
  font-size: 11px;
}

.context-window-bar {
  margin-top: 6px;
}

.inspector-composition {
  display: flex;
  height: 14px;
  gap: 1px;
  margin: 14px 0 10px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--inspector-chrome);
}

.inspector-composition > span {
  min-width: 2px;
  height: 100%;
}

.inspector-facts {
  margin: 8px 0 0;
}

.inspector-facts > div {
  display: flex;
  align-items: baseline;
  gap: 14px;
  padding: 9px 0;
  border-bottom: 1px solid var(--inspector-line);
  font-size: 12px;
}

.inspector-facts dt {
  color: var(--inspector-muted);
}

.inspector-facts dd {
  margin: 0 0 0 auto;
  overflow-wrap: anywhere;
}

.noteworthy-event {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 12px 0;
  border: 0;
  border-bottom: 1px solid var(--inspector-line);
  background: transparent;
  color: var(--inspector-text);
  text-align: left;
  cursor: pointer;
}

.noteworthy-event:hover {
  color: var(--inspector-accent);
}

.noteworthy-event > svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--inspector-muted);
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
  margin-top: 4px;
  color: var(--inspector-muted);
  font-size: 11px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.timeline-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 14px 0 16px;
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
  border: 1px solid var(--inspector-line);
  border-radius: 14px;
  background: var(--inspector-chrome);
  color: var(--inspector-text);
  font-size: 11px;
  cursor: pointer;
}

.event-detail {
  margin: 14px 0 18px;
  padding: 15px 16px;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
  background: var(--inspector-chrome);
}

.event-detail-meta {
  margin: 4px 0 10px;
  color: var(--inspector-muted);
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
  border: 1px solid var(--inspector-line);
  border-radius: 5px;
  background: var(--inspector-bg);
  font-size: 11px;
  line-height: 1.6;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.event-detail-actions {
  display: flex;
  gap: 12px;
  margin-top: 10px;
}

.inspector-table-wrapper {
  overflow-x: auto;
}

.inspector-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.inspector-table th,
.inspector-table td {
  padding: 10px 8px;
  border-bottom: 1px solid var(--inspector-line);
  text-align: left;
  vertical-align: top;
}

.inspector-table th {
  color: var(--inspector-muted);
  font-size: 11px;
  font-weight: 400;
  white-space: nowrap;
}

.inspector-table td small {
  display: block;
  margin-top: 3px;
  color: var(--inspector-muted);
  font-size: 10px;
  overflow-wrap: anywhere;
}

.inspector-table tr.selected-event {
  background: var(--inspector-chrome);
}

.summary-cell {
  max-width: 260px;
  overflow: hidden;
  color: var(--inspector-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  margin: 16px 0 20px;
}

.agent-card {
  display: block;
  padding: 14px 16px;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
  background: transparent;
  color: var(--inspector-text);
  text-align: left;
  cursor: pointer;
}

.agent-card:hover {
  background: var(--inspector-hover);
}

.agent-card.selected {
  border-color: var(--inspector-accent);
}

.agent-card small,
.agent-card .agent-meta,
.agent-card .agent-token-pair {
  display: block;
  color: var(--inspector-muted);
  font-size: 11px;
}

.agent-card strong {
  display: block;
  margin: 8px 0 6px;
  font-size: 14px;
  font-weight: 500;
}

.agent-card .agent-token-pair {
  margin-top: 10px;
}

.agent-card .agent-token-pair b {
  color: var(--inspector-text);
  font-weight: 500;
}

.lane-heading {
  margin-top: 22px;
}

.agent-lanes {
  margin: 12px 0 22px;
  padding: 14px;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
}

.agent-lane {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 10px 0;
}

.agent-lane > span {
  width: 110px;
  flex-shrink: 0;
  font-size: 11px;
  overflow-wrap: anywhere;
}

.lane-track {
  position: relative;
  flex: 1;
  min-width: 0;
  height: 22px;
  border-radius: 3px;
  background: var(--inspector-chrome);
}

.lane-segment {
  position: absolute;
  top: 3px;
  height: 16px;
  min-width: 4px;
  padding: 0;
  border: 0;
  border-radius: 2px;
  background: #469ab5;
  opacity: 0.85;
  cursor: pointer;
}

.lane-segment.is-parent {
  background: #647587;
}

.lane-segment.danger {
  background: #b4453c;
}

.agent-handoff {
  margin: 16px 0;
  padding: 15px 16px;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
}

.timing-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 28px;
  margin: 8px 0 22px;
}

.timing-strip {
  display: flex;
  height: 16px;
  gap: 1px;
  margin: 14px 0;
  overflow: hidden;
  border-radius: 3px;
}

.timing-strip > span {
  min-width: 3px;
  height: 100%;
}

.timing-stage-list > div {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid var(--inspector-line);
  font-size: 12px;
}

.timing-stage-list > div > span {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: 1;
  min-width: 0;
}

.timing-stage-list i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.timing-stage-list .count-tag {
  color: var(--inspector-muted);
  font-size: 10px;
}

.timing-stage-list b {
  font-weight: 500;
}

.timing-stage-list > div > small {
  width: 46px;
  text-align: right;
  color: var(--inspector-muted);
  font-size: 11px;
}

.timing-gap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  padding: 11px 0;
  border: 0;
  border-bottom: 1px solid var(--inspector-line);
  background: transparent;
  color: var(--inspector-text);
  text-align: left;
  cursor: pointer;
}

.timing-gap:hover {
  color: var(--inspector-accent);
}

.timing-gap > span {
  min-width: 0;
}

.timing-gap strong {
  display: block;
  font-size: 12px;
  font-weight: 500;
}

.timing-gap small {
  display: block;
  margin-top: 4px;
  color: var(--inspector-muted);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.timing-gap b {
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}

.timing-chart-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin: 24px 0 12px;
}

.timing-chart-heading h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.timing-chart-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.timing-children-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--inspector-muted);
  font-size: 11px;
  white-space: nowrap;
}

.timing-waterfall-scroll {
  overflow: auto;
  border: 1px solid var(--inspector-line);
  border-radius: 6px;
}

.timing-waterfall {
  width: 100%;
  min-width: 520px;
}

.timing-selected-detail {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 10px 0 18px;
  padding: 10px 12px;
  border: 1px solid var(--inspector-line);
  border-radius: 5px;
  color: var(--inspector-muted);
  font-size: 11px;
}

.timing-selected-detail strong {
  color: var(--inspector-text);
  font-weight: 500;
}

.timing-selected-detail .mono {
  margin-left: auto;
  color: var(--inspector-text);
}

.timing-reference-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 32px;
  margin: 22px 0 26px;
}

.timing-wall-strip {
  display: flex;
  height: 18px;
  gap: 1px;
  margin: 18px 0;
}

.timing-wall-strip button {
  min-width: 2px;
  height: 18px;
  padding: 0;
  border: 0;
  border-radius: 0;
  cursor: pointer;
}

.timing-detail-facts {
  margin: 0;
}

.timing-detail-facts > div {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--inspector-line);
}

.timing-detail-facts dt {
  color: var(--inspector-muted);
}

.timing-detail-facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.timing-detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 22px;
}

.timing-request-table strong {
  display: block;
  font-weight: 500;
}

.timing-request-table small {
  display: block;
  margin-top: 4px;
  color: var(--inspector-muted);
  font-size: 10px;
}

.inspector-empty {
  padding: 22px 0;
  color: var(--inspector-muted);
  font-size: 12px;
  text-align: center;
}

.inspector-empty.compact {
  padding: 14px 10px;
  margin: 0;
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
  color: var(--inspector-muted);
  font-size: 12px;
  line-height: 1.7;
}

@container task-inspector (max-width: 900px) {
  .overview-explorer.has-items {
    grid-template-columns: 164px minmax(0, 1fr);
    gap: 18px;
  }

  .inspector-overview-grid,
  .timing-summary,
  .timing-reference-summary {
    grid-template-columns: minmax(0, 1fr);
    gap: 22px;
  }
}

@container task-inspector (max-width: 680px) {
  .inspector-header,
  .inspector-nav {
    padding-inline: 16px;
  }

  .inspector-content {
    padding: 18px 16px 28px;
  }

  .inspector-read-time {
    display: none;
  }

  .inspector-metrics,
  .inspector-metrics.context-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
  }

  .inspector-metrics > div {
    padding-left: 0;
    border-left: 0;
  }

  .overview-explorer.has-items {
    display: block;
  }

  .overview-sidebar {
    position: static;
    margin-bottom: 18px;
  }

  .overview-sidebar-scroll {
    max-height: 180px;
  }
}

.theme-dark .task-inspector {
  --inspector-line: #30363b;
  --inspector-chrome: #ffffff08;
  --inspector-hover: #ffffff10;
}
</style>
