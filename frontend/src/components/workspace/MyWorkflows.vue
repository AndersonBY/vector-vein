<script setup>
import { onBeforeMount, ref, reactive, computed, nextTick, watch, h } from "vue"
import { useI18n } from 'vue-i18n'
import { useRouter } from "vue-router"
import { Modal, message, TypographyTitle } from 'ant-design-vue'
import {
  WholeSiteAccelerator,
  TagOne,
  Time,
  Control,
  Plus,
  Star,
  Copy,
  Delete,
  ListOne,
  ViewGridCard,
} from '@/icons'
import { storeToRefs } from 'pinia'
import { useUserSettingsStore } from '@/stores/userSettings'
import { useUserWorkflowsStore } from "@/stores/userWorkflows"
import WorkflowRunRecordsDrawer from "@/components/workspace/WorkflowRunRecordsDrawer.vue"
import InputSearch from "@/components/InputSearch.vue"
import WorkflowCard from '@/components/workspace/WorkflowCard.vue'
import WorkspaceEmptyState from '@/components/workspace/WorkspaceEmptyState.vue'
import { formatTime } from '@/utils/util'
import { workflowAPI, workflowTagAPI } from "@/api/workflow"

const tabKey = defineModel()

const { t } = useI18n()
const loading = ref(true)
const router = useRouter()
const userSettingsStore = useUserSettingsStore()
const { language, workflowDisplayPreference } = storeToRefs(userSettingsStore)
const userWorkflowsStore = useUserWorkflowsStore()
const { userWorkflows, userWorkflowsTotal } = storeToRefs(userWorkflowsStore)
const tags = ref([])

onBeforeMount(async () => {
  const searchText = router.currentRoute.value.query.search_text
  let searchTextQuery = {}
  if (searchText) {
    searchTextQuery = { search_text: searchText }
    workflowRecords.searchText = searchText
  }
  const [, tagsResponse] = await Promise.all([
    workflowRecords.load({ page_size: workflowRecords.pageSize, ...searchTextQuery }),
    workflowTagAPI('list', {}),
  ])
  if (tagsResponse.status == 200) {
    tags.value = tagsResponse.data
  }
  loading.value = false
})

