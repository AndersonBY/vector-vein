<script setup>
import { onBeforeMount, reactive } from 'vue'
import { useI18n } from 'vue-i18n'
import { message, Modal } from 'ant-design-vue'
import { Undo, Delete } from '@/icons'
import { workflowAPI } from '@/api/workflow'
import { useUserWorkflowsStore } from '@/stores/userWorkflows'
import { formatTime } from '@/utils/util'
import WorkspacePageHero from '@/components/workspace/WorkspacePageHero.vue'
import WorkspaceEmptyState from '@/components/workspace/WorkspaceEmptyState.vue'

const { t } = useI18n()
const userWorkflowsStore = useUserWorkflowsStore()

const trash = reactive({
  data: [],
  loading: false,
  page: 1,
  pageSize: 10,
  total: 0,
})

const loadTrash = async (page = trash.page, pageSize = trash.pageSize) => {
  trash.loading = true
  const response = await workflowAPI('trash_list', { page, page_size: pageSize })
  if (response.status === 200) {
    trash.data = (response.data.workflows || []).map((workflow) => ({
      ...workflow,
      key: workflow.wid,
      update_time_display: workflow.update_time ? formatTime(workflow.update_time) : '-',
    }))
    trash.page = response.data.page
    trash.pageSize = response.data.page_size
    trash.total = response.data.total
  } else {
    message.error(response.msg || t('workspace.workflowSpace.trash_load_failed'))
  }
  trash.loading = false
}

onBeforeMount(async () => {
  await loadTrash()
})

const restoreWorkflow = async (wid) => {
  const response = await workflowAPI('trash_restore', { wid })
  if (response.status === 200) {
    message.success(t('workspace.workflowSpace.restore_success'))
    await Promise.all([loadTrash(), userWorkflowsStore.refreshWorkflows()])
  } else {
    message.error(response.msg || t('workspace.workflowSpace.restore_failed'))
  }
}

const purgeWorkflow = (wid) => {
  Modal.confirm({
    title: t('workspace.workflowSpace.purge_confirm'),
    okText: t('workspace.workflowSpace.delete_permanently'),
    cancelText: t('common.cancel'),
    okType: 'danger',
    async onOk() {
      const response = await workflowAPI('trash_purge', { wid })
      if (response.status === 200) {
        message.success(t('workspace.workflowSpace.purge_success'))
        await loadTrash()
      } else {
        message.error(response.msg || t('workspace.workflowSpace.purge_failed'))
      }
    },
  })
}

const onTableChange = async (pagination) => {
  await loadTrash(pagination.current, pagination.pageSize)
}
</script>

<template>
  <div class="trash-page">
    <WorkspacePageHero
      :title="t('workspace.workflowSpace.trash')"
      :description="t('workspace.workflowSpace.trash_description')"
    />

    <div class="vv-surface-card trash-surface">
      <WorkspaceEmptyState
        v-if="!trash.loading && trash.data.length === 0"
        :title="t('workspace.workflowSpace.trash_empty')"
        :description="t('workspace.workflowSpace.trash_empty_description')"
      />

      <a-table
        v-else
        :data-source="trash.data"
        :loading="trash.loading"
        :pagination="{ total: trash.total, current: trash.page, pageSize: trash.pageSize, hideOnSinglePage: true }"
        @change="onTableChange"
      >
        <a-table-column key="title" :title="t('common.title')">
          <template #default="{ record }">
            <span class="trash-title">{{ record.title }}</span>
          </template>
        </a-table-column>
        <a-table-column key="update_time_display" :title="t('workspace.workflowSpace.deleted_at')" width="200">
          <template #default="{ record }">
            <span class="vv-tabular trash-time">{{ record.update_time_display }}</span>
          </template>
        </a-table-column>
        <a-table-column key="action" :title="t('common.action')" width="230">
          <template #default="{ record }">
            <a-space :size="8">
              <a-button size="small" @click="restoreWorkflow(record.wid)">
                <Undo :size="14" />
                <span>{{ t('workspace.workflowSpace.restore') }}</span>
              </a-button>
              <a-button size="small" danger @click="purgeWorkflow(record.wid)">
                <Delete :size="14" />
                <span>{{ t('workspace.workflowSpace.delete_permanently') }}</span>
              </a-button>
            </a-space>
          </template>
        </a-table-column>
      </a-table>
    </div>
  </div>
</template>

<style scoped>
.trash-page {
  display: flex;
  flex-direction: column;
}

.trash-surface {
  overflow: hidden;
}

.trash-title {
  font-weight: 500;
  color: var(--vv-text);
}

.trash-time {
  font-size: 13px;
  color: var(--vv-text-secondary);
}
</style>
