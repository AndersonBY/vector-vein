<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { theme } from 'ant-design-vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { PieChart } from 'echarts/charts'
import { GraphicComponent, TooltipComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import {
  CONTEXT_COLORS,
  contextDistribution,
  createInspectorTranslator,
  formatCompactTokens,
  requestKeyOf,
} from './overview.js'
import {
  contextShare,
  contextTooltip,
  snapshotTooltip,
  tokenCount,
  viewportTooltipPosition,
} from './chartTooltip.js'
import './chartTooltip.css'

use([CanvasRenderer, PieChart, GraphicComponent, TooltipComponent])

const props = defineProps({
  request: { type: Object, default: null },
  contextSnapshot: { type: Object, default: null },
  active: { type: Boolean, default: true },
})

const emit = defineEmits(['select-category'])

const { t, te, locale } = useI18n()
const { token } = theme.useToken()
const tr = createInspectorTranslator(t, te, locale)

const chart = ref(null)
const getChart = () => chart.value?.chart || null
const hoveredCategory = ref('')
const canResize = typeof ResizeObserver !== 'undefined'

const requestDistribution = computed(() => (props.request ? contextDistribution(props.request) : null))

const useRequestMode = computed(() => (
  Boolean(props.request && requestDistribution.value && requestDistribution.value.total > 0)
))

const snapshotParts = computed(() => {
  const ctx = props.contextSnapshot
  if (!ctx?.hasComposition || !Array.isArray(ctx.parts)) return []
  return ctx.parts.map(part => ({
    key: part.key,
    label: tr(`part_${part.key}`),
    value: part.value,
    share: part.share,
    color: part.color || CONTEXT_COLORS.unclassified,
  }))
})

const hasData = computed(() => useRequestMode.value || snapshotParts.value.length > 0)

const legendRows = computed(() => {
  if (useRequestMode.value) {
    const dist = requestDistribution.value
    return dist.categories.map(category => {
      const value = dist.parts[category] || 0
      return {
        key: category,
        label: tr(`category_${category}`),
        value,
        shareText: contextShare(props.request, category, locale.value),
        color: CONTEXT_COLORS[category] || CONTEXT_COLORS.unclassified,
      }
    })
  }
  return snapshotParts.value.map(part => ({
    key: part.key,
    label: part.label,
    value: part.value,
    shareText: new Intl.NumberFormat(locale.value, {
      style: 'percent',
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    }).format(Number.isFinite(part.share) ? part.share : 0),
    color: part.color,
  }))
})

const centerTotal = computed(() => {
  if (useRequestMode.value) return requestDistribution.value.total
  return props.contextSnapshot?.compositionTotal ?? 0
})

const centerSubLabel = computed(() => {
  if (useRequestMode.value) {
    return tr(requestDistribution.value.reported ? 'provider_input' : 'current_estimate_source')
  }
  return tr('current_estimate_source')
})

const option = computed(() => {
  if (!hasData.value) return null
  const textColor = token.value.colorText || '#0f172a'
  const mutedColor = token.value.colorTextSecondary || '#64748b'

  return {
    animation: false,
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
        const key = params?.data?.category
        if (useRequestMode.value) {
          return contextTooltip(props.request, key, tr, locale.value)
        }
        return snapshotTooltip(snapshotParts.value, key, centerTotal.value, tr, locale.value)
      },
    },
    series: [{
      type: 'pie',
      stillShowZeroSum: false,
      radius: ['62%', '82%'],
      center: ['50%', '50%'],
      label: { show: false },
      emphasis: { scaleSize: 4 },
      data: legendRows.value.map(item => ({
        name: item.label,
        category: item.key,
        value: item.value,
        itemStyle: { color: item.color },
      })),
    }],
    graphic: [
      {
        type: 'text',
        left: 'center',
        top: '39%',
        silent: true,
        style: {
          text: formatCompactTokens(centerTotal.value),
          fill: textColor,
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
          text: centerSubLabel.value,
          fill: mutedColor,
          fontSize: 10,
        },
      },
    ],
  }
})

