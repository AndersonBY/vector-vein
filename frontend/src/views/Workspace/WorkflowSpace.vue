<script setup>
import IconButton from '@/components/IconButton.vue'
import { ref, nextTick, watch, onBeforeMount, computed } from "vue"
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { message } from 'ant-design-vue'
import { Home, Star, More, Delete, ExpandLeft, ExpandRight, AlarmClock, Plus, ViewGridCard } from '@/icons'
import { storeToRefs } from 'pinia'
import { useUserSettingsStore } from '@/stores/userSettings'
import { useUserWorkflowsStore } from "@/stores/userWorkflows"
import { formatTime } from '@/utils/util'
import { workflowAPI } from "@/api/workflow"
import { FEATURE_FLAGS, isFeatureEnabled } from '@/config/featureFlags'

const { t } = useI18n()
const loading = ref(false)
const userSettingsStore = useUserSettingsStore()
const { language } = storeToRefs(userSettingsStore)
const userWorkflowsStore = useUserWorkflowsStore()
const { userFastAccessWorkflows } = storeToRefs(userWorkflowsStore)
const route = useRoute()
const router = useRouter()
const workflowId = ref(route.params.workflowId)
const collapsed = ref(false)
try {
  collapsed.value = localStorage.getItem('workflow-sidebar-collapsed') === 'true'
} catch { /* Storage is optional. */ }

const toggleSidebar = () => {
  collapsed.value = !collapsed.value
  try {
    localStorage.setItem('workflow-sidebar-collapsed', String(collapsed.value))
  } catch { /* Storage is optional. */ }
}

const scheduleFeatureEnabled = isFeatureEnabled(FEATURE_FLAGS.schedule)

const activeSection = computed(() => {
  if (route.name === 'WorkflowSpaceMain') {
    return route.query.tab === 'official-workflow-templates' ? 'templates' : 'my_index'
  }
  if (route.name === 'WorkflowTemplate') return 'templates'
  if (route.name === 'WorkflowScheduleManager') return 'schedule_manager'
  if (route.name === 'WorkflowTrash') return 'trash'
  if (route.name === 'WorkflowUse') return String(route.params.workflowId || '')
  return 'my_index'
})

const syncRouteState = (currentRoute) => {
  if (currentRoute.name === 'WorkflowUse') {
    workflowId.value = currentRoute.params.workflowId
  }
}

onBeforeMount(async () => {
  syncRouteState(route)
  await userWorkflowsStore.refreshWorkflows()
})

watch(() => [route.name, route.params.workflowId], () => {
  syncRouteState(route)
})

const newWorkflowIndex = ref(1)

const add = async () => {
  const response = await workflowAPI('create', {
    title: t('workspace.workflowSpace.new_workflow') + newWorkflowIndex.value,
    language: language.value,
  })
  if (response.status != 200) {
    message.error(response.msg)
    return
  }
  const workflow = response.data
  workflow.update_time = formatTime(workflow.update_time)
  workflow.create_time = formatTime(workflow.create_time)
  userWorkflowsStore.addUserWorkflow(workflow)

  nextTick(async () => {
    workflowId.value = workflow.wid
    await router.push({ name: 'WorkflowEditor', params: { workflowId: workflow.wid } })
  })
}

const deleteWorkflowFromFastAccess = async (wid) => {
  const response = await workflowAPI('delete_from_fast_access', { wid })
  if (response.status == 200) {
    message.success(t('workspace.workflowSpace.delete_from_fast_access_success'))
    await userWorkflowsStore.refreshWorkflows()
  } else {
    message.error(t('workspace.workflowSpace.delete_from_fast_access_failed'))
  }
}
</script>