const workflowRecords = reactive({
  columns: [{
    name: t('workspace.workflowSpaceMain.workflow_title'),
    dataIndex: 'title',
    key: 'title',
  }, {
    title: t('workspace.workflowSpaceMain.tags'),
    key: 'tags',
    dataIndex: 'tags',
    filters: computed(() => tags.value.map(tag => ({ text: tag.title, value: tag.tid }))),
    width: '280px',
  }, {
    title: t('workspace.workflowSpaceMain.update_time'),
    key: 'update_time',
    dataIndex: 'update_time',
    sorter: true,
    sortDirections: ['descend', 'ascend'],
    width: '170px',
  }, {
    title: t('common.action'),
    key: 'action',
    width: '116px',
  }],
  data: userWorkflows.value,
  loading: false,
  current: 1,
  pageSize: workflowDisplayPreference.value == 'card' ? 16 : 10,
  total: userWorkflowsTotal.value,
  pagination: computed(() => ({
    total: workflowRecords.total,
    current: workflowRecords.current,
    pageSize: workflowRecords.pageSize,
    hideOnSinglePage: true,
  })),
  selectTag: 'all',
  selectTagChange: async (tagId) => {
    workflowRecords.selectTag = tagId
    const queryParams = {
      page_size: workflowRecords.pageSize,
      page: 1,
      search_text: workflowRecords.searchText || undefined,
      ...(tagId !== 'all' ? { tags: [tagId] } : {}),
    }
    await workflowRecords.load(queryParams)
  },
  searching: false,
  searchText: '',
  hoverRowWid: null,
  customRow: (record) => {
    return {
      style: { cursor: 'pointer' },
      onClick: async (event) => {
        if (event.target.classList.contains('ant-table-cell') || event.target.classList.contains('workflow-title')) {
          await nextTick(async () => {
            await router.push({ name: 'WorkflowUse', params: { workflowId: record.wid } })
          })
        }
      },
      onMouseenter: () => { workflowRecords.hoverRowWid = record.wid },
      onMouseleave: () => { workflowRecords.hoverRowWid = null }
    }
  },
  searchWorkflows: async () => {
    workflowRecords.searching = true
    await workflowRecords.load({
      page_size: workflowRecords.pageSize,
      search_text: workflowRecords.searchText,
      ...(workflowRecords.selectTag !== 'all' ? { tags: [workflowRecords.selectTag] } : {}),
    })
    workflowRecords.searching = false
    await router.push({ query: { ...router.currentRoute.value.query, search_text: workflowRecords.searchText } })
  },
  clearSearch: async () => {
    workflowRecords.searching = true
    workflowRecords.searchText = ''
    await workflowRecords.load({
      page_size: workflowRecords.pageSize,
      ...(workflowRecords.selectTag !== 'all' ? { tags: [workflowRecords.selectTag] } : {}),
    })
    workflowRecords.searching = false
    await router.push({ query: { ...router.currentRoute.value.query, search_text: undefined } })
  },
  handleTableChange: (page, filters, sorter) => {
    const activeTags = filters.tags?.length
      ? filters.tags
      : (workflowRecords.selectTag !== 'all' ? [workflowRecords.selectTag] : undefined)
    workflowRecords.load({
      page_size: page.pageSize,
      page: page.current,
      sort_field: sorter.field,
      sort_order: sorter.order,
      tags: activeTags,
      search_text: workflowRecords.searchText,
    })
  },
  handleCardViewChange: (page) => {
    workflowRecords.load({
      page_size: workflowRecords.pageSize,
      page,
      search_text: workflowRecords.searchText,
      ...(workflowRecords.selectTag !== 'all' ? { tags: [workflowRecords.selectTag] } : {}),
    })
  },
  load: async (params) => {
    workflowRecords.loading = true
    const res = await workflowAPI('list', params)
    if (res.status == 200) {
      workflowRecords.data = res.data.workflows.map(item => {
        item.create_time = formatTime(item.create_time)
        item.update_time = formatTime(item.update_time)
        item.key = item.wid
        return item
      })
    } else {
      message.error(res.msg)
    }
    workflowRecords.total = res.data.total
    workflowRecords.pageSize = res.data.page_size
    workflowRecords.current = res.data.page
    workflowRecords.loading = false
  }
})

watch(() => workflowDisplayPreference.value, () => {
  const tagParam = workflowRecords.selectTag !== 'all' ? { tags: [workflowRecords.selectTag] } : {}
  if (workflowDisplayPreference.value == 'card') {
    workflowRecords.pageSize = 16
    workflowRecords.load({ page_size: 16, search_text: workflowRecords.searchText || undefined, ...tagParam })
  } else {
    workflowRecords.pageSize = 10
    workflowRecords.load({ page_size: 10, search_text: workflowRecords.searchText || undefined, ...tagParam })
  }
  userSettingsStore.setWorkflowDisplayPreference(workflowDisplayPreference.value)
})

const deleteWorkflow = async (wid) => {
  Modal.confirm({
    title: h(
      TypographyTitle,
      { type: 'danger', level: 4, style: { marginBottom: 0 } },
      () => t('workspace.workflowSpace.delete_confirm')
    ),
    okText: t('common.yes'),
    okType: 'danger',
    cancelText: t('common.no'),
    maskClosable: true,
    async onOk() {
      const response = await workflowAPI('delete', { wid })
      if (response.status == 200) {
        message.success(t('workspace.workflowSpace.move_to_trash_success'))
        userWorkflowsStore.deleteUserWorkflow(wid)
        workflowRecords.load({
          page_size: workflowRecords.pageSize,
          search_text: workflowRecords.searchText || undefined,
          ...(workflowRecords.selectTag !== 'all' ? { tags: [workflowRecords.selectTag] } : {}),
        })
      } else {
        message.error(t('workspace.workflowSpace.move_to_trash_failed'))
      }
    },
    onCancel() {
    },
  })
}

