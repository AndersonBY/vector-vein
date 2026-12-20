<script setup>
import IconButton from '@/components/IconButton.vue'
import { computed, onBeforeUnmount, onMounted, provide, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Home, ListOne, Calendar, Robot, BookOpen, Connection, ExpandLeft, ExpandRight } from '@/icons'
import TaskAgentProjectNavigation from './TaskAgentProjectNavigation.vue'

const SIDEBAR_WIDTH_KEY = 'task-agent-sidebar-width'
const SIDEBAR_COLLAPSED_KEY = 'task-agent-sidebar-collapsed'
const DEFAULT_SIDEBAR_WIDTH = 248
const MIN_SIDEBAR_WIDTH = 208
const MAX_SIDEBAR_WIDTH = 400
const SIDEBAR_KEY_STEP = 16

const clampSidebarWidth = value => {
  if (value === null || value === undefined || String(value).trim() === '') return DEFAULT_SIDEBAR_WIDTH
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return DEFAULT_SIDEBAR_WIDTH
  return Math.min(MAX_SIDEBAR_WIDTH, Math.max(MIN_SIDEBAR_WIDTH, Math.round(parsed)))
}

const collapsed = ref(false)
const sidebarWidth = ref(DEFAULT_SIDEBAR_WIDTH)
const sidebarResizing = ref(false)

try {
  collapsed.value = localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === 'true'
  sidebarWidth.value = clampSidebarWidth(localStorage.getItem(SIDEBAR_WIDTH_KEY))
} catch { /* Storage is optional. */ }

const persistSidebarWidth = () => {
  try { localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth.value)) } catch { /* Storage is optional. */ }
}

const toggleSidebar = () => {
  stopSidebarResize()
  collapsed.value = !collapsed.value
  try { localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(collapsed.value)) } catch { /* Storage is optional. */ }
}

const resetSidebarWidth = () => {
  sidebarWidth.value = DEFAULT_SIDEBAR_WIDTH
  persistSidebarWidth()
}

let resizeStartX = 0
let resizeStartWidth = DEFAULT_SIDEBAR_WIDTH
let activePointerId = null

function handleSidebarResize(event) {
  if (!sidebarResizing.value || (activePointerId !== null && event.pointerId !== activePointerId)) return
  sidebarWidth.value = clampSidebarWidth(resizeStartWidth + event.clientX - resizeStartX)
}

function stopSidebarResize(event) {
  if (!sidebarResizing.value) return
  if (event && event.type !== 'blur' && activePointerId !== null && event.pointerId !== activePointerId) return
  sidebarResizing.value = false
  activePointerId = null
  persistSidebarWidth()
  window.removeEventListener?.('pointermove', handleSidebarResize)
  window.removeEventListener?.('pointerup', stopSidebarResize)
  window.removeEventListener?.('pointercancel', stopSidebarResize)
  window.removeEventListener?.('blur', stopSidebarResize)
}

const startSidebarResize = event => {
  if (sidebarResizing.value || event.button !== 0 || collapsed.value || window.matchMedia?.('(max-width: 760px)')?.matches) return
  event.preventDefault()
  resizeStartX = event.clientX
  resizeStartWidth = sidebarWidth.value
  activePointerId = Number.isFinite(event.pointerId) ? event.pointerId : null
  sidebarResizing.value = true
  window.addEventListener?.('pointermove', handleSidebarResize)
  window.addEventListener?.('pointerup', stopSidebarResize)
  window.addEventListener?.('pointercancel', stopSidebarResize)
  window.addEventListener?.('blur', stopSidebarResize)
  if (Number.isFinite(event.pointerId)) event.currentTarget?.setPointerCapture?.(event.pointerId)
}

const handleSidebarResizeKeydown = event => {
  let nextWidth = null
  if (event.key === 'ArrowLeft') nextWidth = sidebarWidth.value - SIDEBAR_KEY_STEP
  else if (event.key === 'ArrowRight') nextWidth = sidebarWidth.value + SIDEBAR_KEY_STEP
  else if (event.key === 'Home') nextWidth = MIN_SIDEBAR_WIDTH
  else if (event.key === 'End') nextWidth = MAX_SIDEBAR_WIDTH
  else if (event.key === 'Enter') {
    event.preventDefault()
    resetSidebarWidth()
    return
  }
  if (nextWidth === null) return
  event.preventDefault()
  sidebarWidth.value = clampSidebarWidth(nextWidth)
  persistSidebarWidth()
}

