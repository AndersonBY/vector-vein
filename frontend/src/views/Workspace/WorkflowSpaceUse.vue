<script setup>
import { onBeforeMount, onBeforeUnmount, ref, reactive } from "vue"
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { Modal, message } from 'ant-design-vue'
import { Down, Edit, AlarmClock, Delete, DocDetail } from '@/icons'
import { useUserWorkflowsStore } from "@/stores/userWorkflows"
import ImageCarousel from "@/components/ImageCarousel.vue"
import WorkflowRunRecordsDrawer from "@/components/workspace/WorkflowRunRecordsDrawer.vue"
import AgentInvokeDataEdit from "@/components/workspace/workflowActions/AgentInvokeDataEdit.vue"
import APIAccessButton from "@/components/workspace/APIAccessButton.vue"
import RelatedWorkflowsModal from "@/components/workspace/RelatedWorkflowsModal.vue"
import WorkflowUse from "@/components/workspace/WorkflowUse.vue"
import ModelProviderTag from "@/components/workspace/ModelProviderTag.vue"
import TextOutput from "@/components/TextOutput.vue"
import { formatTime } from "@/utils/util"
import { getUIDesignFromWorkflow, extractModels } from '@/utils/workflow'
import { workflowAPI, workflowRunRecordAPI } from "@/api/workflow"
import { FEATURE_FLAGS, isFeatureEnabled } from '@/config/featureFlags'

const { t } = useI18n()
const loading = ref(true)
const userWorkflowsStore = useUserWorkflowsStore()
const route = useRoute()
const router = useRouter()
const workflowId = route.params.workflowId
const briefModalOpen = ref(false)
const briefModalWidth = ref(window.innerWidth <= 768 ? '90vw' : '60vw')
const inputFields = ref([])
const outputNodes = ref([])
const triggerNodes = ref([])
const llmModels = ref(new Set())

onBeforeMount(async () => {
  const getWorkflowRequest = workflowAPI('get', { wid: workflowId })
  const workflowResponse = await getWorkflowRequest
  if (workflowResponse.status != 200) {
    message.error(t('workspace.workflowSpace.get_workflow_failed'))
    await router.push({ name: 'WorkflowSpaceMain' })
    return
  }
  currentWorkflow.value = workflowResponse.data
  if (currentWorkflow.value.ui_design) {
    inputFields.value = currentWorkflow.value.ui_design.input_fields
    outputNodes.value = currentWorkflow.value.ui_design.output_nodes
    triggerNodes.value = currentWorkflow.value.ui_design.trigger_nodes
  } else {
    const uiDesign = getUIDesignFromWorkflow(currentWorkflow.value)
    const reactiveUIDesign = reactive(uiDesign)
    inputFields.value = reactiveUIDesign.inputFields
    outputNodes.value = reactiveUIDesign.outputNodes
    triggerNodes.value = reactiveUIDesign.triggerNodes
  }

  savedWorkflow.value = currentWorkflow.value
  llmModels.value = extractModels(currentWorkflow.value)
  loading.value = false

  if (route.query.rid) {
    const recordRequest = workflowRunRecordAPI('get', { rid: route.query.rid })
    const recordResponse = await recordRequest
    try {
      setWorkflowRecord(recordResponse.data)
    } catch (error) {
      console.error(error)
      message.error(t('workspace.workflowSpace.get_workflow_record_failed'))
    }
  }
})

onBeforeUnmount(() => {
  clearInterval(checkStatusTimer.value)
})

const currentWorkflow = ref({})
const savedWorkflow = ref({})
const saveTime = ref(0)

const checkStatusTimer = ref(null)
const workflowUseRef = ref()
const scheduleFeatureEnabled = isFeatureEnabled(FEATURE_FLAGS.schedule)

const setWorkflowRecord = (record) => {
  workflowUseRef.value.setWorkflowRecord(record)
}

const deleteWorkflow = async () => {
  Modal.confirm({
    title: t('workspace.workflowSpace.delete_confirm'),
    okText: t('workspace.workflowSpace.move_to_trash'),
    okType: 'danger',
    cancelText: t('common.cancel'),
    maskClosable: true,
    async onOk() {
      const response = await workflowAPI('delete', { wid: currentWorkflow.value.wid })
      if (response.status == 200) {
        message.success(t('workspace.workflowSpace.move_to_trash_success'))
        userWorkflowsStore.deleteUserWorkflow(currentWorkflow.value.wid)
        userWorkflowsStore.deleteUserWorkflow(currentWorkflow.value.wid, true)
        await router.push({ name: 'WorkflowSpaceMain' })
      } else {
        message.error(t('workspace.workflowSpace.move_to_trash_failed'))
      }
    },
    onCancel() {
    },
  })
}

const openEditor = async () => {
  await router.push({ name: 'WorkflowEditor', params: { workflowId } })
}

const openScheduleManager = async () => {
  await router.push({ name: 'WorkflowScheduleManager', query: { wid: workflowId } })
}
</script>

