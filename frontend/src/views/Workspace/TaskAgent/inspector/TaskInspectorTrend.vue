<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { theme } from 'ant-design-vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { BarChart, LineChart, ScatterChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { Aiming, Info } from '@/icons'
import { INSPECTOR_CONTEXT_COLORS } from '@/utils/taskAgentTimeline'
import {
  CONTEXT_CATEGORIES,
  CONTEXT_COLORS,
  DELTA_COLORS,
  chartRangeIndices,
  compactionMarkers,
  createInspectorTranslator,
  formatCompactTokens,
  formatDurationMs,
  locateChartRequest,
  requestKeyOf,
} from './overview.js'
import { contextTooltip, deltaTooltip, escapeHtml, viewportTooltipPosition } from './chartTooltip.js'
import './chartTooltip.css'

use([
  CanvasRenderer,
  BarChart,
  LineChart,
  ScatterChart,
  DataZoomComponent,
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
])

const props = defineProps({
  requests: { type: Array, default: () => [] },
  cycleRows: { type: Array, default: () => [] },
  selectedKey: { type: String, default: '' },
  mode: { type: String, default: 'total' },
  range: { type: Object, default: null },
  thresholds: { type: Array, default: () => [] },
  compactionComparisons: { type: Array, default: () => [] },
  showThreshold: { type: Boolean, default: true },
  showMarkers: { type: Boolean, default: true },
  active: { type: Boolean, default: true },
  totalReportedCalls: { type: Number, default: null },
})

const emit = defineEmits([
  'select-request',
  'select-cycle',
  'update:mode',
  'update:range',
  'inspect-compaction',
])

const { t, te, locale } = useI18n()
const { token } = theme.useToken()
const tr = createInspectorTranslator(t, te, locale)

const chart = ref(null)
const getChart = () => chart.value?.chart || null
const cycleMetricMode = ref('activity')
const canResize = typeof ResizeObserver !== 'undefined'

const hasRequests = computed(() => props.requests.length > 0)
const hasCycles = computed(() => props.cycleRows.length > 0)
const hasCycleDuration = computed(() => props.cycleRows.some(row => row.toolDurationMs !== null))

const effectiveMode = computed(() => {
  if (!hasRequests.value) return 'activity'
  if (props.mode === 'activity' && !hasCycles.value) return 'total'
  return ['total', 'delta', 'activity'].includes(props.mode) ? props.mode : 'total'
})

const modeOptions = computed(() => {
  const options = [
    { label: tr('trend_total'), value: 'total' },
    { label: tr('trend_delta'), value: 'delta' },
  ]
  if (hasCycles.value) {
    options.push({ label: tr('trend_activity'), value: 'activity' })
  }
  return options
})

const stamp = value => {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString(locale.value, { hour12: false })
}

const indices = computed(() => chartRangeIndices(props.requests, props.range))
const visibleRequests = computed(() => props.requests.slice(indices.value[0], indices.value[1] + 1))

const selectedOutside = computed(() => (
  Boolean(props.selectedKey)
  && props.requests.some(row => requestKeyOf(row) === props.selectedKey)
  && !visibleRequests.value.some(row => requestKeyOf(row) === props.selectedKey)
))

const hasAnyReportedInput = computed(() => props.requests.some(row => row.inputTokens !== null))
const hasMissingReportedInput = computed(() => props.requests.some(row => row.inputTokens === null))

const categories = computed(() => {
  const hasUnclassified = props.requests.some(row => (row.distribution?.parts?.unclassified || 0) > 0)
  return hasUnclassified ? [...CONTEXT_CATEGORIES, 'unclassified'] : CONTEXT_CATEGORIES
})

const activeThresholds = computed(() => (props.showThreshold ? props.thresholds : []))

const allMarkers = computed(() => (
  props.showMarkers ? compactionMarkers(props.compactionComparisons, props.requests) : []
))

const visibleMarkers = computed(() => {
  if (!props.showMarkers || !visibleRequests.value.length) return []
  const visibleKeys = new Set(visibleRequests.value.map(row => requestKeyOf(row)))
  return allMarkers.value.filter(marker => visibleKeys.has(marker.requestKey))
})