const route = useRoute()
const { t, te, locale } = useI18n()
const tr = (key, zh, en) => {
  const fullKey = `workspace.taskAgentSpace.${key}`
  if (te(fullKey)) return t(fullKey)
  return String(locale.value || '').startsWith('en') ? en : zh
}

const activeSection = computed(() => route.meta.taskAgentSection || 'workbench')
const projectContext = ref(''), projectNavigation = ref(null)
const projectDeletion = ref(null)
const workbenchComposerDraft = ref(null)
const favoritesRevision = ref(0)

const handleTasksChanged = () => {
  projectNavigation.value?.refresh?.()
}
const handleFavoritesChanged = () => {
  favoritesRevision.value++
}

onMounted(() => {
  window.addEventListener?.('task-agent-tasks-changed', handleTasksChanged)
  window.addEventListener?.('task-agent-favorites-changed', handleFavoritesChanged)
})

onBeforeUnmount(() => {
  stopSidebarResize()
  window.removeEventListener?.('task-agent-tasks-changed', handleTasksChanged)
  window.removeEventListener?.('task-agent-favorites-changed', handleFavoritesChanged)
})

provide('taskAgentWorkbenchDraft', workbenchComposerDraft)
provide('taskAgentProjectContext', projectContext)
provide('taskAgentProjectDeletion', projectDeletion)
provide('taskAgentFavoritesRevision', favoritesRevision)
provide('refreshTaskAgentProjects', () => projectNavigation.value?.refresh())
</script>

<template>
  <div
    class="task-agent-space"
    :class="{ 'sidebar-collapsed': collapsed, 'sidebar-resizing': sidebarResizing }"
    :style="{ '--task-agent-sidebar-width': `${sidebarWidth}px` }"
  >
    <aside class="task-agent-sidebar">
      <nav class="task-agent-navigation" :aria-label="t('workspace.taskAgentSpace.navigation')">
        <router-link
          :to="{ name: 'taskAgentWorkbench' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.workbench')"
          :title="t('workspace.taskAgentSpace.workbench')"
          :class="{ active: activeSection === 'workbench' }"
        >
          <Home />
          <span>{{ t('workspace.taskAgentSpace.workbench') }}</span>
        </router-link>
        <router-link
          :to="{ name: 'taskAgentTasks' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.tasks')"
          :title="t('workspace.taskAgentSpace.tasks')"
          :class="{ active: activeSection === 'tasks' }"
        >
          <ListOne />
          <span>{{ t('workspace.taskAgentSpace.tasks') }}</span>
        </router-link>
        <router-link
          :to="{ name: 'taskAgentSchedules' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.scheduling.title')"
          :title="t('workspace.taskAgentSpace.scheduling.title')"
          :class="{ active: activeSection === 'schedules' }"
        >
          <Calendar />
          <span>{{ t('workspace.taskAgentSpace.scheduling.title') }}</span>
        </router-link>
        <router-link
          :to="{ name: 'taskAgentAgents' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.profile_navigation')"
          :title="t('workspace.taskAgentSpace.profile_navigation')"
          :class="{ active: activeSection === 'agents' }"
        >
          <Robot />
          <span>{{ t('workspace.taskAgentSpace.profile_navigation') }}</span>
        </router-link>
        <router-link
          :to="{ name: 'taskAgentSkills' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.skills_navigation')"
          :title="t('workspace.taskAgentSpace.skills_navigation')"
          :class="{ active: activeSection === 'skills' }"
        >
          <BookOpen />
          <span>{{ t('workspace.taskAgentSpace.skills_navigation') }}</span>
        </router-link>
        <router-link
          :to="{ name: 'taskAgentMCP' }"
          class="task-agent-nav-item"
          :aria-label="t('workspace.taskAgentSpace.mcp_navigation')"
          :title="t('workspace.taskAgentSpace.mcp_navigation')"
          :class="{ active: activeSection === 'mcp' }"
        >
          <Connection />
          <span>{{ t('workspace.taskAgentSpace.mcp_navigation') }}</span>
        </router-link>
      </nav>
      <TaskAgentProjectNavigation
        ref="projectNavigation"
        class="sidebar-projects"
        :active-project-id="String(route.params.projectId || route.query.project_id || projectContext || '')"
        @deleted="projectDeletion = $event"
      />
      <div class="sidebar-collapse-action">
        <IconButton
          class="sidebar-collapse"
          :aria-label="t(collapsed ? 'workspace.taskAgentSpace.expand_sidebar' : 'workspace.taskAgentSpace.collapse_sidebar')"
          :aria-pressed="collapsed"
          @click="toggleSidebar"
          size="small"
          :text="t(collapsed ? 'workspace.taskAgentSpace.expand_sidebar' : 'workspace.taskAgentSpace.collapse_sidebar')"
        >
          <template #icon><ExpandRight v-if="collapsed" /><ExpandLeft v-else /></template>
        </IconButton>
      </div>
      <div
        v-if="!collapsed"
        class="sidebar-resize-handle"
        role="separator"
        tabindex="0"
        aria-orientation="vertical"
        :aria-label="tr('resize_sidebar', '调整侧边栏宽度（双击重置）', 'Resize sidebar (double-click to reset)')"
        :aria-valuenow="sidebarWidth"
        :aria-valuemin="MIN_SIDEBAR_WIDTH"
        :aria-valuemax="MAX_SIDEBAR_WIDTH"
        @pointerdown="startSidebarResize"
        @dblclick="resetSidebarWidth"
        @keydown="handleSidebarResizeKeydown"
      />
    </aside>
    <div class="task-agent-content">
      <router-view />
    </div>
  </div>
