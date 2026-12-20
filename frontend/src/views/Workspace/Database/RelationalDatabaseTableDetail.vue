<script setup>
import IconButton from '@/components/IconButton.vue'
import { ref, reactive, onBeforeMount, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from "vue-router"
import { message } from 'ant-design-vue'
import {
  DocDetail,
  DatabaseSetting,
  FileCabinet,
  Delete,
  Edit,
  Close,
  Save,
  AddItem,
} from '@/icons'
import UploaderFieldUse from '@/components/workspace/UploaderFieldUse.vue'
import { relationalDatabaseAPI, relationalDatabaseTableAPI, relationalDatabaseTableRecordAPI } from '@/api/database'

const { t } = useI18n()
const loading = ref(true)
const route = useRoute()
const databaseId = route.params.databaseId
const tableId = route.params.tableId

const database = ref({})
const table = ref({})
const tableLoaded = ref(false)

const getDatabase = async () => {
  const res = await relationalDatabaseAPI('get', { rid: databaseId })
  if (res.status == 200) {
    database.value = res.data
  } else {
    message.error(res.msg)
  }
}

const getTable = async (simple = true) => {
  const res = await relationalDatabaseTableAPI('get', { tid: tableId, simple })
  if (res.status == 200) {
    table.value = res.data
    tableRecords.schema = res.data.schema
  } else {
    message.error(res.msg)
  }
}

onBeforeMount(async () => {
  loading.value = true
  await Promise.all([getDatabase(), getTable()])
  loading.value = false
})

const activeKey = ref('sheet')

const tableSchemaColumns = [
  {
    title: t('workspace.databaseTableCreate.column_name'),
    key: 'name',
    dataIndex: 'name',
  },
  {
    title: t('workspace.databaseTableCreate.column_type'),
    key: 'type',
    dataIndex: 'type',
    width: '160px',
  },
  {
    title: t('workspace.databaseTableCreate.max_length'),
    key: 'max_length',
    dataIndex: 'max_length',
    width: '120px',
  },
]

const tableRecords = reactive({
  columns: [],
  data: [],
  schema: [],
  primaryKey: '',
  loading: false,
  current: 1,
  pageSize: 10,
  total: 0,
  pagination: computed(() => ({
    total: tableRecords.total,
    current: tableRecords.current,
    pageSize: tableRecords.pageSize,
    hideOnSinglePage: true,
  })),
  handleTableChange: (page, filters, sorter) => {
    tableRecords.load({
      page_size: page.pageSize,
      page: page.current,
      sort_field: sorter.field,
      sort_order: sorter.order,
    })
  },
  load: async (params) => {
    tableRecords.loading = true
    const res = await relationalDatabaseTableRecordAPI('list', {
      tid: tableId,
      ...params,
    })
    if (res.status == 200) {
      tableRecords.data = res.data.records
      tableRecords.primaryKey = res.data.primary_key
      tableRecords.columns = tableRecords.schema.columns.map((item) => ({
        title: item.name,
        dataIndex: item.name,
        key: item.name,
        sorter: item.type === 'int' || item.type === 'float',
        width: 150,
      }))
    } else if (res.status == 500) {
      message.error(t('workspace.databaseTableRecord.failed_to_load_database'))
    } else {
      message.error(res.msg)
    }
    tableRecords.total = res.data.total
    tableRecords.pageSize = res.data.page_size
    tableRecords.current = res.data.page
    tableRecords.loading = false
    tableLoaded.value = true
  },
  originalData: [],
  editable: false,
  startEdit: () => {
    tableRecords.editable = true
    tableRecords.originalData = JSON.parse(JSON.stringify(tableRecords.data))
  },
  cancelEdit: () => {
    tableRecords.editable = false
    tableRecords.data = tableRecords.originalData
  },
  save: async () => {
    tableRecords.loading = true
    const res = await relationalDatabaseTableRecordAPI('update', {
      tid: tableId,
      records: tableRecords.data,
    })
    if (res.status == 200) {
      message.success(t('common.save_success'))
      tableRecords.editable = false
    } else {
      message.error(res.msg)
    }
    tableRecords.loading = false
  },
  selectedRecords: [],
  rowSelection: computed(() => {
    if (!tableRecords.editable) {
      return null
    }
    return {
      preserveSelectedRowKeys: true,
      onChange: (selectedRowKeys) => {
        tableRecords.selectedRecords = selectedRowKeys
      },
    }
  }),
  deleteRecords: async () => {
    tableRecords.loading = true
    const res = await relationalDatabaseTableRecordAPI('delete', {
      tid: tableId,
      records: tableRecords.selectedRecords,
    })
    if (res.status == 200) {
      message.success(t('common.save_success'))
      tableRecords.load()
      table.value.current_rows = res.data.current_rows
    } else {
      message.error(res.msg)
    }
    tableRecords.loading = false
  },
})

const addRecordModal = reactive({
  visible: false,
  loading: false,
  record: {},
  files: [],
  addMethod: 'manual',
  open: () => {
    addRecordModal.visible = true
  },
  handleOk: async () => {
    addRecordModal.loading = true
    const res = await relationalDatabaseTableRecordAPI('add', {
      tid: tableId,
      add_method: addRecordModal.addMethod,
      record: addRecordModal.record,
      file: addRecordModal.files[0],
    })
    if (res.status == 200) {
      message.success(t('common.save_success'))
      addRecordModal.visible = false
      tableRecords.load()
      table.value.current_rows = res.data.current_rows
    } else {
      message.error(res.msg)
    }
    addRecordModal.loading = false
  },
  handleCancel: () => {
    addRecordModal.visible = false
  },
})
</script>

<template>
  <div class="loading-container" v-if="loading">
    <a-spin />
  </div>
  <div class="table-detail-page" v-else>
    <div class="table-detail-inner">
      <a-breadcrumb class="table-breadcrumb">
        <a-breadcrumb-item>
          <router-link :to="{ name: 'DataSpaceMain', query: { tab: 'relational-database' } }" class="crumb-link">
            <FileCabinet :size="14" />
            <span>{{ t('components.layout.basicHeader.data_space') }}</span>
          </router-link>
        </a-breadcrumb-item>
        <a-breadcrumb-item>
          <router-link :to="{ name: 'RelationalDatabaseDetail', params: { databaseId } }" class="crumb-link">
            <DatabaseSetting :size="14" />
            <span>{{ database.name }}</span>
          </router-link>
        </a-breadcrumb-item>
        <a-breadcrumb-item>{{ table.name }}</a-breadcrumb-item>
      </a-breadcrumb>

      <header class="table-detail-header">
        <div class="header-identity">
          <DocDetail :size="20" class="header-icon" />
          <h1 class="table-title">{{ table.name }}</h1>
          <a-tooltip :title="t('workspace.databaseTableRecord.current_rows_max_rows')">
            <span class="rows-badge vv-tabular">{{ table.current_rows ?? 0 }}</span>
          </a-tooltip>
        </div>

        <div class="table-tab-switcher" role="tablist">
          <button
            type="button"
            role="tab"
            :aria-selected="activeKey === 'sheet'"
            :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'sheet' }]"
            @click="activeKey = 'sheet'"
          >
            {{ t('workspace.databaseTableRecord.sheet') }}
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="activeKey === 'schema'"
            :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'schema' }]"
            @click="activeKey = 'schema'"
          >
            {{ t('workspace.databaseTableCreate.table_schema') }}
          </button>
        </div>
      </header>

      <div class="vv-surface-card table-content-surface">
        <div v-if="activeKey === 'sheet'" class="sheet-panel">
          <div class="table-mask" v-if="!tableLoaded">
            <a-button type="default" :loading="tableRecords.loading" @click="tableRecords.load">
              {{ t('workspace.databaseTableRecord.load_data') }}
            </a-button>
          </div>

          <a-table
            :loading="tableRecords.loading"
            :columns="tableRecords.columns"
            :data-source="tableRecords.data"
            :pagination="tableRecords.pagination"
            :row-selection="tableRecords.rowSelection"
            :rowKey="tableRecords.primaryKey"
            :scroll="{ x: 970 }"
            @change="tableRecords.handleTableChange"
          >
            <template #title>
              <div class="sheet-toolbar">
                <div class="sheet-toolbar-left">
                  <div v-show="tableRecords.editable" class="edit-batch-actions">
                    <a-popconfirm
                      ok-type="default"
                      :disabled="tableRecords.selectedRecords.length == 0"
                      :title="t('workspace.databaseTableRecord.delete_records_confirm')"
                      @confirm="tableRecords.deleteRecords"
                    >
                      <IconButton
                        :text="t('common.delete')"
                        type="text"
                        danger
                        :disabled="tableRecords.selectedRecords.length == 0"
                      >
                        <template #icon><Delete :size="15" /></template>
                      </IconButton>
                    </a-popconfirm>
                    <IconButton
                      :text="t('workspace.databaseTableRecord.add_record')"
                      type="text"
                      @click="addRecordModal.open"
                    >
                      <template #icon><AddItem :size="15" /></template>
                    </IconButton>
                  </div>
                </div>

                <a-space :size="4">
                  <span v-show="!tableRecords.editable">
                    <IconButton :text="t('common.edit')" type="text" @click="tableRecords.startEdit">
                      <template #icon><Edit :size="15" /></template>
                    </IconButton>
                  </span>
                  <span v-show="tableRecords.editable">
                    <IconButton :text="t('common.cancel')" type="text" @click="tableRecords.cancelEdit">
                      <template #icon><Close :size="15" /></template>
                    </IconButton>
                  </span>
                  <span v-show="tableRecords.editable">
                    <IconButton :text="t('common.save')" type="text" @click="tableRecords.save">
                      <template #icon><Save :size="15" class="save-icon" /></template>
                    </IconButton>
                  </span>
                </a-space>
              </div>
            </template>

            <template #bodyCell="{ column, record }">
              <a-typography-paragraph
                v-model:content="record[column.key]"
                :editable="tableRecords.editable"
                class="cell-paragraph"
              />
            </template>
          </a-table>
        </div>

        <a-table
          v-else
          :columns="tableSchemaColumns"
          :data-source="tableRecords.schema.columns"
          :pagination="{ hideOnSinglePage: true }"
          style="width: 100%"
        >
          <template #bodyCell="{ column, record }">
            <span v-if="column.key === 'type'" class="type-pill vv-mono">{{ record.type }}</span>
            <span v-else-if="column.key === 'max_length'" class="vv-tabular">{{ record.max_length ?? '—' }}</span>
            <span v-else>{{ record[column.dataIndex] }}</span>
          </template>
        </a-table>
      </div>

      <a-modal
        ok-type="default"
        v-model:open="addRecordModal.visible"
        :confirm-loading="addRecordModal.loading"
        :title="t('workspace.databaseTableRecord.add_record')"
        @ok="addRecordModal.handleOk"
        @cancel="addRecordModal.handleCancel"
      >
        <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
          <a-form-item :label="t('workspace.databaseTableCreate.add_method')">
            <a-radio-group v-model:value="addRecordModal.addMethod">
              <a-radio-button value="manual">
                {{ t('workspace.databaseTableCreate.add_method_manual') }}
              </a-radio-button>
              <a-radio-button value="file">
                {{ t('workspace.databaseTableCreate.add_method_table_file') }}
              </a-radio-button>
            </a-radio-group>
          </a-form-item>
        </a-form>
        <a-form v-if="addRecordModal.addMethod == 'manual'" :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
          <a-form-item v-for="column in tableRecords.columns" :key="column.key" :label="column.title">
            <a-input v-model:value="addRecordModal.record[column.title]" />
          </a-form-item>
        </a-form>
        <UploaderFieldUse
          v-else-if="addRecordModal.addMethod == 'file'"
          v-model="addRecordModal.files"
          :multiple="false"
          support-file-types=".xlsx, .xls, .csv"
        />
      </a-modal>
    </div>
  </div>