<template>
  <div class="workflow-use-page" v-if="loading">
    <a-skeleton active :paragraph="{ rows: 6 }" />
  </div>

  <div class="workflow-use-page" v-else>
    <header class="workflow-use-header">
      <div class="workflow-use-identity">
        <div class="workflow-title-row">
          <h1 class="workflow-use-title">{{ currentWorkflow.title }}</h1>
          <a-tooltip :title="t('workspace.workflowSpace.version_tip')">
            <span class="version-pill vv-mono">v{{ currentWorkflow.version }}</span>
          </a-tooltip>
        </div>

        <div class="workflow-meta-row">
          <span class="meta-text vv-tabular">
            {{ t('workspace.workflowSpace.update_time', { time: formatTime(currentWorkflow.update_time) }) }}
          </span>
          <span class="meta-dot" aria-hidden="true" />
          <button type="button" class="meta-link-btn" @click="briefModalOpen = true">
            <DocDetail :size="14" />
            <span>{{ t('workspace.workflowSpace.brief') }}</span>
          </button>
          <span class="meta-dot" aria-hidden="true" />
          <RelatedWorkflowsModal :workflowId="workflowId" />
        </div>

        <div v-if="(currentWorkflow.tags && currentWorkflow.tags.length > 0) || llmModels.size > 0" class="workflow-badges-row">
          <div v-if="currentWorkflow.tags && currentWorkflow.tags.length > 0" class="badge-group">
            <span class="badge-label">{{ t('common.tags') }}</span>
            <a-tag
              v-for="(tag, index) in currentWorkflow.tags"
              :key="index"
              :color="tag.color"
              :bordered="false"
              class="meta-tag"
            >
              {{ tag.title }}
            </a-tag>
          </div>

          <div v-if="llmModels.size > 0" class="badge-group">
            <span class="badge-label">{{ t('common.model') }}</span>
            <ModelProviderTag v-for="provider in llmModels" :key="provider" :modelProvider="provider" />
          </div>
        </div>
      </div>

      <div class="workflow-use-actions">
        <WorkflowRunRecordsDrawer :workflowId="workflowId" @open-record="setWorkflowRecord" />

        <a-button @click="openEditor">
          <Edit :size="14" />
          <span>{{ t('workspace.workflowSpace.edit') }}</span>
        </a-button>

        <a-dropdown placement="bottomRight">
          <template #overlay>
            <a-menu>
              <APIAccessButton
                :workflow-data="savedWorkflow"
                appearance-type="menuItem"
                :key="`APIAccessButton-${saveTime}`"
              />
              <AgentInvokeDataEdit
                :workflow-data="savedWorkflow"
                type="menuItem"
                :key="`AgentInvokeDataEdit-${saveTime}`"
              />
              <a-menu-item v-if="scheduleFeatureEnabled" key="schedule" @click="openScheduleManager">
                <AlarmClock :size="14" />
                {{ t('workspace.workflowSpace.manage_schedule') }}
              </a-menu-item>
              <a-menu-divider />
              <a-menu-item key="delete" @click="deleteWorkflow">
                <a-typography-text type="danger">
                  <Delete :size="14" />
                  {{ t('workspace.workflowSpace.move_to_trash') }}
                </a-typography-text>
              </a-menu-item>
            </a-menu>
          </template>
          <a-button>
            <span>{{ t('workspace.workflowSpace.more_actions') }}</span>
            <Down :size="14" />
          </a-button>
        </a-dropdown>
      </div>
    </header>

    <div class="workflow-use-body">
      <WorkflowUse ref="workflowUseRef" :workflow="currentWorkflow" :isTemplate="false" />
    </div>

    <a-modal
      v-model:open="briefModalOpen"
      :title="t('workspace.workflowSpace.brief')"
      :width="briefModalWidth"
      :footer="null"
      class="introduction-modal"
    >
      <ImageCarousel v-if="currentWorkflow.images && currentWorkflow.images.length" :images="currentWorkflow.images" />
      <TextOutput :text="currentWorkflow.brief" :showCopy="false" />
    </a-modal>
  </div>
</template>

<style scoped>
.workflow-use-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-height: calc(100vh - var(--vv-header-height, 56px) - 64px);
}

.workflow-use-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px 24px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--vv-border);
}

.workflow-use-identity {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  flex: 1 1 360px;
}

.workflow-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.workflow-use-title {
  margin: 0;
  font-size: 22px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--vv-text);
  overflow-wrap: anywhere;
}

.version-pill {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border);
  font-size: 11.5px;
  font-weight: 500;
  color: var(--vv-text-secondary);
}

.workflow-meta-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
  color: var(--vv-text-secondary);
}

.meta-text {
  color: var(--vv-text-secondary);
}

.meta-dot {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--vv-border-strong);
}

.meta-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 6px;
  margin: -2px -6px;
  border: none;
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-accent-strong);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .meta-link-btn:hover {
    background: var(--vv-accent-soft);
    color: var(--vv-accent);
  }
}

.workflow-badges-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 18px;
  margin-top: 2px;
}

.badge-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.badge-label {
  font-size: 12px;
  color: var(--vv-text-tertiary);
}

.meta-tag {
  margin: 0;
  font-size: 11.5px;
}

.workflow-use-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
}

.workflow-use-body {
  min-width: 0;
}
</style>