const addWorkflowToFastAccess = async (wid) => {
  const response = await workflowAPI('add_to_fast_access', { wid })
  if (response.status == 200) {
    message.success(t('workspace.workflowSpace.add_to_fast_access_success'))
    await userWorkflowsStore.refreshWorkflows()
    workflowRecords.data = workflowRecords.data.map(item => {
      if (item.wid == wid) {
        item.is_fast_access = true
      }
      return item
    })
  } else {
    message.error(t('workspace.workflowSpace.add_to_fast_access_failed'))
  }
}

const deleteWorkflowFromFastAccess = async (wid) => {
  const response = await workflowAPI('delete_from_fast_access', { wid })
  if (response.status == 200) {
    message.success(t('workspace.workflowSpace.delete_from_fast_access_success'))
    await userWorkflowsStore.refreshWorkflows()
    workflowRecords.data = workflowRecords.data.map(item => {
      if (item.wid == wid) {
        item.is_fast_access = false
      }
      return item
    })
  } else {
    message.error(t('workspace.workflowSpace.delete_from_fast_access_failed'))
  }
}

const toggleFastAccess = async (workflow) => {
  if (workflow.is_fast_access) {
    await deleteWorkflowFromFastAccess(workflow.wid)
  } else {
    await addWorkflowToFastAccess(workflow.wid)
  }
}

const add = async () => {
  loading.value = true
  const response = await workflowAPI('create', {
    title: t('workspace.workflowSpace.new_workflow'),
    language: language.value,
  })
  if (response.status != 200) {
    message.error(response.msg)
    loading.value = false
    return
  }
  const workflow = response.data
  await userWorkflowsStore.refreshWorkflows()
  nextTick(async () => {
    await router.push({ name: 'WorkflowEditor', params: { workflowId: workflow.wid } })
  })
}

const clone = async (workflowWid) => {
  loading.value = true
  const record = workflowRecords.data.find(item => item.wid == workflowWid)
  if (record) record.loading = true
  const getWorkflowResponse = await workflowAPI('get', { wid: workflowWid })
  if (getWorkflowResponse.status != 200) {
    message.error(t('workspace.workflowSpace.clone_failed'))
    if (record) record.loading = false
    loading.value = false
    return
  }
  const createResponse = await workflowAPI('create', {
    ...getWorkflowResponse.data,
    title: getWorkflowResponse.data.title + ' ' + t('workspace.workflowSpace.clone_workflow'),
  })
  if (record) record.loading = false
  if (createResponse.status != 200) {
    message.error(createResponse.data?.msg || createResponse.msg)
    loading.value = false
    return
  }
  const workflow = createResponse.data
  await userWorkflowsStore.refreshWorkflows()
  nextTick(async () => {
    await router.push({ name: 'WorkflowUse', params: { workflowId: workflow.wid } })
  })
}

const openRecord = async (record) => {
  await router.push({ name: 'WorkflowUse', params: { workflowId: record.wid }, query: { rid: record.rid } })
}

const navigateToOfficialWorkflowTemplates = async () => {
  tabKey.value = 'official-workflow-templates'
}
</script>

