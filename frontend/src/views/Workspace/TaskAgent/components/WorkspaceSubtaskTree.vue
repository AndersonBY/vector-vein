<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { OpenExternal, Right, Robot, Search } from '@/icons'
import { createInspectorTranslator, formatDurationMs } from '../inspector/overview.js'

const props = defineProps({
  subtasks: { type: Array, default: () => [] },
  selectedKey: { type: String, default: '' },
  searchable: { type: Boolean, default: true },
  emptyText: { type: String, default: '' },
})

const emit = defineEmits(['select'])

const { t, te, locale } = useI18n()
const tr = createInspectorTranslator(t, te, locale)

const searchQuery = ref('')
const collapsedKeys = ref(new Set())

const resolveKey = (item, fallbackIndex = 0) => String(
  item?.key
  || item?.child_session_id
  || item?.task_id
  || item?.session_id
  || item?.id
  || `subtask:${fallbackIndex}`,
)

const parseTime = value => {
  if (typeof value === 'number' && Number.isFinite(value)) return value > 1e12 ? value : value * 1000
  if (typeof value === 'string' && value.trim()) {
    const ms = Date.parse(value)
    return Number.isFinite(ms) ? ms : null
  }
  return null
}

const resolveDurationMs = item => {
  if (typeof item?.duration_ms === 'number' && Number.isFinite(item.duration_ms) && item.duration_ms >= 0) {
    return item.duration_ms
  }
  if (typeof item?.durationMs === 'number' && Number.isFinite(item.durationMs) && item.durationMs >= 0) {
    return item.durationMs
  }
  const start = parseTime(item?.started_at ?? item?.create_time ?? item?.created_at)
  const end = parseTime(item?.completed_at ?? item?.complete_time ?? item?.updated_at)
  if (start !== null && end !== null && end >= start) return end - start
  return null
}

const normalizeStatus = item => String(item?.status || 'pending').toLowerCase()

const statusTone = status => {
  if (['completed', 'finished', 'success'].includes(status)) return 'success'
  if (['running', 'processing', 'in_progress'].includes(status)) return 'running'
  if (['failed', 'error', 'cancelled', 'canceled', 'interrupted'].includes(status)) return 'danger'
  if (['waiting_for_user', 'waiting_for_approval', 'paused', 'unknown'].includes(status)) return 'warning'
  return 'muted'
}

const statusLabel = item => {
  const raw = String(item?.status || '').trim()
  if (!raw) return '—'
  const lower = raw.toLowerCase()
  const childKey = `workspace.taskAgentSpace.child_${lower}`
  if (te(childKey)) return t(childKey)
  const upperKey = `workspace.taskAgentSpace.status_${raw.toUpperCase()}`
  if (te(upperKey)) return t(upperKey)
  return raw
}

const nodeTitle = (item, index) => (
  item?.title
  || item?.agent_name
  || item?.name
  || `${t('workspace.taskAgentSpace.sub_agent')} #${index + 1}`
)

const nodeSubtitle = item => {
  const parts = []
  if (item?.agent_name && item?.title && item.agent_name !== item.title) parts.push(item.agent_name)
  const sessionId = item?.child_session_id || item?.task_id || item?.session_id
  if (sessionId) parts.push(sessionId)
  return parts.join(' · ')
}

/**
 * Supports both nested `{ children: [...] }` trees and flat arrays linked via
 * `parent_session_id` / `parent_task_id` / `parent_tool_call_id`.
 */
const treeRoots = computed(() => {
  const list = Array.isArray(props.subtasks) ? props.subtasks : []
  if (!list.length) return []

  const hasNestedChildren = list.some(item => Array.isArray(item?.children) && item.children.length > 0)
  if (hasNestedChildren) {
    const wrapNested = (items, prefix = '') => items.map((item, index) => {
      const key = resolveKey(item, `${prefix}${index}`)
      return {
        key,
        raw: item,
        title: nodeTitle(item, index),
        subtitle: nodeSubtitle(item),
        status: normalizeStatus(item),
        statusText: statusLabel(item),
        tone: statusTone(normalizeStatus(item)),
        durationMs: resolveDurationMs(item),
        children: Array.isArray(item?.children) ? wrapNested(item.children, `${key}/`) : [],
      }
    })
    return wrapNested(list)
  }

  const nodes = list.map((item, index) => {
    const key = resolveKey(item, index)
    const st = normalizeStatus(item)
    return {
      key,
      raw: item,
      title: nodeTitle(item, index),
      subtitle: nodeSubtitle(item),
      status: st,
      statusText: statusLabel(item),
      tone: statusTone(st),
      durationMs: resolveDurationMs(item),
      children: [],
    }
  })

  const lookup = new Map()
  for (const node of nodes) {
    lookup.set(node.key, node)
    const raw = node.raw
    for (const alias of [raw?.key, raw?.child_session_id, raw?.task_id, raw?.session_id, raw?.id, raw?.tool_call_id]) {
      if (alias && !lookup.has(String(alias))) lookup.set(String(alias), node)
    }
  }

  const isAncestor = (candidateParent, childNode) => {
    const visited = new Set([childNode.key])
    const stack = [...childNode.children]
    while (stack.length) {
      const current = stack.pop()
      if (current.key === candidateParent.key) return true
      if (!visited.has(current.key)) {
        visited.add(current.key)
        stack.push(...current.children)
      }
    }
    return false
  }

  const roots = []
  for (const node of nodes) {
    const raw = node.raw
    const parentRef = raw?.parent_session_id || raw?.parent_task_id || raw?.parent_tool_call_id
    const parentNode = parentRef ? lookup.get(String(parentRef)) : null
    if (parentNode && parentNode !== node && !isAncestor(parentNode, node)) {
      parentNode.children.push(node)
    } else {
      roots.push(node)
    }
  }
  return roots
})

