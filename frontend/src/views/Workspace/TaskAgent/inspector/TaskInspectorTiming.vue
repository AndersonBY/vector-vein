<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { theme } from 'ant-design-vue'
import { graphic, use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { CustomChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, TooltipComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import IconButton from '@/components/IconButton.vue'
import { Info, Refresh, Timeline } from '@/icons'
import { createInspectorTranslator, formatDurationMs, requestKeyOf } from './overview.js'
import { escapeHtml } from './chartTooltip.js'

use([CanvasRenderer, CustomChart, DataZoomComponent, GridComponent, TooltipComponent])

const props = defineProps({
  detail: { type: Object, default: null },
  task: { type: Object, default: null },
  summary: { type: Object, required: true },
  requests: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  active: { type: Boolean, default: true },
})

const emit = defineEmits(['refresh', 'inspect-request', 'open-tool', 'open-subtask', 'inspect-cycle'])

const { t, te, locale } = useI18n()
const { token } = theme.useToken()
const tr = createInspectorTranslator(t, te, locale)

const timingGroup = ref('cycles')
const timingIncludeChildren = ref(true)
const selectedSpan = ref(null)
const drawerOpen = ref(false)
const chart = ref(null)
const getChart = () => chart.value?.chart || null
const canResize = typeof ResizeObserver !== 'undefined'

const timingColors = {
  task: '#809bb6',
  cycle: '#a0acb5',
  llm: '#647587',
  llm_wait: '#469ab5',
  llm_stream: '#8c80ac',
  llm_first_chunk: '#469ab5',
  llm_after_chunk: '#8c80ac',
  tool: '#6aab9c',
  tool_queue: '#b7ad84',
  assistant: '#469ab5',
  reasoning: '#8c80ac',
  context: '#d1a456',
  child: '#82a6a0',
  error: '#bd8693',
  cycle_prepare: '#8f9ba5',
  cycle_tail: '#bd8693',
  handoff: '#d1a456',
  startup: '#a0acb5',
  parallel: '#a098b4',
  unattributed: '#b2b7bf',
  async_wait: '#71a3a4',
}

const toolBreakdownColors = ['#469ab5', '#6aab9c', '#8c80ac', '#d1a456', '#bd8693', '#647587']

const formatDuration = ms => formatDurationMs(ms)
const formatCount = value => (typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString(locale.value) : '—')
const formatPercent = ratio => (typeof ratio === 'number' && Number.isFinite(ratio)
  ? new Intl.NumberFormat(locale.value, { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(ratio)
  : '—')

const formatClock = value => {
  if (value === null || value === undefined || value === '') return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString(locale.value, { hour12: false })
}

const toolLabel = item => (
  item?.display_name
  || item?.displayName
  || (item?.tool_name && te(`workspace.taskAgentSpace.tool_${item.tool_name}`)
    ? t(`workspace.taskAgentSpace.tool_${item.tool_name}`)
    : item?.tool_name || item?.toolName || tr('tools'))
)

const parseTimestamp = value => {
  if (typeof value === 'number' && Number.isFinite(value)) return value > 1e12 ? value : value * 1000
  if (typeof value !== 'string' || !value.trim()) return null
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : null
}

const entryStart = entry => parseTimestamp(
  entry?.started_at ?? entry?.start_time ?? entry?.created_at ?? entry?.timestamp,
)
const entryDuration = entry => {
  const value = entry?.duration_ms ?? entry?.durationMs ?? entry?.elapsed_ms
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null
}

const isEntryDanger = entry => {
  if (!entry) return false
  if (entry.isFailed || entry.severity === 'danger') return true
  if (['error', 'model_failure', 'context_compaction_failed', 'run_cancelled'].includes(entry.kind)) return true
  if (entry.kind === 'memory_compact_completed' && entry.compaction_failed) return true
  return ['error', 'failed', 'cancelled', 'unknown'].includes(String(entry.status || '').toLowerCase())
}

const entryTimingKind = entry => {
  if (entry?.kind === 'tool') return isEntryDanger(entry) ? 'error' : 'tool'
  if (entry?.kind === 'sub_agent') return 'child'
  if (entry?.kind === 'reasoning') return 'reasoning'
  if (entry?.kind === 'assistant') return 'assistant'
  if (['memory_compact_started', 'memory_compact_completed', 'context_compaction_failed'].includes(entry?.kind)) return 'context'
  if (entry?.kind === 'model_success' || entry?.kind === 'model_failure') return entry.kind === 'model_failure' ? 'error' : 'llm'
  return 'cycle'
}

const entryTimingTitle = entry => {
  const kind = entryTimingKind(entry)
  if (kind === 'tool') return toolLabel(entry)
  if (kind === 'error') return entry?.error_code || tr('failure_count')
  if (kind === 'reasoning') return tr('timing_reasoning')
  if (kind === 'assistant') return tr('timing_assistant')
  if (kind === 'context') return tr('timing_context')
  if (kind === 'child') return tr('timing_child')
  if (kind === 'llm') return entry?.model || tr('timing_llm')
  return entry?.kind || tr('cycle_timing_table')
}

const timingData = computed(() => {
  const raw = props.detail?.timing
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.segments)) return null
  const normalizeSpan = (span, index) => {
    const start = parseTimestamp(span?.start)
    const end = parseTimestamp(span?.end)
    if (start === null || end === null || end < start) return null
    return {
      ...span,
      id: span.id || `timing-span:${index}`,
      start,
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
    start: parseTimestamp(cycle.start),
    end: parseTimestamp(cycle.end),
    id: cycle.id || `timing-cycle:${index}`,
  })).filter(cycle => cycle.start !== null && cycle.end !== null && cycle.end >= cycle.start)
  const requests = Array.isArray(raw.requests) ? raw.requests : []
  const tools = Array.isArray(raw.tools) ? raw.tools : []
  const children = Array.isArray(raw.children) ? raw.children : []
  const origin = parseTimestamp(raw.origin) ?? parseTimestamp(raw.start) ?? segments[0]?.start ?? 0
  const start = parseTimestamp(raw.start) ?? origin
  const end = parseTimestamp(raw.end) ?? Math.max(start, ...segments.map(span => span.end), start)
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

const sourceSpanOf = span => {
  if (!span || !timingData.value) return span
  if (span.sourceSpan) return span.sourceSpan
  const reference = Array.isArray(span.refs) ? span.refs[0] : span.ref
  return reference ? timingData.value.spans.find(item => item.id === reference) || span : span
}

const spanLabel = span => {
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
  return spans
    .filter(span => gapKinds.has(span.kind) && (span.end - span.start) >= 1000 && !seen.has(span.id) && seen.add(span.id))
    .sort((a, b) => (b.end - b.start) - (a.end - a.start))
    .slice(0, 8)
})

const timingMedian = key => {
  const values = (timingData.value?.requests || [])
    .map(item => item[key])
    .filter(value => typeof value === 'number' && Number.isFinite(value))
    .sort((a, b) => a - b)
  if (!values.length) return null
  return (values[Math.floor((values.length - 1) / 2)] + values[Math.floor(values.length / 2)]) / 2
}

const selectedDetails = computed(() => {
  const span = selectedSpan.value
  if (!span) return null
  const source = sourceSpanOf(span)
  if (timingData.value) {
    if (source.request_id) return timingData.value.requests.find(row => row.request_id === source.request_id) || null
    if (source.execution_id) return timingData.value.tools.find(row => row.execution_id === source.execution_id) || null
  }
  if (source.entry) return source.entry
  return null
})

const timingPlot = computed(() => {
  const data = timingData.value
  if (data) {
    const lanes = [tr('timing_main_task')]
    const laneIds = new Map([['main', 0]])
    const lane = (key, label) => {
      if (!laneIds.has(key)) {
        laneIds.set(key, lanes.length)
        lanes.push(label)
      }
      return laneIds.get(key)
    }
    const bars = data.segments.map((span, index) => ({
      ...span,
      id: span.id || `segment:${index}`,
      sourceSpan: sourceSpanOf(span),
      lane: 0,
      title: spanLabel(sourceSpanOf(span)),
    }))
    if (timingGroup.value === 'cycles') {
      for (const cycle of data.cycles) {
        const cycleLane = lane(`cycle:${cycle.cycle_index}`, tr('cycle_number', { cycle: cycle.cycle_index }))
        for (const segment of data.segments) {
          const start = Math.max(cycle.start, segment.start)
          const end = Math.min(cycle.end, segment.end)
          if (end > start) {
            bars.push({
              ...segment,
              id: `${segment.id}:cycle:${cycle.cycle_index}`,
              sourceSpan: sourceSpanOf(segment),
              start,
              end,
              lane: cycleLane,
              title: spanLabel(sourceSpanOf(segment)),
            })
          }
        }
      }
    } else {
      const requestsMap = new Map(data.requests.map(row => [row.request_id, row]))
      const toolsMap = new Map(data.tools.map(row => [row.execution_id, row]))
      for (const span of data.spans) {
        const req = requestsMap.get(span.request_id)
        const tool = toolsMap.get(span.execution_id)
        const key = req ? `request:${req.request_id}` : tool ? `tool:${tool.execution_id}` : `cycle:${span.cycle_index}`
        const label = req
          ? `#${req.seq ?? '—'} · ${req.model || tr('requests')}`
          : tool
            ? `${tr('cycle_number', { cycle: tool.cycle_index })} · ${toolLabel(tool)}`
            : `${tr('cycle_number', { cycle: span.cycle_index })} · ${tr('timing_gaps')}`
        bars.push({ ...span, sourceSpan: sourceSpanOf(span), lane: lane(key, label), title: label })
      }
    }
    if (timingIncludeChildren.value) {
      for (const child of data.children) {
        const childStart = parseTimestamp(child.start ?? child.created_at ?? child.started_at)
        const childEnd = parseTimestamp(child.end ?? child.updated_at ?? child.completed_at)
        if (childStart === null || childEnd === null || childEnd < childStart) continue
        const childLane = lane(`child:${child.id || child.child_session_id}`, child.title || child.agent_name || t('workspace.taskAgentSpace.sub_agent'))
        bars.push({
          id: `child:${child.id || child.child_session_id}`,
          start: childStart,
          end: childEnd,
          lane: childLane,
          kind: 'child',
          title: child.title || child.agent_name || t('workspace.taskAgentSpace.sub_agent'),
          child,
          confirmed: child.confirmed !== false,
        })
      }
    }
    return { origin: data.origin, start: data.start, end: data.end, lanes, bars }
  }

  // Fallback waterfall from real timeline timestamps + inspector requests
  const timeline = props.summary?.timeline || []
  const entries = timeline
    .map((entry, index) => ({ entry, index, start: entryStart(entry), duration: entryDuration(entry) }))
    .filter(item => item.start !== null)
    .sort((a, b) => a.start - b.start || a.index - b.index)

  const taskStart = parseTimestamp(timeline[0]?.created_at) ?? parseTimestamp(props.task?.created_at)
  const activeTaskStart = taskStart ?? entries[0]?.start
  if (activeTaskStart === undefined || activeTaskStart === null || !entries.length) {
    return { origin: 0, start: 0, end: 0, lanes: [], bars: [] }
  }

  const cycleMap = new Map()
  const eventRows = entries.map(item => {
    const end = item.duration === null ? item.start + 1 : item.start + item.duration
    const row = {
      ...item,
      end: Math.max(item.start + 1, end),
      kind: entryTimingKind(item.entry),
      title: entryTimingTitle(item.entry),
      confirmed: item.duration !== null,
    }
    if (Number.isFinite(item.entry?.cycle)) {
      const cycle = Number(item.entry.cycle)
      const current = cycleMap.get(cycle)
      if (!current) cycleMap.set(cycle, { cycle, start: item.start, end: row.end, events: [row] })
      else {
        current.start = Math.min(current.start, item.start)
        current.end = Math.max(current.end, row.end)
        current.events.push(row)
      }
    }
    return row
  })

  const lastRecordedEnd = Math.max(...eventRows.map(row => row.end), activeTaskStart + 1)
  const taskEnd = parseTimestamp(props.task?.updated_at ?? props.task?.complete_time) ?? lastRecordedEnd
  const end = Math.max(activeTaskStart + 1, taskEnd, lastRecordedEnd)
  const lanes = [tr('timing_main_task')]
  const laneIds = new Map([['task', 0]])
  const lane = (id, label) => {
    if (!laneIds.has(id)) {
      laneIds.set(id, lanes.length)
      lanes.push(label)
    }
    return laneIds.get(id)
  }

  const bars = [{
    id: 'task',
    start: activeTaskStart,
    end,
    lane: 0,
    kind: 'task',
    title: tr('timing_main_task'),
    confirmed: Boolean(props.task?.updated_at || props.task?.complete_time),
  }]

  if (timingGroup.value === 'cycles') {
    for (const cycle of [...cycleMap.values()].sort((a, b) => a.cycle - b.cycle)) {
      const cycleLane = lane(`cycle:${cycle.cycle}`, tr('cycle_number', { cycle: cycle.cycle }))
      for (const item of cycle.events) {
        const isModel = item.entry.kind === 'model_success' || item.entry.kind === 'model_failure'
        bars.push({
          ...item,
          id: `${item.entry.id || item.index}:cycle`,
          cycle_index: cycle.cycle,
          request_id: isModel ? (item.entry.call_id || item.entry.operation_id || item.entry.id) : undefined,
          execution_id: item.entry.kind === 'tool' ? (item.entry.tool_call_id || item.entry.id) : undefined,
          lane: cycleLane,
        })
      }
    }
  } else {
    for (const item of eventRows) {
      const entry = item.entry
      const key = `${entry.kind}:${entry.id || item.index}`
      const isModel = entry.kind === 'model_success' || entry.kind === 'model_failure'
      bars.push({
        ...item,
        id: key,
        cycle_index: Number.isFinite(entry.cycle) ? entry.cycle : undefined,
        request_id: isModel ? (entry.call_id || entry.operation_id || entry.id) : undefined,
        execution_id: entry.kind === 'tool' ? (entry.tool_call_id || entry.id) : undefined,
        lane: lane(key, item.title),
      })
    }
  }

  if (timingIncludeChildren.value) {
    for (const child of props.summary?.subtasks || []) {
      const childStart = parseTimestamp(child.created_at)
      if (childStart === null) continue
      const childEnd = parseTimestamp(child.updated_at ?? child.completed_at) ?? (child.isRunning ? Date.now() : childStart + 1)
      if (childEnd < childStart) continue
      const childLane = lane(`child:${child.child_session_id || child.id}`, child.title || t('workspace.taskAgentSpace.sub_agent'))
      bars.push({
        id: `child:${child.child_session_id || child.id}`,
        start: childStart,
        end: Math.max(childStart + 1, childEnd),
        lane: childLane,
        kind: 'child',
        title: child.title || t('workspace.taskAgentSpace.sub_agent'),
        child,
        confirmed: Boolean(child.updated_at || child.completed_at),
      })
    }
  }

  return { origin: activeTaskStart, start: activeTaskStart, end, lanes, bars }
})

const timingOption = computed(() => {
  const plot = timingPlot.value
  if (!plot.bars.length) return {}
  const mutedColor = token.value.colorTextSecondary || '#64748b'
  const lineColor = token.value.colorBorderSecondary || '#e2e8f0'
  const textColor = token.value.colorText || '#0f172a'

  return {
    animation: false,
    grid: { left: 132, right: 24, top: 12, bottom: 66 },
    tooltip: {
      trigger: 'item',
      confine: true,
      backgroundColor: '#1b2028',
      borderColor: 'rgba(255, 255, 255, 0.12)',
      borderWidth: 1,
      textStyle: { color: '#f8fafc', fontSize: 11 },
      formatter: params => {
        const span = plot.bars[params.dataIndex]
        if (!span) return ''
        const status = span.confirmed ? formatDuration(span.end - span.start) : tr('timing_unmeasured')
        return `<strong>${escapeHtml(span.title)}</strong><br>${escapeHtml(formatClock(span.start))} → ${escapeHtml(formatClock(span.end))}<br>${escapeHtml(status)}`
      },
    },
    xAxis: {
      type: 'value',
      min: plot.start - plot.origin,
      max: Math.max(1, plot.end - plot.origin),
      axisLabel: { color: mutedColor, fontSize: 10, formatter: value => formatDuration(value) },
      splitLine: { lineStyle: { color: lineColor, opacity: 0.6 } },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: plot.lanes,
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { width: 120, overflow: 'truncate', color: mutedColor, fontSize: 10 },
    },
    dataZoom: [
      {
        type: 'slider',
        xAxisIndex: 0,
        filterMode: 'weakFilter',
        bottom: 8,
        height: 24,
        showDataShadow: false,
        labelFormatter: value => formatDuration(Math.max(0, value)),
        borderColor: lineColor,
        fillerColor: 'rgba(14, 165, 198, 0.14)',
        textStyle: { color: mutedColor, fontSize: 10 },
      },
      {
        type: 'inside',
        xAxisIndex: 0,
        filterMode: 'weakFilter',
        zoomOnMouseWheel: 'shift',
      },
      {
        type: 'slider',
        yAxisIndex: 0,
        filterMode: 'weakFilter',
        right: 0,
        top: 10,
        bottom: 66,
        width: 9,
        startValue: 0,
        endValue: Math.min(12, Math.max(0, plot.lanes.length - 1)),
        show: plot.lanes.length > 13,
        showDetail: false,
      },
    ],
    series: [{
      type: 'custom',
      encode: { x: [1, 2], y: 0 },
      data: plot.bars.map(span => [span.lane, span.start - plot.origin, span.end - plot.origin]),
      renderItem: (params, api) => {
        const span = plot.bars[params.dataIndex]
        const left = api.coord([api.value(1), api.value(0)])
        const right = api.coord([api.value(2), api.value(0)])
        const height = Math.min(22, api.size([0, 1])[1] * 0.62)
        const shape = graphic.clipRectByRect(
          { x: left[0], y: left[1] - height / 2, width: Math.max(1, right[0] - left[0]), height },
          params.coordSys,
        )
        if (!shape) return null
        return {
          type: 'rect',
          shape,
          style: {
            fill: timingColors[span.kind] || timingColors.cycle,
            opacity: span.confirmed ? 1 : 0.46,
            stroke: span.confirmed ? undefined : mutedColor,
            lineDash: span.confirmed ? undefined : [3, 2],
          },
          emphasis: { style: { stroke: textColor, lineWidth: 1.5 } },
        }
      },
    }],
  }
})

const requestRowsForTable = computed(() => {
  if (timingData.value?.requests?.length) return timingData.value.requests
  return props.requests.filter(req => req.duration_ms != null).map(req => ({
    request_id: requestKeyOf(req),
    seq: req.seq,
    model: req.model,
    cycle_index: req.cycle,
    purpose: req.purpose,
    duration_ms: req.duration_ms,
    first_token_ms: null,
    first_chunk_ms: null,
    first_text_ms: null,
  }))
})

const findToolForSpan = span => {
  const source = sourceSpanOf(span)
  if (!source) return null
  if (source.entry?.kind === 'tool') return source.entry
  return (props.summary?.tools || []).find(tool => (
    (source.execution_id && (tool.execution_id === source.execution_id || tool.tool_call_id === source.execution_id || tool.id === source.execution_id))
    || (source.tool_call_id && tool.tool_call_id === source.tool_call_id)
  )) || selectedDetails.value
}

function selectSpan(span, zoom = false) {
  if (!span) return
  selectedSpan.value = span
  drawerOpen.value = true
  const inst = getChart()
  if (zoom && inst && timingPlot.value.end > timingPlot.value.start) {
    const startValue = Math.max(timingPlot.value.start, span.start - 500) - timingPlot.value.origin
    const endValue = Math.min(timingPlot.value.end, span.end + 500) - timingPlot.value.origin
    inst.dispatchAction?.({ type: 'dataZoom', dataZoomIndex: 0, startValue, endValue })
  }
}

function selectStage(kind) {
  if (!timingData.value) return
  const matched = timingData.value.spans.find(span => span.kind === kind)
    || timingData.value.segments.find(span => span.kind === kind)
  if (matched) selectSpan(matched, true)
}

function onWaterfallClick(event) {
  if (event?.componentType !== 'series') return
  const span = timingPlot.value.bars[event.dataIndex]
  if (span) selectSpan(span, false)
}

function inspectRequestTarget(request) {
  const targetId = request?.request_id || request?.key || request?.id || ''
  const matched = props.requests.find(row => (
    requestKeyOf(row) === targetId
    || row.call_id === targetId
    || (request?.seq != null && row.seq === request.seq)
  ))
  emit('inspect-request', matched ? requestKeyOf(matched) : targetId)
  drawerOpen.value = false
}

function resetZoom() {
  getChart()?.dispatchAction?.({ type: 'dataZoom', dataZoomIndex: 0, start: 0, end: 100 })
}

watch(() => props.task?.tid, () => {
  selectedSpan.value = null
  drawerOpen.value = false
  timingGroup.value = 'cycles'
})

onBeforeUnmount(() => {
  try {
    getChart()?.dispatchAction?.({ type: 'hideTip' })
  } catch {
    // Disposed
  }
})
</script>

<template>
  <section class="timing-analysis" :aria-label="tr('timing')">
    <div class="timing-heading">
      <div>
        <h3>{{ tr('timing_title') }}</h3>
        <p class="timing-description">{{ tr('timing_hint') }}</p>
      </div>
      <IconButton size="small" :loading="loading" :text="tr('refresh')" :aria-label="tr('refresh')" @click="emit('refresh')">
        <template #icon><Refresh :size="15" /></template>
      </IconButton>
    </div>

    <div class="timing-metrics vv-tabular">
      <div>
        <span>{{ tr('duration') }}</span>
        <strong class="vv-mono">{{ formatDuration(timingData ? timingData.task_wall_ms : summary.timing.wallMs) }}</strong>
        <small>{{ tr(timingData ? 'timing_task_wall' : 'wall_clock_detail') }}</small>
      </div>
      <div>
        <span>{{ tr(timingData ? 'timing_llm_work' : 'tool_work') }}</span>
        <strong class="vv-mono">{{ formatDuration(timingData ? timingData.llm_work_ms : summary.timing.toolDurationTotalMs) }}</strong>
        <small>
          {{ tr(
            timingData ? 'timing_cumulative' : 'measured_tools',
            timingData ? {} : { measured: summary.timing.measuredToolCount, total: summary.tools.length },
          ) }}
        </small>
      </div>
      <div>
        <span>{{ tr(timingData ? 'timing_tool_work' : 'requests') }}</span>
        <strong class="vv-mono">{{ formatDuration(timingData ? timingData.tool_work_ms : summary.timing.modelDurationTotalMs) }}</strong>
        <small>{{ tr(timingData ? 'timing_launch_separate' : 'llm_timing_note') }}</small>
      </div>
      <div>
        <span>{{ tr(timingData ? 'timing_ttft_median' : 'cycles') }}</span>
        <strong class="vv-mono">
          {{ timingData
            ? (timingMedian('first_token_ms') == null ? tr('timing_not_captured') : formatDuration(timingMedian('first_token_ms')))
            : formatCount(summary.cycleCount) }}
        </strong>
        <small>
          {{ timingData
            ? tr('timing_ttft_coverage', { count: timingData.ttft_samples || 0, total: timingData.requests.length })
            : tr('cycle_count') }}
        </small>
      </div>
    </div>

    <div v-if="timingData" class="timing-summary-grid">
      <section class="timing-card">
        <div class="section-header">
          <h3 class="inline-title">
            <span>{{ tr('timing_wall_breakdown') }}</span>
            <a-tooltip :title="tr('timing_parallel_help')" :trigger="['hover', 'focus']">
              <span class="info-trigger" tabindex="0" :aria-label="tr('timing_parallel_help')">
                <Info :size="13" />
              </span>
            </a-tooltip>
          </h3>
        </div>
        <p class="timing-description">{{ tr('timing_wall_scope', { duration: formatDuration(timingData.wall_ms) }) }}</p>
        <div class="timing-wall-strip" :aria-label="tr('timing_wall_breakdown')">
          <a-tooltip
            v-for="stage in timingStages"
            :key="stage.kind"
            :title="`${tr(`timing_${stage.kind}`)} · ${formatDuration(stage.value)} · ${timingData.wall_ms > 0 ? formatPercent(stage.value / timingData.wall_ms) : '—'}`"
          >
            <button
              type="button"
              class="stage-segment"
              :style="{ flex: stage.value, background: timingColors[stage.kind] || timingColors.unattributed }"
              :aria-label="`${tr(`timing_${stage.kind}`)} · ${formatDuration(stage.value)}`"
              @click="selectStage(stage.kind)"
            />
          </a-tooltip>
        </div>
        <div class="timing-stage-list">
          <button
            v-for="stage in timingStages"
            :key="stage.kind"
            type="button"
            class="stage-row"
            @click="selectStage(stage.kind)"
          >
            <span class="stage-name">
              <i :style="{ background: timingColors[stage.kind] || timingColors.unattributed }"></i>
              <span>{{ tr(`timing_${stage.kind}`) }}</span>
              <a-tooltip
                v-if="['llm_stream', 'llm_after_chunk'].includes(stage.kind)"
                :title="tr('timing_response_help')"
                :trigger="['hover', 'focus']"
              >
                <span class="info-trigger" tabindex="0" @click.stop>
                  <Info :size="12" />
                </span>
              </a-tooltip>
            </span>
            <b class="vv-mono">{{ formatDuration(stage.value) }}</b>
            <small class="vv-mono">{{ timingData.wall_ms > 0 ? formatPercent(stage.value / timingData.wall_ms) : '—' }}</small>
          </button>
        </div>
      </section>

      <section class="timing-card">
        <div class="section-header">
          <h3 class="inline-title">
            <span>{{ tr('timing_focus') }}</span>
            <a-tooltip :title="tr('timing_gap_help')" :trigger="['hover', 'focus']">
              <span class="info-trigger" tabindex="0" :aria-label="tr('timing_gap_help')">
                <Info :size="13" />
              </span>
            </a-tooltip>
          </h3>
        </div>
        <p class="timing-description">{{ tr('timing_focus_help') }}</p>
        <div v-if="timingGaps.length" class="timing-gap-list">
          <button
            v-for="span in timingGaps"
            :key="span.id"
            type="button"
            class="timing-gap"
            :data-timing-gap="span.kind"
            @click="selectSpan(span, true)"
          >
            <span>
              <strong>{{ span.cycle_index != null ? `${tr('cycle_number', { cycle: span.cycle_index })} · ` : '' }}{{ tr(`timing_${span.kind}`) }}</strong>
              <small class="vv-mono">{{ formatClock(span.start) }} → {{ formatClock(span.end) }}</small>
            </span>
            <b class="vv-mono">{{ formatDuration(span.end - span.start) }}</b>
          </button>
        </div>
        <p v-else class="timing-empty">{{ tr('timing_no_gaps') }}</p>
      </section>
    </div>

    <div v-else class="timing-summary-grid">
      <section class="timing-card">
        <div class="section-header">
          <h3>{{ tr('tool_breakdown') }}</h3>
        </div>
        <template v-if="summary.timing.toolDurationTotalMs !== null && summary.timing.toolBreakdown.length">
          <div class="timing-wall-strip" aria-hidden="true">
            <span
              v-for="(group, idx) in summary.timing.toolBreakdown.filter(item => item.totalMs > 0)"
              :key="group.key"
              class="stage-segment static"
              :style="{ flexGrow: group.totalMs, background: toolBreakdownColors[idx % toolBreakdownColors.length] }"
              :title="`${toolLabel(group)}: ${formatDuration(group.totalMs)}`"
            />
          </div>
          <div class="timing-stage-list">
            <div v-for="(group, idx) in summary.timing.toolBreakdown" :key="group.key" class="stage-row static">
              <span class="stage-name">
                <i :style="{ background: toolBreakdownColors[idx % toolBreakdownColors.length] }"></i>
                <span>{{ toolLabel(group) }}</span>
                <small class="count-tag vv-mono">×{{ group.count }}</small>
              </span>
              <b class="vv-mono">{{ formatDuration(group.totalMs) }}</b>
              <small class="vv-mono">{{ group.totalMs != null ? formatPercent(group.share) : '—' }}</small>
            </div>
          </div>
        </template>
        <p v-else class="timing-empty">{{ tr('no_tool_duration') }}</p>
      </section>

      <section class="timing-card">
        <div class="section-header">
          <h3>{{ tr('slowest_tools') }}</h3>
        </div>
        <div v-if="summary.timing.slowestTools.length" class="timing-gap-list">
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
                <span class="vv-mono">{{ formatClock(tool.created_at) }}</span>
                <template v-if="tool.summary"> · {{ tool.summary }}</template>
              </small>
            </span>
            <b class="vv-mono" :class="{ danger: tool.isFailed }">{{ formatDuration(tool.durationMs) }}</b>
          </button>
        </div>
        <p v-else class="timing-empty">{{ tr('no_tool_duration') }}</p>
      </section>
    </div>

    <div class="timing-chart-heading">
      <div>
        <h3>{{ tr('timing_waterfall') }}</h3>
        <p class="timing-description">{{ tr('timing_waterfall_hint') }}</p>
      </div>
      <div class="timing-chart-controls">
        <a-segmented
          v-model:value="timingGroup"
          size="small"
          :options="[
            { label: tr('timing_group_cycles'), value: 'cycles' },
            { label: tr('timing_group_calls'), value: 'calls' },
          ]"
        />
        <label class="timing-children-toggle">
          <a-switch v-model:checked="timingIncludeChildren" size="small" />
          <span>{{ tr('timing_show_children') }}</span>
        </label>
        <IconButton size="small" :text="tr('timing_full_range')" :aria-label="tr('timing_full_range')" @click="resetZoom">
          <template #icon><Timeline :size="14" /></template>
        </IconButton>
      </div>
    </div>

    <div v-if="active && timingPlot.bars.length" class="timing-waterfall-scroll">
      <VChart
        ref="chart"
        class="timing-waterfall"
        :option="timingOption"
        :autoresize="canResize"
        :style="{ height: `${Math.max(250, Math.min(620, timingPlot.lanes.length * 34 + 100))}px` }"
        :aria-label="tr('timing_waterfall')"
        @click="onWaterfallClick"
      />
    </div>
    <p v-else class="timing-empty">{{ tr('no_data') }}</p>

    <div v-if="selectedSpan" class="timing-selected-bar">
      <strong>{{ spanLabel(sourceSpanOf(selectedSpan)) }}</strong>
      <span class="vv-mono">{{ formatClock(selectedSpan.start) }} → {{ formatClock(selectedSpan.end) }}</span>
      <span class="vv-mono selected-dur">
        {{ selectedSpan.confirmed ? formatDuration(selectedSpan.end - selectedSpan.start) : tr('timing_unmeasured') }}
      </span>
    </div>

    <template v-if="requestRowsForTable.length">
      <div class="section-header ledger-title">
        <h3>{{ tr('timing_request_details') }}</h3>
        <span class="vv-mono">{{ formatCount(requestRowsForTable.length) }}</span>
      </div>
      <div class="timing-table-wrapper">
        <table class="timing-table">
          <thead>
            <tr>
              <th>{{ tr('requests') }}</th>
              <th>{{ tr('timing_total') }}</th>
              <th>
                <a-tooltip :title="tr('timing_ttft_help')" :trigger="['hover', 'focus']">
                  <span class="help-col" tabindex="0">TTFT <Info :size="12" /></span>
                </a-tooltip>
              </th>
              <th>
                <a-tooltip :title="tr('timing_ttfc_help')" :trigger="['hover', 'focus']">
                  <span class="help-col" tabindex="0">TTFC <Info :size="12" /></span>
                </a-tooltip>
              </th>
              <th>{{ tr('timing_first_text') }}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="req in requestRowsForTable" :key="req.request_id">
              <td>
                <strong>#{{ req.seq ?? '—' }} · {{ req.model || '—' }}</strong>
                <small>
                  {{ req.cycle_index != null ? tr('cycle_number', { cycle: req.cycle_index }) : '—' }}
                  · {{ req.purpose ? tr(`purpose_${req.purpose}`) : (req.operation || '—') }}
                </small>
              </td>
              <td class="vv-mono">{{ formatDuration(req.duration_ms) }}</td>
              <td class="vv-mono">{{ formatDuration(req.first_token_ms) }}</td>
              <td class="vv-mono">{{ formatDuration(req.first_chunk_ms) }}</td>
              <td class="vv-mono">{{ formatDuration(req.first_text_ms) }}</td>
              <td>
                <button type="button" class="link-btn" @click="inspectRequestTarget(req)">
                  {{ tr('inspect_request') }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <div class="section-header ledger-title">
      <h3>{{ tr('cycle_timing_table') }}</h3>
      <span class="vv-mono">{{ formatCount(summary.cycleRows.length) }}</span>
    </div>
    <div v-if="summary.cycleRows.length" class="timing-table-wrapper">
      <table class="timing-table">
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
              <button type="button" class="link-btn" @click="emit('inspect-cycle', row.cycle)">
                {{ tr('cycle_number', { cycle: row.cycle }) }}
              </button>
            </td>
            <td class="vv-mono">{{ formatClock(row.startedAt) }}</td>
            <td class="vv-mono">{{ formatDuration(row.spanMs) }}</td>
            <td class="vv-mono">{{ row.toolCount }}</td>
            <td class="vv-mono">{{ formatDuration(row.toolDurationMs) }}</td>
            <td class="vv-mono" :class="{ danger: row.errorCount > 0 }">{{ row.errorCount }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="timing-empty">{{ tr('no_data') }}</p>

    <a-drawer
      v-model:open="drawerOpen"
      :title="selectedSpan ? spanLabel(sourceSpanOf(selectedSpan)) : tr('timing_waterfall')"
      :width="440"
      @close="drawerOpen = false"
    >
      <template v-if="selectedSpan">
        <dl class="timing-detail-facts">
          <div>
            <dt>{{ tr('timing_start') }}</dt>
            <dd class="vv-mono">{{ formatClock(selectedSpan.start) }}</dd>
          </div>
          <div>
            <dt>{{ tr('timing_end') }}</dt>
            <dd class="vv-mono">{{ selectedSpan.confirmed === false ? tr('timing_unclosed') : formatClock(selectedSpan.end) }}</dd>
          </div>
          <div>
            <dt class="inline-dt">
              <span>{{ tr('timing_total') }}</span>
              <a-tooltip
                v-if="['cycle_tail', 'handoff', 'unattributed', 'cycle_prepare'].includes(selectedSpan.kind)"
                :title="tr('timing_gap_help')"
                :trigger="['hover', 'focus']"
              >
                <span class="info-trigger" tabindex="0"><Info :size="12" /></span>
              </a-tooltip>
            </dt>
            <dd class="vv-mono">{{ selectedSpan.confirmed === false ? tr('timing_unmeasured') : formatDuration(selectedSpan.end - selectedSpan.start) }}</dd>
          </div>
          <div v-if="selectedSpan.cycle_index != null">
            <dt>{{ tr('cycle') }}</dt>
            <dd class="vv-mono">{{ selectedSpan.cycle_index }}</dd>
          </div>
          <div v-if="selectedDetails?.model || selectedDetails?.tool_name">
            <dt>{{ selectedDetails.model ? tr('requests') : tr('tool') }}</dt>
            <dd>{{ selectedDetails.model || toolLabel(selectedDetails) }}</dd>
          </div>
          <div v-if="selectedDetails?.status">
            <dt>{{ tr('status') }}</dt>
            <dd>{{ selectedDetails.status }}</dd>
          </div>
          <div v-if="selectedDetails?.first_token_ms != null">
            <dt class="inline-dt">
              <span>TTFT</span>
              <a-tooltip :title="tr('timing_ttft_help')" :trigger="['hover', 'focus']">
                <span class="info-trigger" tabindex="0"><Info :size="12" /></span>
              </a-tooltip>
            </dt>
            <dd class="vv-mono">{{ formatDuration(selectedDetails.first_token_ms) }}</dd>
          </div>
          <div v-if="selectedDetails?.first_chunk_ms != null">
            <dt class="inline-dt">
              <span>TTFC</span>
              <a-tooltip :title="tr('timing_ttfc_help')" :trigger="['hover', 'focus']">
                <span class="info-trigger" tabindex="0"><Info :size="12" /></span>
              </a-tooltip>
            </dt>
            <dd class="vv-mono">{{ formatDuration(selectedDetails.first_chunk_ms) }}</dd>
          </div>
          <div v-if="selectedDetails?.first_text_ms != null">
            <dt>{{ tr('timing_first_text') }}</dt>
            <dd class="vv-mono">{{ formatDuration(selectedDetails.first_text_ms) }}</dd>
          </div>
          <div v-if="selectedDetails?.queue_ms != null">
            <dt>{{ tr('timing_queue_ms') }}</dt>
            <dd class="vv-mono">{{ formatDuration(selectedDetails.queue_ms) }}</dd>
          </div>
          <div v-if="selectedDetails?.async_wait_ms != null">
            <dt>{{ tr('timing_async_wait') }}</dt>
            <dd class="vv-mono">{{ formatDuration(selectedDetails.async_wait_ms) }}</dd>
          </div>
        </dl>

        <div class="timing-detail-actions">
          <a-button
            v-if="sourceSpanOf(selectedSpan)?.request_id"
            type="primary"
            size="small"
            @click="inspectRequestTarget(selectedDetails || sourceSpanOf(selectedSpan))"
          >
            {{ tr('inspect_request') }}
          </a-button>
          <a-button
            v-if="findToolForSpan(selectedSpan)"
            type="primary"
            size="small"
            @click="emit('open-tool', findToolForSpan(selectedSpan)); drawerOpen = false"
          >
            {{ tr('open_source_tool') }}
          </a-button>
          <a-button
            v-if="selectedSpan.child"
            type="primary"
            size="small"
            @click="emit('open-subtask', selectedSpan.child); drawerOpen = false"
          >
            {{ tr('open_subtask') }}
          </a-button>
        </div>
      </template>
    </a-drawer>
  </section>
</template>

<style scoped>
.timing-analysis {
  min-width: 0;
}

.timing-heading,
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.timing-heading h3,
.section-header h3,
.timing-chart-heading h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--vv-text);
}

.inline-title,
.inline-dt,
.help-col {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.help-col {
  cursor: help;
}

.info-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--vv-text-tertiary);
  cursor: help;
  transition: color 140ms var(--ease-out);
}