<template>
  <div class="workflow-space" :class="{ 'sidebar-collapsed': collapsed }">
    <aside class="workflow-sidebar">
      <nav class="workflow-navigation" :aria-label="t('components.layout.basicHeader.workflow_space')">
        <router-link
          id="my_index"
          :to="{ name: 'WorkflowSpaceMain', query: { tab: 'my-workflows' } }"
          class="workflow-nav-item vv-pressable"
          :class="{ active: activeSection === 'my_index' }"
          :title="t('workspace.workflowSpaceMain.my_workflows')"
          :aria-label="t('workspace.workflowSpaceMain.my_workflows')"
        >
          <Home :size="16" class="nav-icon" />
          <span class="nav-label">{{ t('workspace.workflowSpaceMain.my_workflows') }}</span>
        </router-link>

        <router-link
          :to="{ name: 'WorkflowSpaceMain', query: { tab: 'official-workflow-templates' } }"
          class="workflow-nav-item vv-pressable"
          :class="{ active: activeSection === 'templates' }"
          :title="t('workspace.workflowSpaceMain.official_workflow_template')"
          :aria-label="t('workspace.workflowSpaceMain.official_workflow_template')"
        >
          <ViewGridCard :size="16" class="nav-icon" />
          <span class="nav-label">{{ t('workspace.workflowSpaceMain.official_workflow_template') }}</span>
        </router-link>

        <router-link
          v-if="scheduleFeatureEnabled"
          :to="{ name: 'WorkflowScheduleManager' }"
          class="workflow-nav-item vv-pressable"
          :class="{ active: activeSection === 'schedule_manager' }"
          :title="t('workspace.workflowSpace.manage_schedule')"
          :aria-label="t('workspace.workflowSpace.manage_schedule')"
        >
          <AlarmClock :size="16" class="nav-icon" />
          <span class="nav-label">{{ t('workspace.workflowSpace.manage_schedule') }}</span>
        </router-link>

        <router-link
          :to="{ name: 'WorkflowTrash' }"
          class="workflow-nav-item vv-pressable"
          :class="{ active: activeSection === 'trash' }"
          :title="t('workspace.workflowSpace.trash')"
          :aria-label="t('workspace.workflowSpace.trash')"
        >
          <Delete :size="16" class="nav-icon" />
          <span class="nav-label">{{ t('workspace.workflowSpace.trash') }}</span>
        </router-link>
      </nav>

      <div class="sidebar-divider" aria-hidden="true" />

      <div v-if="!collapsed" class="fast-access-section">
        <div class="section-header">
          <span class="section-title">
            <Star :size="14" class="section-title-icon" />
            <span>{{ t('workspace.workflowSpace.user_fast_access_workflows') }}</span>
          </span>
          <IconButton
            :text="t('workspace.workflowSpace.add_new_workflow')"
            size="small"
            @click="add"
          >
            <template #icon><Plus :size="14" /></template>
          </IconButton>
        </div>

        <a-skeleton v-if="loading" active :paragraph="{ rows: 3 }" :title="false" class="sidebar-skeleton" />

        <div v-else class="fast-access-list custom-scrollbar">
          <div
            v-for="workflow in userFastAccessWorkflows"
            :key="workflow.wid"
            class="fast-access-item"
            :class="{ active: activeSection === String(workflow.wid) }"
          >
            <router-link
              :to="{ name: 'WorkflowUse', params: { workflowId: workflow.wid } }"
              class="fast-access-link"
              :title="workflow.title"
            >
              <span class="fast-access-title">{{ workflow.title }}</span>
            </router-link>

            <a-dropdown placement="bottomRight" :trigger="['click']">
              <div class="fast-access-more">
                <IconButton :text="t('common.action')" size="small">
                  <template #icon><More :size="14" /></template>
                </IconButton>
              </div>
              <template #overlay>
                <a-menu>
                  <a-menu-item key="delete" @click="deleteWorkflowFromFastAccess(workflow.wid)">
                    <a-typography-text type="danger">
                      <Delete :size="14" />
                      {{ t('workspace.workflowSpace.delete_from_fast_access') }}
                    </a-typography-text>
                  </a-menu-item>
                </a-menu>
              </template>
            </a-dropdown>
          </div>

          <button
            type="button"
            class="fast-access-add-btn vv-pressable"
            @click="add"
          >
            <Plus :size="14" />
            <span>{{ t('workspace.workflowSpace.add_new_workflow') }}</span>
          </button>
        </div>
      </div>

      <div class="sidebar-footer">
        <IconButton
          class="sidebar-collapse-btn"
          size="small"
          :aria-pressed="collapsed"
          :text="t(collapsed ? 'workspace.taskAgentSpace.expand_sidebar' : 'workspace.taskAgentSpace.collapse_sidebar')"
          @click="toggleSidebar"
        >
          <template #icon>
            <ExpandRight v-if="collapsed" :size="16" />
            <ExpandLeft v-else :size="16" />
          </template>
        </IconButton>
      </div>
    </aside>

    <main class="workflow-content custom-scrollbar">
      <div class="workflow-content-inner">
        <router-view :key="workflowId"></router-view>
      </div>
    </main>
  </div>
</template>

