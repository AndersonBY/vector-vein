<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RadarThree, Edit, Star, Robot, FolderOpen, Time } from '@/icons'
import { formatTaskTime, taskStatusClass } from '@/utils/taskAgentPresentation'
import { buildTaskInsightSummary, formatInspectorCompact, formatInspectorDuration } from '@/utils/taskAgentTimeline'

const props = defineProps({
  open: {
    type: Boolean,
    default: false,
  },
  task: {
    type: Object,
    default: null,
  },
  detail: {
    type: Object,
    default: null,
  },
  runtimeSettings: {
    type: Object,
    default: () => ({}),
  },
  cycleCount: {
    type: Number,
    default: 0,
  },
  isFavorite: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['update:open', 'open-inspector', 'rename', 'toggle-favorite'])
const { t, te, locale } = useI18n()

const tr = (key, zh, en, params = {}) => {
  const fullKey = `workspace.taskAgentSpace.${key}`
  if (te(fullKey)) return t(fullKey, params)
  let text = String(locale.value || '').startsWith('en') ? en : zh
  for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, String(v ?? ''))
  return text
}

const drawerOpen = computed({
  get: () => props.open,
  set: value => emit('update:open', value),
})

const summary = computed(() => buildTaskInsightSummary(props.detail, props.task))
const usage = computed(() => summary.value.usage)

const statusLabel = computed(() => {
  const status = props.task?.status
  if (!status) return '—'
  const key = `workspace.taskAgentSpace.status_${status}`
  return te(key) ? t(key) : status
})

const agentProfileName = computed(() => (
  props.task?.config_snapshot?.agent_profile?.name
  || t('workspace.taskAgentSpace.general_agent')
))

const modelName = computed(() => (
  props.runtimeSettings?.model
  || props.task?.model
  || '—'
))

const modelProvider = computed(() => (
  props.runtimeSettings?.model_provider
  || props.task?.model_provider
  || ''
))

const reasoningEffort = computed(() => {
  const effort = props.runtimeSettings?.reasoning_effort || props.task?.reasoning_effort || ''
  return effort && effort !== 'default' ? effort : ''
})

const permissionLabel = computed(() => {
  const mode = props.runtimeSettings?.permission_mode
    || props.task?.config_snapshot?.agent_profile?.permission_mode
    || ''
  if (!mode) return '—'
  const key = `workspace.taskAgentSpace.permission_${mode}`
  return te(key) ? t(key) : mode
})

const projectSnapshot = computed(() => props.task?.config_snapshot?.project || null)
const projectRoots = computed(() => {
  const project = projectSnapshot.value
  if (!project) return []
  if (Array.isArray(project.roots) && project.roots.length) return project.roots
  if (Array.isArray(project.folders) && project.folders.length) {
    return project.folders.map(item => item.path).filter(Boolean)
  }
  return []
})

const cyclesDisplay = computed(() => {
  const maxCycles = props.task?.config_snapshot?.agent_profile?.max_cycles
  if (Number.isFinite(maxCycles) && maxCycles > 0) {
    return `${props.cycleCount} / ${maxCycles}`
  }
  return t('workspace.taskAgentSpace.cycles_unlimited', { count: props.cycleCount })
})

const formatCount = value => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return value.toLocaleString(locale.value)
}