<template>
  <div class="my-workflows">
    <div class="workflows-toolbar">
      <div class="toolbar-left">
        <InputSearch
          v-model="workflowRecords.searchText"
          @search="workflowRecords.searchWorkflows"
          @clear-search="workflowRecords.clearSearch"
        />
      </div>

      <div class="toolbar-right">
        <a-segmented
          size="middle"
          v-model:value="workflowDisplayPreference"
          :options="[{ value: 'card' }, { value: 'list' }]"
        >
          <template #label="{ value }">
            <template v-if="value == 'card'">
              <a-tooltip :title="t('common.card_view')">
                <ViewGridCard :size="15" />
              </a-tooltip>
            </template>
            <template v-else>
              <a-tooltip :title="t('common.table_view')">
                <ListOne :size="15" />
              </a-tooltip>
            </template>
          </template>
        </a-segmented>

        <WorkflowRunRecordsDrawer
          buttonType="default"
          openType="simple"
          :showWorkflowTitle="true"
          @open-record="openRecord"
        />

        <a-button type="primary" @click="add">
          <Plus :size="15" />
          <span>{{ t('workspace.workflowSpaceMain.create_workflow') }}</span>
        </a-button>
      </div>
    </div>

    <div v-if="tags.length > 0" class="tag-filter-bar" role="group" :aria-label="t('workspace.workflowSpaceMain.tags_filter')">
      <button
        type="button"
        class="tag-filter-pill vv-pressable"
        :class="{ 'is-active': workflowRecords.selectTag === 'all' }"
        @click="workflowRecords.selectTagChange('all')"
      >
        {{ t('common.all_tags') }}
      </button>
      <button
        v-for="tag in tags"
        :key="tag.tid"
        type="button"
        class="tag-filter-pill vv-pressable"
        :class="{ 'is-active': workflowRecords.selectTag === tag.tid }"
        @click="workflowRecords.selectTagChange(tag.tid)"
      >
        {{ tag.title }}
      </button>
    </div>

    <div v-if="workflowDisplayPreference == 'card'" class="workflows-grid-section">
      <a-spin :spinning="loading || workflowRecords.loading">
        <div v-if="workflowRecords.data.length > 0" class="workflows-grid">
          <router-link
            v-for="record in workflowRecords.data"
            :key="record.wid"
            :to="{ name: 'WorkflowUse', params: { workflowId: record.wid } }"
            class="workflow-card-link"
          >
            <WorkflowCard
              :title="record.title"
              :tags="record.tags"
              :images="record.images"
              :brief="record.brief"
              :author="false"
              :datetime="record.update_time"
              :forks="false"
              :extra="true"
              :loading="record.loading"
              :starred="record.is_fast_access"
              @star="toggleFastAccess(record)"
              @clone="clone(record.wid)"
              @delete="deleteWorkflow(record.wid)"
            />
          </router-link>
        </div>

        <div v-else-if="!loading && !workflowRecords.loading" class="vv-surface-card empty-card">
          <WorkspaceEmptyState
            :title="t('components.workspace.myWorkflows.no_workflows_1')"
            :description="t('components.workspace.myWorkflows.no_workflows_2')"
          >
            <a-typography-link @click="navigateToOfficialWorkflowTemplates">
              {{ t('workspace.workflowSpaceMain.official_workflow_template') }}
            </a-typography-link>
          </WorkspaceEmptyState>
        </div>

        <div v-if="workflowRecords.total > workflowRecords.pageSize" class="pagination-row">
          <a-pagination
            v-model:current="workflowRecords.current"
            v-model:pageSize="workflowRecords.pageSize"
            :total="workflowRecords.total"
            show-less-items
            @change="workflowRecords.handleCardViewChange"
          />
        </div>
      </a-spin>
    </div>

    <div v-else class="vv-surface-card table-shell">
      <a-table
        :loading="loading || workflowRecords.loading"
        :columns="workflowRecords.columns"
        :customRow="workflowRecords.customRow"
        :data-source="workflowRecords.data"
        :pagination="workflowRecords.pagination"
        @change="workflowRecords.handleTableChange"
      >
        <template #headerCell="{ column }">
          <span v-if="column.key === 'title'" class="table-col-header">
            <WholeSiteAccelerator :size="14" />
            <span>{{ t('workspace.workflowSpaceMain.workflow_title') }}</span>
          </span>
          <span v-else-if="column.key === 'tags'" class="table-col-header">
            <TagOne :size="14" />
            <span>{{ t('workspace.workflowSpaceMain.tags') }}</span>
          </span>
          <span v-else-if="column.key === 'update_time'" class="table-col-header">
            <Time :size="14" />
            <span>{{ t('workspace.workflowSpaceMain.update_time') }}</span>
          </span>
          <span v-else-if="column.key === 'action'" class="table-col-header">
            <Control :size="14" />
            <span>{{ t('common.action') }}</span>
          </span>
        </template>

        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'title'">
            <div class="title-cell">
              <a-typography-text class="workflow-title" strong>
                {{ record.title }}
              </a-typography-text>
              <a-tooltip
                v-if="!record.is_fast_access"
                :title="t('workspace.workflowSpace.add_to_fast_access')"
              >
                <button
                  type="button"
                  class="row-star-btn vv-pressable"
                  :class="{ 'is-visible': workflowRecords.hoverRowWid == record.wid }"
                  :aria-label="t('workspace.workflowSpace.add_to_fast_access')"
                  @click.stop="addWorkflowToFastAccess(record.wid)"
                >
                  <Star :size="14" />
                </button>
              </a-tooltip>
              <a-tooltip
                v-else
                :title="t('workspace.workflowSpace.delete_from_fast_access')"
              >
                <button
                  type="button"
                  class="row-star-btn is-starred is-visible vv-pressable"
                  :aria-label="t('workspace.workflowSpace.delete_from_fast_access')"
                  @click.stop="deleteWorkflowFromFastAccess(record.wid)"
                >
                  <Star theme="filled" :size="14" />
                </button>
              </a-tooltip>
            </div>
          </template>

          <template v-else-if="column.key === 'tags'">
            <a-space wrap :size="6">
              <a-tag
                v-for="tag in record.tags"
                :key="tag.tid"
                :color="tag.color"
                :bordered="false"
                class="table-tag-chip"
              >
                {{ tag.title }}
              </a-tag>
            </a-space>
          </template>

          <template v-else-if="column.key === 'update_time'">
            <span class="vv-tabular time-cell">{{ record.update_time }}</span>
          </template>

          <template v-else-if="column.key === 'action'">
            <div class="action-container" @click.stop>
              <a-tooltip :title="t('workspace.workflowSpace.clone_workflow')">
                <a-button type="text" size="small" @click.prevent="clone(record.wid)">
                  <template #icon><Copy :size="15" /></template>
                </a-button>
              </a-tooltip>

              <a-tooltip :title="t('common.delete')">
                <a-button type="text" size="small" danger @click="deleteWorkflow(record.wid)">
                  <template #icon><Delete :size="15" /></template>
                </a-button>
              </a-tooltip>
            </div>
          </template>
        </template>

        <template #emptyText>
          <WorkspaceEmptyState
            :title="t('components.workspace.myWorkflows.no_workflows_1')"
            :description="t('components.workspace.myWorkflows.no_workflows_2')"
          >
            <router-link :to="{ name: 'WorkflowSpaceMain', query: { tab: 'official-workflow-templates' } }">
              {{ t('workspace.workflowSpaceMain.official_workflow_template') }}
            </router-link>
          </WorkspaceEmptyState>
        </template>
      </a-table>
    </div>
  </div>