const normalizedQuery = computed(() => searchQuery.value.trim().toLowerCase())

const matchesNode = (node, query) => {
  if (!query) return true
  const raw = node.raw || {}
  const haystack = [
    node.title,
    node.subtitle,
    node.statusText,
    node.status,
    raw.child_session_id,
    raw.task_id,
    raw.agent_name,
    raw.error,
    raw.final_output,
  ].filter(Boolean).join(' ').toLowerCase()
  return haystack.includes(query)
}

const filteredRoots = computed(() => {
  const query = normalizedQuery.value
  if (!query) return treeRoots.value
  const prune = nodes => {
    const kept = []
    for (const node of nodes) {
      const keptChildren = prune(node.children)
      if (matchesNode(node, query) || keptChildren.length > 0) {
        kept.push({ ...node, children: keptChildren })
      }
    }
    return kept
  }
  return prune(treeRoots.value)
})

const flatVisibleRows = computed(() => {
  const rows = []
  const searching = Boolean(normalizedQuery.value)
  const walk = (nodes, depth) => {
    for (const node of nodes) {
      const hasChildren = node.children.length > 0
      const expanded = searching || !collapsedKeys.value.has(node.key)
      rows.push({ ...node, depth, hasChildren, expanded })
      if (hasChildren && expanded) {
        walk(node.children, depth + 1)
      }
    }
  }
  walk(filteredRoots.value, 0)
  return rows
})