const formatHitRate = ratio => {
  if (typeof ratio !== 'number' || !Number.isFinite(ratio)) return '—'
  return new Intl.NumberFormat(locale.value, {
    style: 'percent',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(ratio)
}

const hasAnyMeasuredUsage = computed(() => (
  usage.value.inputTokens !== null
  || usage.value.outputTokens !== null
  || usage.value.reasoningTokens !== null
  || usage.value.cacheReadTokens !== null
))

const createdLabel = computed(() => (props.task?.created_at ? formatTaskTime(props.task.created_at, locale.value) : '—'))
const updatedLabel = computed(() => (props.task?.updated_at ? formatTaskTime(props.task.updated_at, locale.value) : '—'))
const elapsedLabel = computed(() => formatInspectorDuration(summary.value.timing.wallMs))
</script>

<template>
  <a-drawer
    v-model:open="drawerOpen"
    placement="right"
    :width="380"
    :title="t('workspace.taskAgentSpace.task_detail')"
    root-class-name="task-overview-drawer"
  >
    <div v-if="task" class="overview-drawer-body">
      <section class="overview-hero">
        <div class="overview-status-row">
          <span class="overview-status-pill" :class="taskStatusClass(task.status)">
            <i class="status-dot" aria-hidden="true" />
            {{ statusLabel }}
          </span>
          <span v-if="usage.reportedCalls !== null" class="overview-calls-chip vv-tabular">
            {{ t('workspace.taskAgentSpace.task_insight_reported_calls_hint', { count: usage.reportedCalls }) }}
          </span>
        </div>
        <h2 class="overview-title">{{ task.title || t('workspace.taskAgentSpace.task_detail') }}</h2>
        <div class="overview-action-bar">
          <a-button type="primary" size="small" class="vv-pressable" @click="emit('open-inspector')">
            <template #icon><RadarThree /></template>
            {{ tr('open_task_insight', '打开任务洞察', 'Open Task Insights') }}
          </a-button>
          <a-button size="small" class="vv-pressable" @click="emit('rename')">
            <template #icon><Edit /></template>
            {{ tr('rename_task', '重命名任务', 'Rename task') }}
          </a-button>
          <a-button size="small" class="vv-pressable" :class="{ 'is-favorited': isFavorite }" @click="emit('toggle-favorite')">
            <template #icon><Star :theme="isFavorite ? 'filled' : 'outline'" /></template>
            {{ t(isFavorite ? 'workspace.taskAgentSpace.unfavorite_task' : 'workspace.taskAgentSpace.favorite_task') }}
          </a-button>
        </div>
      </section>

      <section class="overview-section">
        <dl class="overview-dl">
          <div class="overview-row">
            <dt>{{ t('workspace.taskAgentSpace.source_agent') }}</dt>
            <dd class="overview-agent-val"><Robot /><span>{{ agentProfileName }}</span></dd>
          </div>
          <div class="overview-row">
            <dt>{{ tr('overview_model_effort', '模型与推理', 'Model & Reasoning') }}</dt>
            <dd class="overview-model-val">
              <span class="vv-mono">{{ modelName }}</span>
              <span v-if="modelProvider" class="overview-sub-chip">{{ modelProvider }}</span>
              <span v-if="reasoningEffort" class="overview-sub-chip">{{ reasoningEffort }}</span>
            </dd>
          </div>
          <div class="overview-row">
            <dt>{{ t('workspace.taskAgentSpace.permissions') }}</dt>
            <dd>{{ permissionLabel }}</dd>
          </div>
          <div v-if="projectSnapshot" class="overview-row is-stacked">
            <dt>{{ tr('overview_workspace_project', '工作区项目', 'Workspace Project') }}</dt>
            <dd class="overview-project-val">
              <div class="project-name-line">
                <FolderOpen />
                <strong>{{ projectSnapshot.name || t('workspace.taskAgentSpace.projects') }}</strong>
              </div>
              <div v-if="projectRoots.length" class="project-paths">
                <code v-for="rootPath in projectRoots" :key="rootPath" class="vv-mono" :title="rootPath">{{ rootPath }}</code>
              </div>
            </dd>
          </div>
          <div class="overview-row">
            <dt>{{ tr('overview_cycles', '执行轮次', 'Cycles') }}</dt>
            <dd class="vv-tabular">{{ cyclesDisplay }}</dd>
          </div>
        </dl>
      </section>

      <section class="overview-section">
        <header class="section-label">
          <span>{{ tr('overview_telemetry', '实测 Token 用量', 'Measured Token Usage') }}</span>
          <span v-if="usage.totalTokens !== null" class="section-total vv-tabular">
            {{ formatInspectorCompact(usage.totalTokens) }}
          </span>
        </header>
        <div class="telemetry-grid">
          <div class="telemetry-cell">
            <span class="telemetry-k">{{ t('workspace.taskAgentSpace.task_insight_input_tokens') }}</span>
            <strong class="telemetry-v vv-tabular">{{ formatCount(usage.inputTokens) }}</strong>
          </div>
          <div class="telemetry-cell">
            <span class="telemetry-k">{{ t('workspace.taskAgentSpace.task_insight_output_tokens') }}</span>
            <strong class="telemetry-v vv-tabular">{{ formatCount(usage.outputTokens) }}</strong>
          </div>
          <div class="telemetry-cell">
            <span class="telemetry-k">{{ t('workspace.taskAgentSpace.task_insight_reasoning_tokens') }}</span>
            <strong class="telemetry-v vv-tabular">{{ formatCount(usage.reasoningTokens) }}</strong>
          </div>
          <div class="telemetry-cell">
            <span class="telemetry-k">{{ t('workspace.taskAgentSpace.task_insight_cache_tokens') }}</span>
            <strong class="telemetry-v vv-tabular">
              {{ formatCount(usage.cacheReadTokens) }}
              <small v-if="usage.cacheHitRate !== null" class="cache-rate">{{ formatHitRate(usage.cacheHitRate) }}</small>
            </strong>
          </div>
        </div>
        <p v-if="!hasAnyMeasuredUsage" class="telemetry-note">
          {{ tr('overview_unmeasured', '暂无实测数据', 'No measured telemetry yet') }}
        </p>
      </section>

      <section class="overview-section">
        <header class="section-label">
          <span><Time />{{ tr('overview_timestamps', '时间记录', 'Timestamps') }}</span>
        </header>
        <dl class="overview-dl">
          <div class="overview-row">
            <dt>{{ t('common.create_time') }}</dt>
            <dd class="vv-tabular">{{ createdLabel }}</dd>
          </div>
          <div class="overview-row">
            <dt>{{ t('common.update_time') }}</dt>
            <dd class="vv-tabular">{{ updatedLabel }}</dd>
          </div>
          <div class="overview-row">
            <dt>{{ t('workspace.taskAgentSpace.task_insight_duration') }}</dt>
            <dd class="vv-tabular">{{ elapsedLabel }}</dd>
          </div>
        </dl>
      </section>
    </div>
  </a-drawer>
</template>

<style scoped>
.overview-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
  color: var(--vv-text);
}

.overview-hero {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--vv-border);
}