</template>

<style scoped>
.task-agent-space {
  display: flex;
  height: calc(100vh - var(--vv-header-height, 56px));
  height: calc(100dvh - var(--vv-header-height, 56px));
  min-height: 0;
  overflow: hidden;
  color: var(--vv-text);
  background: var(--vv-bg-surface);
}
.task-agent-sidebar {
  position: relative;
  display: flex;
  flex-direction: column;
  width: var(--task-agent-sidebar-width, 248px);
  flex: 0 0 var(--task-agent-sidebar-width, 248px);
  border-right: 1px solid var(--vv-border);
  background: var(--vv-bg-subtle);
  transition: width 180ms var(--ease-out), flex-basis 180ms var(--ease-out);
}
.sidebar-resizing {
  cursor: col-resize;
  user-select: none;
}
.sidebar-resizing .task-agent-sidebar {
  transition: none;
}
.sidebar-resize-handle {
  position: absolute;
  top: 0;
  right: -4px;
  bottom: 0;
  z-index: 8;
  width: 8px;
  cursor: col-resize;
  touch-action: none;
}
.sidebar-resize-handle::after {
  content: '';
  position: absolute;
  top: 0;
  right: 3px;
  bottom: 0;
  width: 2px;
  background: var(--vv-accent);
  opacity: 0;
  transition: opacity 140ms var(--ease-out);
}
.sidebar-resize-handle:hover::after,
.sidebar-resize-handle:focus-visible::after,
.sidebar-resizing .sidebar-resize-handle::after {
  opacity: 0.72;
}
.sidebar-resize-handle:focus-visible {
  outline: none;
}

.task-agent-navigation {
  flex-shrink: 0;
  display: flex;
  padding: 10px 8px;
  flex-direction: column;
  gap: 2px;
}
.task-agent-nav-item {
  display: flex;
  height: 36px;
  padding: 0 10px;
  align-items: center;
  gap: 10px;
  border-radius: var(--vv-radius-sm);
  color: var(--vv-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  text-decoration: none;
  transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out);
}
.task-agent-nav-item:hover {
  background: var(--vv-bg-hover);
  color: var(--vv-text);
}
.task-agent-nav-item.active {
  color: var(--vv-accent);
  background: var(--vv-accent-soft);
}
.task-agent-content {
  min-width: 0;
  flex: 1;
  overflow-y: auto;
  background: var(--vv-bg-canvas);
}
.sidebar-collapse-action { margin: auto 10px 12px; }
:deep(.sidebar-collapse) { display: grid; place-items: center; margin: 0; border: 0; border-radius: var(--vv-radius-xs); background: transparent; color: var(--vv-text-secondary); cursor: pointer; }
:deep(.sidebar-collapse):hover { background: var(--vv-bg-hover); color: var(--vv-text); }
:deep(.sidebar-collapse):focus-visible { outline: 2px solid var(--vv-accent); }
.sidebar-collapsed .task-agent-sidebar { width: 56px; flex-basis: 56px; }
.sidebar-collapsed .task-agent-nav-item { justify-content: center; padding-inline: 0; }
.sidebar-collapsed .task-agent-nav-item span { display: none; }
.sidebar-collapsed .sidebar-projects { display: none; }
@media (max-width: 760px) {
  .task-agent-sidebar {
    width: 58px;
    flex-basis: 58px;
  }
  .task-agent-nav-item {
    justify-content: center;
    padding-inline: 0;
  }
  .task-agent-nav-item span,
  .sidebar-projects,
  .sidebar-resize-handle {
    display: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .task-agent-sidebar,
  .task-agent-nav-item,
  .sidebar-resize-handle::after {
    transition: none;
  }
}
</style>