const requestOption = computed(() => {
  const rows = props.requests
  if (!rows.length) return {}
  const isDelta = effectiveMode.value === 'delta'
  const [start, end] = indices.value
  const mutedColor = token.value.colorTextSecondary || '#64748b'
  const lineColor = token.value.colorBorderSecondary || '#e2e8f0'
  const accentColor = token.value.colorPrimary || '#0ea5c6'
  const bgContainer = token.value.colorBgContainer || '#ffffff'

  const series = isDelta
    ? [{
        id: 'input-delta',
        name: tr('change_from_previous'),
        type: 'bar',
        barMaxWidth: 30,
        data: rows.map(row => ({
          value: row.delta,
          itemStyle: {
            color: row.delta !== null && row.delta < 0 ? DELTA_COLORS.reduction : DELTA_COLORS.growth,
            opacity: requestKeyOf(row) === props.selectedKey ? 1 : 0.76,
            borderRadius: row.delta !== null && row.delta < 0 ? [0, 0, 3, 3] : [3, 3, 0, 0],
          },
        })),
      }]
    : categories.value.map(category => ({
        id: `context-${category}`,
        name: tr(`category_${category}`),
        category,
        type: 'bar',
        stack: 'context',
        barMaxWidth: 30,
        itemStyle: { color: CONTEXT_COLORS[category] },
        data: rows.map(row => {
          const isSelected = requestKeyOf(row) === props.selectedKey
          if (hasAnyReportedInput.value && row.inputTokens === null) {
            return { value: null }
          }
          const partVal = row.distribution?.parts?.[category] || 0
          return {
            value: row.distribution?.total > 0 ? partVal : null,
            itemStyle: { opacity: isSelected ? 1 : (hasAnyReportedInput.value ? 0.78 : 0.65) },
          }
        }),
      }))

  // Mark requests without reported provider input_tokens with emptyDiamond
  series.push({
    id: 'unreported-input',
    name: tr('input_usage_missing'),
    type: 'scatter',
    z: 5,
    symbol: 'emptyDiamond',
    symbolSize: 8,
    symbolOffset: [0, -6],
    itemStyle: { color: mutedColor, borderWidth: 1.5 },
    data: rows.map(row => ({
      value: [requestKeyOf(row), row.inputTokens === null ? 0 : null],
    })),
  })

  const selectedIndex = rows.findIndex(row => requestKeyOf(row) === props.selectedKey)
  const markLineData = []
  if (selectedIndex >= 0) {
    markLineData.push({
      xAxis: selectedIndex,
      lineStyle: { color: accentColor, type: 'solid', width: 1.5 },
      label: {
        formatter: `#${rows[selectedIndex].seq}`,
        color: accentColor,
        position: 'end',
        fontSize: 10,
        fontWeight: 600,
      },
    })
  }
  for (const marker of allMarkers.value) {
    markLineData.push({
      xAxis: marker.index,
      compactionId: marker.id,
      lineStyle: { color: CONTEXT_COLORS.summary, type: 'dashed', width: 1.2 },
      label: {
        formatter: tr('compaction'),
        color: CONTEXT_COLORS.summary,
        position: 'insideEndBottom',
        fontSize: 10,
      },
    })
  }
  if (!isDelta) {
    for (const line of activeThresholds.value) {
      markLineData.push({
        yAxis: line.value,
        lineStyle: { color: line.color || CONTEXT_COLORS.summary, type: line.type || 'dashed', width: 1.1 },
        label: {
          formatter: tr(line.key, { tokens: formatCompactTokens(line.value) }),
          position: 'insideEndTop',
          color: line.color || CONTEXT_COLORS.summary,
          fontSize: 10,
        },
      })
    }
  }
  if (markLineData.length && series[0]) {
    series[0].markLine = { z: 2, symbol: 'none', data: markLineData }
  }

  const ceiling = !isDelta && activeThresholds.value.length
    ? Math.max(...activeThresholds.value.map(item => item.value))
    : 0

  return {
    animation: false,
    textStyle: { fontFamily: 'inherit' },
    grid: { left: 52, right: 18, top: 36, bottom: 96 },
    tooltip: {
      trigger: 'item',
      appendTo: 'body',
      backgroundColor: '#1b2028',
      borderColor: 'rgba(255, 255, 255, 0.12)',
      borderWidth: 1,
      padding: [10, 12],
      extraCssText: 'box-shadow: 0 12px 32px rgba(0,0,0,0.42); border-radius: 8px;',
      position: (point, _params, _dom, _rect, size) => viewportTooltipPosition(getChart()?.getDom?.(), point, size),
      formatter: params => {
        if (params.componentType !== 'series') return ''
        const row = rows[params.dataIndex]
        if (!row) return ''
        if (isDelta) return deltaTooltip(row, tr, locale.value)
        const hoveredCategory = categories.value.find(cat => params.seriesId === `context-${cat}`) || null
        return contextTooltip(row, hoveredCategory, tr, locale.value)
      },
    },
    xAxis: {
      type: 'category',
      data: rows.map(row => requestKeyOf(row)),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: lineColor } },
      axisLabel: {
        color: mutedColor,
        fontSize: 10,
        hideOverlap: true,
        formatter: key => {
          const found = rows.find(row => requestKeyOf(row) === key)
          return found ? `#${found.seq}` : ''
        },
      },
    },
    yAxis: [
      {
        type: 'value',
        ...(!isDelta && ceiling ? { max: val => Math.round(Math.max(val.max, ceiling) * 1.1) } : {}),
        name: 'Tokens',
        nameTextStyle: { color: mutedColor, fontSize: 10, align: 'right' },
        axisLabel: {
          color: mutedColor,
          fontSize: 10,
          formatter: value => formatCompactTokens(Math.round(value)),
        },
        splitLine: { lineStyle: { color: lineColor, type: 'dashed', opacity: 0.65 } },
      },
      { type: 'value', show: false },
    ],
    dataZoom: [
      {
        type: 'inside',
        xAxisIndex: 0,
        filterMode: 'none',
        startValue: start,
        endValue: end,
        minValueSpan: Math.min(2, Math.max(0, rows.length - 1)),
        zoomOnMouseWheel: 'shift',
        moveOnMouseMove: true,
      },
      {
        type: 'slider',
        xAxisIndex: 0,
        filterMode: 'none',
        startValue: start,
        endValue: end,
        minValueSpan: Math.min(2, Math.max(0, rows.length - 1)),
        bottom: 18,
        height: 28,
        brushSelect: false,
        throttle: 80,
        borderColor: lineColor,
        fillerColor: 'rgba(14, 165, 198, 0.14)',
        handleStyle: { color: bgContainer, borderColor: accentColor },
        moveHandleSize: 0,
        selectedDataBackground: {
          lineStyle: { color: accentColor },
          areaStyle: { color: accentColor, opacity: 0.18 },
        },
        labelFormatter: index => stamp(rows[Math.round(index)]?.started_at),
        textStyle: { color: mutedColor, fontSize: 10 },
      },
    ],
    series: [
      {
        id: 'navigator',
        name: 'navigator',
        type: 'line',
        yAxisIndex: 1,
        silent: true,
        showSymbol: false,
        lineStyle: { opacity: 0 },
        tooltip: { show: false },
        data: rows.map(row => row.estimatedTokens ?? row.inputTokens ?? 0),
      },
      ...series,
    ],
  }
})