function toggleNode(key) {
  const next = new Set(collapsedKeys.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedKeys.value = next
}

watch(() => props.subtasks, () => {
  const validKeys = new Set()
  const collect = nodes => {
    for (const node of nodes) {
      validKeys.add(node.key)
      collect(node.children)
    }
  }
  collect(treeRoots.value)
  if (collapsedKeys.value.size > 0) {
    collapsedKeys.value = new Set([...collapsedKeys.value].filter(key => validKeys.has(key)))
  }
})
</script>

<template>
  <div class="subtask-tree-wrapper">
    <div v-if="searchable && subtasks.length > 0" class="subtask-search-bar">
      <a-input
        v-model:value="searchQuery"
        size="small"
        allow-clear
        :placeholder="tr('search_subtasks')"
        :aria-label="tr('search_subtasks')"
      >
        <template #prefix><Search :size="14" class="search-icon" /></template>
      </a-input>
    </div>

    <ul v-if="flatVisibleRows.length" class="subtask-tree" role="tree">
      <li
        v-for="row in flatVisibleRows"
        :key="row.key"
        role="treeitem"
        :aria-level="row.depth + 1"
        :aria-expanded="row.hasChildren ? row.expanded : undefined"
        :aria-selected="selectedKey === row.key ? 'true' : undefined"
        :data-subtask-id="row.key"
        class="subtask-tree-item"
        :class="{ selected: selectedKey === row.key }"
        :style="{ '--tree-depth': row.depth }"
      >
        <div class="subtask-node">
          <button
            v-if="row.hasChildren"
            type="button"
            class="subtask-toggle"
            :disabled="Boolean(normalizedQuery)"
            :aria-label="row.expanded ? tr('collapse_subtask', { title: row.title }) : tr('expand_subtask', { title: row.title })"
            @click.stop="toggleNode(row.key)"
          >
            <Right :size="13" :class="{ expanded: row.expanded }" />
          </button>
          <span v-else class="subtask-toggle-spacer" aria-hidden="true"></span>

          <button type="button" class="subtask-row-btn" @click="emit('select', row.raw)">
            <span class="subtask-avatar" :class="`tone-${row.tone}`">
              <Robot :size="15" />
              <span class="status-dot" :class="`tone-${row.tone}`" aria-hidden="true"></span>
            </span>

            <span class="subtask-info">
              <strong class="subtask-title">{{ row.title }}</strong>
              <span v-if="row.subtitle" class="subtask-sub vv-mono">{{ row.subtitle }}</span>
            </span>

            <span v-if="row.durationMs != null" class="subtask-duration vv-mono">
              {{ formatDurationMs(row.durationMs) }}
            </span>

            <span class="subtask-status-badge" :class="`tone-${row.tone}`">
              {{ row.statusText }}
            </span>

            <OpenExternal :size="13" class="subtask-open-icon" />
          </button>
        </div>
      </li>
    </ul>

    <p v-else class="subtask-empty">
      {{ normalizedQuery ? tr('no_matching_subtasks') : (emptyText || t('workspace.taskAgentSpace.no_subtasks')) }}
    </p>
  </div>
</template>

<style scoped>
.subtask-tree-wrapper {
  min-width: 0;
}

.subtask-search-bar {
  margin-bottom: 10px;
}

.search-icon {
  color: var(--vv-text-tertiary);
}

.subtask-tree {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
  overflow: hidden;
}

.subtask-tree-item {
  border-bottom: 1px solid var(--vv-border-subtle);
  padding-left: calc(var(--tree-depth, 0) * 20px);
  transition: background-color 140ms var(--ease-out);
}

.subtask-tree-item:last-child {
  border-bottom: 0;
}

.subtask-tree-item.selected {
  background: var(--vv-bg-active);
}

.subtask-node {
  display: flex;
  align-items: center;
  min-width: 0;
  position: relative;
}

.subtask-tree-item[style*="--tree-depth: 1"] .subtask-node::before,
.subtask-tree-item[style*="--tree-depth: 2"] .subtask-node::before,
.subtask-tree-item[style*="--tree-depth: 3"] .subtask-node::before {
  content: '';
  position: absolute;
  left: -8px;
  top: 0;
  bottom: 0;
  width: 1px;
  background: var(--vv-border);
}

.subtask-toggle,
.subtask-toggle-spacer {
  width: 28px;
  height: 32px;
  flex: 0 0 28px;
}

.subtask-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  background: transparent;
  color: var(--vv-text-tertiary);
  cursor: pointer;
}

.subtask-toggle:hover:not(:disabled) {
  color: var(--vv-text);
}

.subtask-toggle svg {
  transition: transform 150ms var(--ease-out);
}

.subtask-toggle svg.expanded {
  transform: rotate(90deg);
}

.subtask-row-btn {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 12px 11px 2px;
  border: 0;
  background: transparent;
  color: var(--vv-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.subtask-row-btn:hover {
  background: var(--vv-bg-hover);
}

.subtask-avatar {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  flex-shrink: 0;
}

.status-dot {
  position: absolute;
  right: -3px;
  bottom: -3px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 1.5px solid var(--vv-bg-surface);
  background: var(--vv-text-disabled);
}

.status-dot.tone-success {
  background: var(--vv-success);
}

.status-dot.tone-running {
  background: var(--vv-accent);
  animation: subtask-pulse 1.6s ease-in-out infinite;
}

.status-dot.tone-danger {
  background: var(--vv-danger);
}

.status-dot.tone-warning {
  background: var(--vv-warning);
}

@keyframes subtask-pulse {
  0%, 100% {
    opacity: 1;
  }
  50% {
    opacity: 0.4;
  }
}

.subtask-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.subtask-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--vv-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.subtask-sub {
  font-size: 10px;
  color: var(--vv-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.subtask-duration {
  font-size: 11px;
  color: var(--vv-text-secondary);
  white-space: nowrap;
  flex-shrink: 0;
}

.subtask-status-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--vv-radius-pill);
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
}

.subtask-status-badge.tone-success {
  background: var(--vv-success-soft);
  color: var(--vv-success);
}

.subtask-status-badge.tone-running {
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.subtask-status-badge.tone-danger {
  background: var(--vv-danger-soft);
  color: var(--vv-danger);
}

.subtask-status-badge.tone-warning {
  background: var(--vv-warning-soft);
  color: var(--vv-warning);
}

.subtask-open-icon {
  color: var(--vv-text-tertiary);
  flex-shrink: 0;
}

.subtask-row-btn:hover .subtask-open-icon {
  color: var(--vv-accent);
}

.subtask-empty {
  padding: 18px 12px;
  margin: 0;
  color: var(--vv-text-tertiary);
  font-size: 12px;
  text-align: center;
}
</style>