.info-trigger:hover,
.info-trigger:focus-visible {
  color: var(--vv-accent);
}

.timing-description {
  margin: 5px 0 14px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  line-height: 1.65;
}

.timing-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}

.timing-metrics > div {
  min-width: 0;
  padding: 13px 15px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
}

.timing-metrics span,
.timing-metrics small {
  display: block;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.timing-metrics strong {
  display: block;
  margin: 6px 0;
  font-size: 21px;
  font-weight: 600;
  line-height: 1.25;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.timing-summary-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 18px;
  margin-bottom: 22px;
}

.timing-card {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.timing-wall-strip {
  display: flex;
  height: 16px;
  gap: 2px;
  margin: 12px 0 14px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--vv-bg-subtle);
}

.stage-segment {
  min-width: 3px;
  height: 100%;
  padding: 0;
  border: 0;
  cursor: pointer;
  transition: opacity 120ms var(--ease-out);
}

.stage-segment:hover {
  opacity: 0.82;
}

.stage-segment.static {
  cursor: default;
}

.timing-stage-list {
  display: flex;
  flex-direction: column;
}

.stage-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 6px;
  border: 0;
  border-bottom: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text);
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.stage-row:hover:not(.static) {
  background: var(--vv-bg-hover);
}

.stage-row.static {
  cursor: default;
}

