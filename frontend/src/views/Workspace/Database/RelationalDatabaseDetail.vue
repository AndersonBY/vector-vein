<script setup>
import IconButton from '@/components/IconButton.vue'
import { ref, reactive, onBeforeMount, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { message } from 'ant-design-vue'
import {
  Edit,
  DatabaseSetting,
  FileCabinet,
  LoadingFour,
  Delete,
  Upload,
} from '@/icons'
import SQLInteract from '@/components/workspace/database/SQLInteract.vue'
import { formatTime } from '@/utils/util'
import { statusColorMap } from '@/utils/common'
import { relationalDatabaseAPI, relationalDatabaseTableAPI } from '@/api/database'

const { t } = useI18n()
const loading = ref(true)
const activeKey = ref('table')
const route = useRoute()
const router = useRouter()
const databaseId = route.params.databaseId
const databaseInfo = ref({})

const databaseTables = reactive({
  columns: [
    {
      name: t('workspace.databaseDetail.table_name'),
      dataIndex: 'name',
      key: 'name',
    },
    {
      title: t('workspace.databaseDetail.table_status'),
      key: 'status',
      dataIndex: 'status',
      width: '120px',
    },
    {
      title: t('workspace.databaseDetail.table_current_rows'),
      key: 'current_rows',
      dataIndex: 'current_rows',
      width: '130px',
      align: 'right',
    },
    {
      title: t('common.create_time'),
      key: 'create_time',
      dataIndex: 'create_time',
      sorter: true,
      sortDirections: ['descend', 'ascend'],
      width: '170px',
    },
    {
      title: t('common.action'),
      key: 'action',
      width: '88px',
      align: 'right',
    }
  ],
  data: [],
  loading: false,
  current: 1,
  pageSize: 10,
  total: 0,
  pagination: computed(() => ({
    total: databaseTables.total,
    current: databaseTables.current,
    pageSize: databaseTables.pageSize,
    hideOnSinglePage: true,
  })),
  handleTableChange: (page, filters, sorter) => {
    databaseTables.load({
      page_size: page.pageSize,
      page: page.current,
      sort_field: sorter.field,
      sort_order: sorter.order,
    })
  },
  hoverRowTid: null,
  customRow: (record) => {
    return {
      style: { cursor: record.status == 'VA' ? 'pointer' : 'not-allowed' },
      onClick: async (event) => {
        if (record.status != 'VA') return
        if (event.target.classList.contains('ant-table-cell') || event.target.classList.contains('table-name')) {
          await router.push({ name: 'RelationalDatabaseTableDetail', params: { databaseId, tableId: record.tid } })
        }
      },
      onMouseenter: () => { databaseTables.hoverRowTid = record.tid },
      onMouseleave: () => { databaseTables.hoverRowTid = null }
    }
  },
  load: async (params) => {
    databaseTables.loading = true
    const res = await relationalDatabaseTableAPI('list', {
      rid: databaseId,
      ...params,
    })
    if (res.status == 200) {
      databaseTables.data = res.data.tables.map(item => {
        item.create_time = formatTime(item.create_time)
        item.key = item.tid
        return item
      })
    } else {
      message.error(res.msg)
    }
    databaseTables.total = res.data.total
    databaseTables.pageSize = res.data.page_size
    databaseTables.current = res.data.page
    databaseTables.loading = false
  }
})

const getDatabase = async () => {
  databaseTables.load({})
  const getDatabaseResponse = await relationalDatabaseAPI('get', { rid: databaseId })
  if (getDatabaseResponse.status == 200) {
    databaseInfo.value = getDatabaseResponse.data
    loading.value = false
  } else {
    message.error(getDatabaseResponse.msg)
  }
}

onBeforeMount(async () => {
  await getDatabase()
})

const deleteTable = async (tid) => {
  const response = await relationalDatabaseTableAPI('delete', { tid })
  if (response.status === 200) {
    message.success(t('workspace.databaseDetail.delete_success'))
  } else {
    message.error(t('workspace.databaseDetail.delete_failed'))
  }
  await databaseTables.load({})
}

const infoEditorModal = reactive({
  open: false,
  form: {
    name: databaseInfo.value.name,
  },
  show: () => {
    infoEditorModal.open = true
    infoEditorModal.form.name = databaseInfo.value.name
  },
  ok: async () => {
    const response = await relationalDatabaseAPI('update', {
      rid: databaseId,
      ...infoEditorModal.form,
    })
    if (response.status == 200) {
      message.success(t('common.save_success'))
      databaseInfo.value.name = infoEditorModal.form.name
      infoEditorModal.open = false
    } else {
      message.error(response.msg)
    }
  },
})
</script>

<template>
  <div class="rdb-detail-page">
    <div class="rdb-detail-inner">
      <a-breadcrumb class="rdb-breadcrumb">
        <a-breadcrumb-item>
          <router-link :to="{ name: 'DataSpaceMain', query: { tab: 'relational-database' } }" class="crumb-link">
            <FileCabinet :size="14" />
            <span>{{ t('components.layout.basicHeader.data_space') }}</span>
          </router-link>
        </a-breadcrumb-item>
        <a-breadcrumb-item>
          <span class="crumb-current">
            <DatabaseSetting :size="14" />
            <span>{{ databaseInfo.name }}</span>
          </span>
        </a-breadcrumb-item>
      </a-breadcrumb>

      <header class="rdb-header">
        <div class="rdb-header-left">
          <h1 class="rdb-title">{{ databaseInfo.name }}</h1>
          <div class="rdb-tab-switcher" role="tablist">
            <button
              type="button"
              role="tab"
              :aria-selected="activeKey === 'table'"
              :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'table' }]"
              @click="activeKey = 'table'"
            >
              {{ t('workspace.databaseDetail.table') }}
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="activeKey === 'run-sql'"
              :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'run-sql' }]"
              @click="activeKey = 'run-sql'"
            >
              {{ t('workspace.databaseDetail.run_sql') }}
            </button>
          </div>
        </div>

        <div class="rdb-header-actions">
          <IconButton :text="t('workspace.databaseDetail.modify_database_info')" type="default" @click="infoEditorModal.show">
            <template #icon><Edit :size="15" /></template>
          </IconButton>
          <IconButton
            :text="t('workspace.databaseDetail.add_object')"
            type="default"
            @click="router.push({ name: 'RelationalDatabaseTableCreate', params: { databaseId } })"
          >
            <template #icon><Upload :size="15" /></template>
          </IconButton>
        </div>
      </header>

      <a-skeleton v-if="loading" active :paragraph="{ rows: 5 }" />

      <div v-else class="vv-surface-card rdb-content-surface">
        <a-table
          v-if="activeKey === 'table'"
          :loading="databaseTables.loading"
          :customRow="databaseTables.customRow"
          :columns="databaseTables.columns"
          :data-source="databaseTables.data"
          :pagination="databaseTables.pagination"
          @change="databaseTables.handleTableChange"
        >
          <template #headerCell="{ column }">
            <template v-if="column.key === 'name'">
              {{ t('workspace.databaseDetail.table_name') }}
            </template>
          </template>
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'name'">
              <a-typography-text v-if="record.status == 'PR'" disabled class="table-name">
                {{ record.name }}
                <LoadingFour :spin="true" />
              </a-typography-text>
              <a-typography-text v-else strong class="table-name">
                {{ record.name }}
              </a-typography-text>
            </template>
            <template v-else-if="column.key === 'status'">
              <a-tag :color="statusColorMap[record.status]" :bordered="false" class="status-tag">
                {{ t(`status.${record.status}`) }}
              </a-tag>
            </template>
            <template v-else-if="column.key === 'current_rows'">
              <span class="vv-tabular rows-cell">{{ record.current_rows ?? 0 }}</span>
            </template>
            <template v-else-if="column.key === 'create_time'">
              <span class="vv-tabular time-cell">{{ record.create_time }}</span>
            </template>
            <template v-else-if="column.key === 'action'">
              <div v-if="record.status != 'PR'" @click.stop>
                <a-popconfirm
                  ok-type="default"
                  placement="leftTop"
                  :title="t('workspace.databaseDetail.delete_confirm')"
                  @confirm="deleteTable(record.tid)"
                >
                  <IconButton :text="t('common.delete')" type="text" size="small" danger>
                    <template #icon><Delete :size="15" /></template>
                  </IconButton>
                </a-popconfirm>
              </div>
            </template>
          </template>
        </a-table>

        <div v-else class="sql-panel">
          <SQLInteract :database-id="databaseId" />
        </div>
      </div>

      <a-modal
        ok-type="default"
        :title="t('workspace.databaseDetail.modify_database_info')"
        @ok="infoEditorModal.ok"
        :confirm-loading="infoEditorModal.createLoading"
        v-model:open="infoEditorModal.open"
      >
        <a-form :model="databaseInfo" layout="vertical" class="modal-form">
          <a-form-item :label="t('workspace.dataSpace.database_name')" name="name" :rules="[{ required: true }]">
            <a-input v-model:value="infoEditorModal.form.name" @press-enter="infoEditorModal.ok" />
          </a-form-item>
        </a-form>
      </a-modal>
    </div>
  </div>
</template>

<style scoped>
.rdb-detail-page {
  min-height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
  padding: 20px 28px 40px;
}

.rdb-detail-inner {
  max-width: 1240px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.rdb-breadcrumb {
  font-size: 13px;
}

.crumb-link,
.crumb-current {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.rdb-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--vv-border);
}

.rdb-header-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  min-width: 0;
}

.rdb-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--vv-text);
}

.rdb-tab-switcher {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
}

.tab-pill {
  height: 28px;
  padding: 0 12px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .tab-pill:hover:not(.is-active) {
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.tab-pill.is-active {
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  box-shadow: var(--vv-shadow-xs);
}

.rdb-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rdb-content-surface {
  overflow: hidden;
}

.sql-panel {
  padding: 20px;
}

.table-name {
  font-size: 14px;
}

.status-tag {
  margin: 0;
  border-radius: var(--vv-radius-pill);
}

.rows-cell {
  font-weight: 500;
  color: var(--vv-text);
}

.time-cell {
  font-size: 13px;
  color: var(--vv-text-secondary);
}

.modal-form {
  margin-top: 8px;
}

@media (max-width: 760px) {
  .rdb-detail-page {
    padding: 16px 14px 32px;
  }
}
</style>