</template>

<style scoped>
.my-workflows {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.workflows-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1 1 240px;
  min-width: 0;
}

.toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.tag-filter-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.tag-filter-pill {
  height: 28px;
  padding: 0 11px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-surface);
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .tag-filter-pill:hover:not(.is-active) {
    border-color: var(--vv-border-strong);
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.tag-filter-pill.is-active {
  border-color: var(--vv-accent);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.workflows-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.workflow-card-link {
  display: block;
  height: 100%;
  text-decoration: none;
  color: inherit;
}

.empty-card {
  padding: 20px;
}

.pagination-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 20px;
}

.table-shell {
  overflow: hidden;
}

.table-col-header {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--vv-text-secondary);
}

.title-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.row-star-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: none;
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text-tertiary);
  cursor: pointer;
  opacity: 0;
  transition: opacity 140ms var(--ease-out), color 140ms var(--ease-out), background-color 140ms var(--ease-out);
}

.row-star-btn.is-visible,
.row-star-btn:focus-visible {
  opacity: 1;
}

.row-star-btn.is-starred {
  color: var(--vv-warning);
}

@media (hover: hover) and (pointer: fine) {
  .row-star-btn:hover {
    background: var(--vv-bg-hover);
    color: var(--vv-warning);
  }
}

.table-tag-chip {
  margin: 0;
  font-size: 11.5px;
}

.time-cell {
  font-size: 13px;
  color: var(--vv-text-secondary);
}

.action-container {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
</style>