.stage-name {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: 1;
  min-width: 0;
}

.stage-name i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.stage-row b {
  font-weight: 500;
  white-space: nowrap;
}

.stage-row > small {
  width: 46px;
  text-align: right;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.count-tag {
  color: var(--vv-text-tertiary);
  font-size: 10px;
}

.timing-gap-list {
  display: flex;
  flex-direction: column;
}

.timing-gap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  padding: 10px 6px;
  border: 0;
  border-bottom: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.timing-gap:hover {
  background: var(--vv-bg-hover);
  color: var(--vv-accent-strong);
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
  margin-top: 3px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.timing-gap b {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.timing-chart-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin: 20px 0 10px;
}

.timing-chart-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.timing-children-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--vv-text-secondary);
  font-size: 11px;
  white-space: nowrap;
}

.timing-waterfall-scroll {
  overflow: auto;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.timing-waterfall {
  width: 100%;
  min-width: 520px;
}

.timing-selected-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 10px 0 18px;
  padding: 9px 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 11px;
}

.timing-selected-bar strong {
  color: var(--vv-text);
  font-weight: 600;
}

.selected-dur {
  margin-left: auto;
  color: var(--vv-text);
  font-weight: 600;
}

.ledger-title {
  margin: 24px 0 10px;
}

.section-header > span {
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.timing-table-wrapper {
  overflow-x: auto;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
}

.timing-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.timing-table th,
.timing-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--vv-border-subtle);
  text-align: left;
  vertical-align: top;
  white-space: nowrap;
}

.timing-table tr:last-child td {
  border-bottom: 0;
}

.timing-table th {
  color: var(--vv-text-tertiary);
  font-size: 11px;
  font-weight: 500;
  background: var(--vv-bg-subtle);
}

.timing-table td strong {
  display: block;
  font-weight: 500;
}

.timing-table td small {
  display: block;
  margin-top: 2px;
  color: var(--vv-text-tertiary);
  font-size: 10px;
}

.link-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--vv-accent-strong);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
}

.link-btn:hover {
  text-decoration: underline;
}

.danger {
  color: var(--vv-danger) !important;
}

.timing-empty {
  padding: 18px 0;
  margin: 0;
  color: var(--vv-text-tertiary);
  font-size: 12px;
  text-align: center;
}

.timing-detail-facts {
  margin: 0;
}

.timing-detail-facts > div {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr);
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--vv-border-subtle);
  font-size: 12px;
}

.timing-detail-facts dt {
  color: var(--vv-text-tertiary);
}

.timing-detail-facts dd {
  margin: 0;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.timing-detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 20px;
}

@container task-inspector (max-width: 820px) {
  .timing-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .timing-summary-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