</template>

<style scoped>
.loading-container {
  display: flex;
  justify-content: center;
  align-items: center;
  height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
}

.table-detail-page {
  min-height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
  padding: 20px 28px 40px;
}

.table-detail-inner {
  max-width: 1280px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.table-breadcrumb {
  font-size: 13px;
}

.crumb-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.table-detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--vv-border);
}

.header-identity {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.header-icon {
  color: var(--vv-accent);
  flex-shrink: 0;
}

.table-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--vv-text);
}

.rows-badge {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border);
  font-size: 12px;
  font-weight: 500;
  color: var(--vv-text-secondary);
}

.table-tab-switcher {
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

.table-content-surface {
  overflow: hidden;
}

.sheet-panel {
  position: relative;
  min-height: 240px;
}

.table-mask {
  position: absolute;
  inset: 0;
  background: var(--vv-bg-glass);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 10px;
  justify-content: center;
  align-items: center;
}

.sheet-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.edit-batch-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.save-icon {
  color: var(--vv-accent);
}

.cell-paragraph {
  margin-bottom: 0 !important;
}

.type-pill {
  display: inline-block;
  padding: 2px 7px;
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
  font-size: 12px;
  color: var(--vv-text-secondary);
}

@media (max-width: 760px) {
  .table-detail-page {
    padding: 16px 14px 32px;
  }
}
</style>