const cycleOption = computed(() => {
  const rows = props.cycleRows
  if (!rows.length) return {}
  const mutedColor = token.value.colorTextSecondary || '#64748b'
  const lineColor = token.value.colorBorderSecondary || '#e2e8f0'
  const accentColor = token.value.colorPrimary || '#0ea5c6'
  const isDuration = cycleMetricMode.value === 'duration' && hasCycleDuration.value
  const selectedIndex = rows.findIndex(row => row.id === props.selectedKey)

  const series = isDuration
    ? [{
        id: 'cycle-duration',
        name: tr('series_tool_duration'),
        type: 'bar',
        barMaxWidth: 30,
        data: rows.map(row => ({
          value: row.toolDurationMs ?? 0,
          itemStyle: {
            color: row.errorCount > 0 ? INSPECTOR_CONTEXT_COLORS.toolError : CONTEXT_COLORS.tools,
            opacity: row.id === props.selectedKey ? 1 : 0.76,
            borderRadius: [3, 3, 0, 0],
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
          data: rows.map(row => ({
            value: row.toolSuccessCount + row.toolRunningCount,
            itemStyle: { opacity: row.id === props.selectedKey ? 1 : 0.76 },
          })),
        },
        {
          id: 'cycle-error',
          name: tr('series_tool_error'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.toolError },
          data: rows.map(row => ({
            value: row.errorCount,
            itemStyle: { opacity: row.id === props.selectedKey ? 1 : 0.84 },
          })),
        },
        {
          id: 'cycle-sub-agent',
          name: tr('series_sub_agent'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.subAgent },
          data: rows.map(row => ({
            value: row.subAgentCount,
            itemStyle: { opacity: row.id === props.selectedKey ? 1 : 0.76 },
          })),
        },
        {
          id: 'cycle-compaction',
          name: tr('series_compaction'),
          type: 'bar',
          stack: 'cycle',
          barMaxWidth: 30,
          itemStyle: { color: INSPECTOR_CONTEXT_COLORS.compaction },
          data: rows.map(row => ({
            value: row.compactionCount,
            itemStyle: { opacity: row.id === props.selectedKey ? 1 : 0.76 },
          })),
        },
      ]

  if (selectedIndex >= 0 && series[0]) {
    series[0].markLine = {
      z: 2,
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
    grid: { left: 46, right: 16, top: 28, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      appendTo: 'body',
      backgroundColor: '#1b2028',
      borderColor: 'rgba(255, 255, 255, 0.12)',
      borderWidth: 1,
      textStyle: { color: '#f8fafc', fontSize: 11 },
      formatter: params => {
        const idx = params?.[0]?.dataIndex
        const row = rows[idx]
        if (!row) return ''
        return `<div class="inspector-chart-tooltip"><strong>${escapeHtml(tr('cycle_number', { cycle: row.cycle }))} · ${escapeHtml(stamp(row.startedAt))}</strong>`
          + `<div class="tooltip-total"><span>${escapeHtml(tr('tool_count'))}</span><b>${row.toolCount} (${escapeHtml(tr('series_tool_ok'))} ${row.toolSuccessCount})</b></div>`
          + (row.errorCount ? `<div class="tooltip-total"><span>${escapeHtml(tr('series_tool_error'))}</span><b>${row.errorCount}</b></div>` : '')
          + (row.subAgentCount ? `<div class="tooltip-total"><span>${escapeHtml(tr('series_sub_agent'))}</span><b>${row.subAgentCount}</b></div>` : '')
          + (row.compactionCount ? `<div class="tooltip-total"><span>${escapeHtml(tr('series_compaction'))}</span><b>${row.compactionCount}</b></div>` : '')
          + (row.toolDurationMs != null ? `<div class="tooltip-total"><span>${escapeHtml(tr('series_tool_duration'))}</span><b>${escapeHtml(formatDurationMs(row.toolDurationMs))}</b></div>` : '')
          + '</div>'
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
      splitLine: { lineStyle: { color: lineColor, type: 'dashed', opacity: 0.6 } },
      axisLabel: {
        color: mutedColor,
        fontSize: 10,
        formatter: value => (isDuration ? formatDurationMs(value) : String(value)),
      },
    },
    series,
  }
})

const chartOption = computed(() => (
  effectiveMode.value === 'activity' ? cycleOption.value : requestOption.value
))

function changeRange(start, end) {
  const last = props.requests.length - 1
  if (last < 0) return
  const first = Math.max(0, Math.min(last, Math.round(start)))
  const final = Math.max(first, Math.min(last, Math.round(end)))
  emit('update:range', first === 0 && final === last
    ? null
    : { start: requestKeyOf(props.requests[first]), end: requestKeyOf(props.requests[final]) })
}

function onZoom(event) {
  if (effectiveMode.value === 'activity' || !props.requests.length) return
  const zoom = event?.batch?.[0] || event
  if (!zoom) return
  const last = props.requests.length - 1
  const nextStart = zoom.startValue ?? ((zoom.start ?? 0) / 100) * last
  const nextEnd = zoom.endValue ?? ((zoom.end ?? 100) / 100) * last
  changeRange(nextStart, nextEnd)
}

function onChartClick(event) {
  getChart()?.dispatchAction?.({ type: 'hideTip' })
  if (effectiveMode.value === 'activity') {
    if (event?.componentType === 'series' && props.cycleRows[event.dataIndex]) {
      emit('select-cycle', props.cycleRows[event.dataIndex].id)
    }
    return
  }
  if (event?.componentType === 'markLine' && event?.data?.compactionId) {
    const found = allMarkers.value.find(item => item.id === event.data.compactionId)
    if (found) emit('inspect-compaction', found.comparison)
    return
  }
  if (event?.componentType === 'series' && props.requests[event.dataIndex]) {
    emit('select-request', requestKeyOf(props.requests[event.dataIndex]))
  }
}

function locateSelected() {
  if (!props.selectedKey || !props.requests.length) return
  emit('update:range', locateChartRequest(props.requests, props.range, props.selectedKey))
}

watch(() => props.selectedKey, () => {
  getChart()?.dispatchAction?.({ type: 'hideTip' })
  if (effectiveMode.value !== 'activity' && selectedOutside.value) {
    locateSelected()
  }
})

watch(
  [
    () => props.requests,
    () => props.cycleRows,
    effectiveMode,
    cycleMetricMode,
    () => props.thresholds,
    () => props.showThreshold,
    () => props.showMarkers,
    () => props.compactionComparisons,
    () => props.selectedKey,
    locale,
    token,
  ],
  () => {
    if (!props.active || !getChart()) return
    chart.value?.setOption?.(chartOption.value, { replaceMerge: ['series'] })
  },
  { flush: 'post' },
)

watch(indices, ([start, end]) => {
  const inst = getChart()
  if (effectiveMode.value === 'activity' || !inst?.getOption) return
  const current = inst.getOption()?.dataZoom?.[1] || inst.getOption()?.dataZoom?.[0]
  if (current && (current.startValue !== start || current.endValue !== end)) {
    inst.dispatchAction?.({ type: 'dataZoom', startValue: start, endValue: end })
  }
}, { flush: 'post' })

onBeforeUnmount(() => {
  try {
    getChart()?.dispatchAction?.({ type: 'hideTip' })
  } catch {
    // Chart instance already disposed
  }
})
</script>

<template>
  <div class="inspector-trend">
    <div class="trend-heading">
      <div class="trend-title-group">
        <h3>{{ effectiveMode === 'activity' ? tr('cycle_trend_title') : tr('request_trend') }}</h3>
        <p>{{ effectiveMode === 'activity' ? tr('cycle_trend_hint') : tr('request_trend_hint') }}</p>
      </div>
      <div class="trend-controls">
        <a-segmented
          v-if="hasRequests"
          :value="effectiveMode"
          size="small"
          :options="modeOptions"
          @update:value="emit('update:mode', $event)"
        />
        <a-segmented
          v-else-if="hasCycles && hasCycleDuration"
          v-model:value="cycleMetricMode"
          size="small"
          :options="[
            { label: tr('cycle_mode_activity'), value: 'activity' },
            { label: tr('cycle_mode_duration'), value: 'duration' },
          ]"
        />
      </div>
    </div>

    <template v-if="effectiveMode !== 'activity' && hasRequests">
      <VChart
        v-if="active"
        ref="chart"
        class="inspector-chart"
        :option="chartOption"
        manual-update
        :autoresize="canResize"
        :aria-label="tr('request_trend')"
        @click="onChartClick"
        @datazoom="onZoom"
      />

      <div class="chart-window-toolbar">
        <div class="chart-window-caption vv-tabular">
          <b class="vv-mono">#{{ visibleRequests[0]?.seq ?? '—' }}–#{{ visibleRequests.at(-1)?.seq ?? '—' }}</b>
          <span class="vv-mono">{{ stamp(visibleRequests[0]?.started_at) }}–{{ stamp(visibleRequests.at(-1)?.started_at) }}</span>
          <span>{{ tr('loaded_requests', { loaded: visibleRequests.length }) }}</span>
          <button
            v-if="selectedKey && requests.length > 1"
            type="button"
            class="window-locate-btn"
            :class="{ highlighted: selectedOutside }"
            data-test="locate-selection"
            @click="locateSelected"
          >
            <Aiming :size="13" />
            <span>{{ tr('locate_selected') }}</span>
          </button>
        </div>
        <div class="chart-window-shortcuts">
          <a-button size="small" data-test="chart-all" @click="changeRange(0, requests.length - 1)">
            {{ tr('all_loaded') }}
          </a-button>
          <a-button
            v-if="requests.length > 8"
            size="small"
            data-test="chart-recent"
            @click="changeRange(Math.max(0, requests.length - 8), requests.length - 1)"
          >
            {{ tr('recent_requests', { count: 8 }) }}
          </a-button>
        </div>
      </div>
      <p class="window-help">{{ tr('window_help') }}</p>

      <div v-if="hasMissingReportedInput" class="inspector-measurements">
        <span class="diamond-glyph" aria-hidden="true">◇</span>
        <span>{{ hasAnyReportedInput ? tr('input_usage_missing') : tr('estimated_only_note') }}</span>
      </div>

      <div class="inspector-legend">
        <template v-if="effectiveMode === 'total'">
          <span v-for="category in categories" :key="category">
            <i :style="{ background: CONTEXT_COLORS[category] }"></i>
            {{ tr(`category_${category}`) }}
          </span>
        </template>
        <template v-else>
          <span><i :style="{ background: DELTA_COLORS.growth }"></i>+</span>
          <span><i :style="{ background: DELTA_COLORS.reduction }"></i>−</span>
          <span>{{ tr('delta_description') }}</span>
        </template>
      </div>

      <div v-if="visibleMarkers.length" class="chart-compactions">
        <button
          v-for="marker in visibleMarkers"
          :key="marker.id"
          type="button"
          class="compaction-marker vv-pressable"
          @click="emit('inspect-compaction', marker.comparison)"
        >
          <span class="compaction-dot" aria-hidden="true"></span>
          <span>{{ tr('compaction') }}</span>
          <b v-if="marker.requestSeq != null" class="vv-mono">#{{ marker.requestSeq }}</b>
          <small v-if="marker.comparison.savedTokens != null && marker.comparison.savedTokens > 0" class="vv-mono">
            −{{ formatCompactTokens(marker.comparison.savedTokens) }}
          </small>
        </button>
      </div>
    </template>

    <template v-else-if="hasCycles">
      <VChart
        v-if="active"
        ref="chart"
        class="inspector-chart cycle-chart"
        :option="chartOption"
        manual-update
        :autoresize="canResize"
        :aria-label="tr('cycle_trend_title')"
        @click="onChartClick"
      />
      <div v-if="cycleMetricMode === 'activity'" class="inspector-legend">
        <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.toolSuccess }"></i>{{ tr('series_tool_ok') }}</span>
        <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.toolError }"></i>{{ tr('series_tool_error') }}</span>
        <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.subAgent }"></i>{{ tr('series_sub_agent') }}</span>
        <span><i :style="{ background: INSPECTOR_CONTEXT_COLORS.compaction }"></i>{{ tr('series_compaction') }}</span>
      </div>
      <div v-if="!hasRequests" class="inspector-notice">
        <Info :size="15" />
        <span>{{ tr('per_request_unavailable', { calls: totalReportedCalls ?? 0 }) }}</span>
      </div>
    </template>

    <div v-else class="inspector-notice">
      <Info :size="15" />
      <span>{{ tr('per_request_unavailable_no_calls') }}</span>
    </div>
  </div>
</template>

<style scoped>
.inspector-trend {
  min-width: 0;
}

.trend-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.trend-title-group {
  min-width: 0;
}

.trend-heading h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--vv-text);
}