<style scoped>
.workflow-space {
  display: flex;
  height: calc(100vh - var(--vv-header-height, 56px));
  min-height: 0;
  overflow: hidden;
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
}

.workflow-sidebar {
  display: flex;
  flex-direction: column;
  width: 232px;
  flex: 0 0 232px;
  min-height: 0;
  background: var(--vv-bg-surface);
  border-right: 1px solid var(--vv-border);
  transition: width 180ms var(--ease-out), flex-basis 180ms var(--ease-out);
}

.workflow-navigation {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 12px 10px 8px;
}

.workflow-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 36px;
  padding: 0 10px;
  border-radius: var(--vv-radius-sm);
  color: var(--vv-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  overflow: hidden;
}

.nav-icon {
  flex-shrink: 0;
  color: var(--vv-text-tertiary);
  transition: color 150ms var(--ease-out);
}

.nav-label {
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (hover: hover) and (pointer: fine) {
  .workflow-nav-item:hover:not(.active) {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
  }

  .workflow-nav-item:hover:not(.active) .nav-icon {
    color: var(--vv-text-secondary);
  }
}

.workflow-nav-item.active {
  background: var(--vv-accent-soft);
  color: var(--vv-text);
}

.workflow-nav-item.active .nav-icon {
  color: var(--vv-accent);
}

.sidebar-divider {
  height: 1px;
  margin: 6px 12px;
  background: var(--vv-border-subtle);
  flex-shrink: 0;
}

.fast-access-section {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 4px 10px 8px;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 6px 8px;
  flex-shrink: 0;
}

.section-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--vv-text-tertiary);
  min-width: 0;
}

.section-title span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.section-title-icon {
  flex-shrink: 0;
  color: var(--vv-text-tertiary);
}

.sidebar-skeleton {
  padding: 6px;
}

.fast-access-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.fast-access-item {
  position: relative;
  display: flex;
  align-items: center;
  height: 34px;
  border-radius: var(--vv-radius-sm);
  transition: background-color 150ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .fast-access-item:hover {
    background: var(--vv-bg-hover);
  }
}

.fast-access-item.active {
  background: var(--vv-accent-soft);
}

.fast-access-link {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  height: 100%;
  padding: 0 8px 0 10px;
  color: var(--vv-text-secondary);
  font-size: 13px;
  text-decoration: none;
}

.fast-access-item.active .fast-access-link {
  color: var(--vv-accent-strong);
  font-weight: 500;
}

.fast-access-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fast-access-more {
  flex-shrink: 0;
  padding-right: 4px;
  opacity: 0;
  transition: opacity 150ms var(--ease-out);
}

.fast-access-item:hover .fast-access-more,
.fast-access-item:focus-within .fast-access-more {
  opacity: 1;
}

.fast-access-add-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  height: 34px;
  margin-top: 4px;
  padding: 0 10px;
  border: 1px dashed var(--vv-border-strong);
  border-radius: var(--vv-radius-sm);
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .fast-access-add-btn:hover {
    border-color: var(--vv-accent);
    color: var(--vv-accent);
    background: var(--vv-accent-soft);
  }
}

.sidebar-footer {
  margin-top: auto;
  padding: 10px 12px;
  border-top: 1px solid var(--vv-border-subtle);
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.sidebar-collapsed .workflow-sidebar {
  width: 56px;
  flex-basis: 56px;
}

.sidebar-collapsed .workflow-navigation {
  padding: 12px 8px 8px;
}

.sidebar-collapsed .workflow-nav-item {
  justify-content: center;
  padding: 0;
}

.sidebar-collapsed .nav-label {
  display: none;
}

.sidebar-collapsed .sidebar-divider {
  display: none;
}

.sidebar-collapsed .sidebar-footer {
  justify-content: center;
  padding: 10px 0;
}

.workflow-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  background: var(--vv-bg-canvas);
}

.workflow-content-inner {
  max-width: 1320px;
  margin: 0 auto;
  padding: 24px 28px 40px;
  min-height: 100%;
}

@media (max-width: 760px) {
  .workflow-sidebar {
    width: 56px;
    flex-basis: 56px;
  }

  .workflow-navigation {
    padding: 12px 8px 8px;
  }

  .workflow-nav-item {
    justify-content: center;
    padding: 0;
  }

  .nav-label,
  .fast-access-section,
  .sidebar-divider {
    display: none;
  }

  .workflow-content-inner {
    padding: 16px 16px 32px;
  }
}
</style>