.overview-status-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.overview-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 12px;
  font-weight: 500;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.overview-status-pill.status-completed {
  background: var(--vv-success-soft);
  color: var(--vv-success);
}

.overview-status-pill.status-processing {
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
}

.overview-status-pill.status-pending,
.overview-status-pill.status-attention {
  background: var(--vv-warning-soft);
  color: var(--vv-warning);
}

.overview-status-pill.status-failed {
  background: var(--vv-danger-soft);
  color: var(--vv-danger);
}

.overview-calls-chip {
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.overview-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.overview-action-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.overview-action-bar :deep(.ant-btn) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: var(--vv-radius-xs);
}

.overview-action-bar :deep(.is-favorited) {
  color: var(--vv-warning);
  border-color: color-mix(in srgb, var(--vv-warning) 35%, transparent);
  background: var(--vv-warning-soft);
}

.overview-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.section-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--vv-text-secondary);
}

.section-label > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.section-total {
  padding: 1px 7px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text);
  font-size: 11px;
  font-weight: 600;
}

.overview-dl {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
}

.overview-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: 12.5px;
  line-height: 1.5;
}

.overview-row.is-stacked {
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
}

.overview-row dt {
  flex-shrink: 0;
  color: var(--vv-text-tertiary);
}

.overview-row dd {
  margin: 0;
  color: var(--vv-text);
  text-align: right;
  overflow-wrap: anywhere;
}

.overview-row.is-stacked dd {
  text-align: left;
}

.overview-agent-val {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.overview-model-val {
  display: inline-flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 5px;
}

.overview-sub-chip {
  padding: 1px 6px;
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 11px;
}

.overview-project-val {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 10px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.project-name-line {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}

.project-paths {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.project-paths code {
  display: block;
  font-size: 11px;
  color: var(--vv-text-secondary);
  overflow-wrap: anywhere;
}

.telemetry-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.telemetry-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.telemetry-k {
  font-size: 11px;
  color: var(--vv-text-tertiary);
}

.telemetry-v {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--vv-text);
}

.cache-rate {
  padding: 1px 5px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
  font-size: 10.5px;
  font-weight: 600;
}

.telemetry-note {
  margin: 0;
  font-size: 11.5px;
  color: var(--vv-text-tertiary);
}
</style>