.trend-heading p,
.window-help {
  margin: 5px 0 0;
  color: var(--vv-text-tertiary);
  font-size: 11px;
  line-height: 1.65;
}

.trend-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.inspector-chart {
  width: 100%;
  height: 310px;
  margin-top: 6px;
}

.inspector-chart.cycle-chart {
  height: 248px;
}

.chart-window-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-top: 2px;
  font-size: 11px;
}

.chart-window-caption {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  color: var(--vv-text-tertiary);
}

.chart-window-caption b {
  font-weight: 600;
  color: var(--vv-text);
}

.window-locate-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
  transition: border-color 140ms var(--ease-out), color 140ms var(--ease-out), background-color 140ms var(--ease-out);
}

.window-locate-btn:hover,
.window-locate-btn.highlighted {
  border-color: var(--vv-accent);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.chart-window-shortcuts {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.chart-window-shortcuts :deep(.ant-btn) {
  font-size: 11px;
  height: 24px;
  padding-inline: 9px;
}

.inspector-measurements {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  color: var(--vv-text-tertiary);
  font-size: 11px;
}

.diamond-glyph {
  font-size: 12px;
  line-height: 1;
  color: var(--vv-text-secondary);
}

.inspector-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin: 12px 0 14px;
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

.chart-compactions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: -4px 0 12px;
}

.compaction-marker {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid rgba(189, 134, 147, 0.36);
  border-radius: var(--vv-radius-pill);
  background: rgba(189, 134, 147, 0.1);
  color: var(--vv-text);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
}

.compaction-marker:hover {
  border-color: #bd8693;
  background: rgba(189, 134, 147, 0.18);
}

.compaction-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #bd8693;
  flex-shrink: 0;
}

.compaction-marker b {
  font-weight: 600;
}

.compaction-marker small {
  color: var(--vv-success);
  font-weight: 500;
}

.inspector-notice {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 12px 0 14px;
  padding: 11px 13px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 11px;
  line-height: 1.65;
}

.inspector-notice > svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--vv-text-tertiary);
}

@container task-inspector (max-width: 700px) {
  .inspector-chart {
    height: 276px;
  }
}
</style>