function hideHighlight() {
  hoveredCategory.value = ''
  const inst = getChart()
  if (!inst) return
  inst.dispatchAction?.({ type: 'hideTip' })
  inst.dispatchAction?.({ type: 'downplay' })
}

function showHighlight(index) {
  const row = legendRows.value[index]
  if (!row) return
  hoveredCategory.value = row.key
  if (!props.active || !(row.value > 0)) return
  const inst = getChart()
  if (!inst) return
  inst.dispatchAction?.({ type: 'highlight', seriesIndex: 0, dataIndex: index })
  inst.dispatchAction?.({ type: 'showTip', seriesIndex: 0, dataIndex: index })
}

function onPieMouseOver(event) {
  if (event?.componentType === 'series' && event?.data?.category) {
    hoveredCategory.value = event.data.category
  }
}

function onPieMouseOut() {
  hoveredCategory.value = ''
}

function mapCategoryTarget(key) {
  if (useRequestMode.value) {
    return key === 'unclassified' ? 'all' : key
  }
  const map = {
    instructions: 'system',
    tools: 'tools',
    summary: 'summary',
    pendingInput: 'user',
    history: 'all',
    unclassified: 'all',
  }
  return map[key] || 'all'
}

function selectCategory(key) {
  hideHighlight()
  emit('select-category', mapCategoryTarget(key))
}

watch([() => props.active, () => requestKeyOf(props.request)], hideHighlight)

onBeforeUnmount(() => {
  try {
    hideHighlight()
  } catch {
    // Disposed
  }
})
</script>

<template>
  <div v-if="hasData" class="composition-detail">
    <VChart
      v-if="active && option"
      ref="chart"
      class="composition-donut"
      :option="option"
      :autoresize="canResize"
      :aria-label="tr('context_composition')"
      @click="event => event?.componentType === 'series' && event?.data?.category && selectCategory(event.data.category)"
      @mouseover="onPieMouseOver"
      @mouseout="onPieMouseOut"
      @globalout="onPieMouseOut"
    />
    <div class="composition-parts">
      <button
        v-for="(row, index) in legendRows"
        :key="row.key"
        type="button"
        class="composition-part"
        :class="{ active: hoveredCategory === row.key }"
        :data-composition-category="row.key"
        :aria-label="`${row.label} · ${tokenCount(row.value, locale)} · ${row.shareText}`"
        @mouseenter="showHighlight(index)"
        @mouseleave="hideHighlight"
        @focus="showHighlight(index)"
        @blur="hideHighlight"
        @keydown.esc="hideHighlight"
        @click="selectCategory(row.key)"
      >
        <span class="part-label">
          <i :style="{ background: row.color }"></i>
          <span>{{ row.label }}</span>
        </span>
        <span class="vv-mono part-tokens">{{ tokenCount(row.value, locale) }}</span>
        <small class="vv-mono part-share">{{ row.shareText }}</small>
      </button>
    </div>
  </div>
</template>

<style scoped>
.composition-detail {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 14px 0 12px;
  min-width: 0;
}

.composition-donut {
  width: 138px;
  height: 152px;
  flex-shrink: 0;
}

.composition-parts {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.composition-part {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 6px 8px;
  border: 0;
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text);
  font: inherit;
  font-size: 11px;
  cursor: pointer;
  transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out);
}

.composition-part:hover,
.composition-part.active {
  background: var(--vv-bg-hover);
}

.composition-part.active {
  color: var(--vv-accent-strong);
}

.part-label {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: 1;
  min-width: 0;
  text-align: left;
}

.part-label > span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.part-label i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.part-tokens {
  color: var(--vv-text);
  font-weight: 500;
}

.part-share {
  width: 44px;
  text-align: right;
  color: var(--vv-text-tertiary);
  font-size: 10px;
}

@container task-inspector (max-width: 700px) {
  .composition-detail {
    gap: 10px;
  }

  .composition-donut {
    width: 116px;
    height: 136px;
  }
}
</style>
