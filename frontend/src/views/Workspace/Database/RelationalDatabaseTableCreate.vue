<script setup>
import IconButton from '@/components/IconButton.vue'
import { ref, reactive, onBeforeMount, computed, watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { message } from 'ant-design-vue'
import { DocDetail, DatabaseSetting, FileCabinet, TableFile, Plus, Delete } from '@/icons'
import UploaderFieldUse from '@/components/workspace/UploaderFieldUse.vue'
import { databaseColumnTypes } from '@/utils/common'
import { relationalDatabaseAPI, relationalDatabaseTableAPI } from '@/api/database'

const { t } = useI18n()
const loading = ref(true)
const route = useRoute()
const router = useRouter()
const databaseId = route.params.databaseId

const database = ref({})
const tableInfo = reactive({
  add_method: 'table_file',
  files: [],
  sql_statement: '',
})

const currentStep = ref(0)
const steps = ref([
  {
    title: t('workspace.databaseTableCreate.add_table'),
  },
  {
    title: t('workspace.databaseTableCreate.table_schema'),
  },
  {
    title: t('common.finish'),
  },
])

const nextStepDisabled = computed(() => {
  if (currentStep.value == 0) {
    if (tableInfo.add_method == 'table_file') {
      return tableInfo.files.length == 0
    } else if (tableInfo.add_method == 'sql') {
      return tableInfo.sql_statement == ''
    }
  } else if (currentStep.value == 1) {
    if (tableInfo.add_method == 'table_file') {
      return Object.keys(tableSchema.value).length == 0
    }
  }
})

const getDatabase = async () => {
  const getDatabaseResponse = await relationalDatabaseAPI('get', { rid: databaseId })
  if (getDatabaseResponse.status == 200) {
    database.value = getDatabaseResponse.data
  } else {
    message.error(getDatabaseResponse.msg)
  }
}

onBeforeMount(async () => {
  loading.value = true
  await getDatabase()
  loading.value = false
})

const creating = ref(false)
const create = async () => {
  if (tableInfo.add_method == 'sql') {
    if (tableInfo.sql_statement.length == 0) {
      message.error(t('workspace.databaseTableCreate.sql_statement_empty'))
      return
    }
  } else if (tableSchema.value.length == 0) {
    message.error(t('workspace.databaseTableCreate.table_schema_empty'))
    return
  }
  creating.value = true
  const response = await relationalDatabaseTableAPI('create', {
    rid: databaseId,
    ...tableInfo,
    table_schema: tableSchema.value,
  })
  if (response.status === 200) {
    await router.push({ name: 'RelationalDatabaseDetail', params: { databaseId } })
  } else if (response.status === 400) {
    message.error(t('workspace.databaseTableCreate.table_name_already_exists'))
  } else if (response.status === 402) {
    message.error(t('workspace.databaseTableCreate.not_enough_quota'))
  } else {
    message.error(response.msg)
  }
  creating.value = false
}

const tableSchema = ref([])
const checkingTableSchema = ref(false)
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
    width: '180px',
  },
  {
    title: t('workspace.databaseTableCreate.max_length'),
    key: 'max_length',
    dataIndex: 'max_length',
    width: '120px',
  },
]
const manualTableSchemaColumns = [
  ...tableSchemaColumns,
  {
    title: t('common.action'),
    key: 'action',
    dataIndex: 'action',
    width: '80px',
  },
]
const columnTypes = databaseColumnTypes.map(item => ({
  label: t(`workspace.databaseTableCreate.type_${item}`) + `(${item})`,
  value: item,
}))
const getTableSchema = async () => {
  checkingTableSchema.value = true
  try {
    const response = await relationalDatabaseTableAPI('get_table_schema', {
      rid: databaseId,
      ...tableInfo,
    })
    if (response.status == 200) {
      message.success(t('common.success'))
      tableSchema.value = response.data
    } else {
      message.error(response.msg)
    }
  } catch (error) {
    console.error(error)
  }
  checkingTableSchema.value = false
}
const manualTableName = ref('MyTable')
const addColumn = () => {
  if (tableSchema.value.length == 0) {
    tableSchema.value.push({
      table_name: manualTableName.value,
      columns: [],
    })
  }
  const maxIndex = tableSchema.value[0].columns.map(item => item.index).reduce((a, b) => Math.max(a, b), 0)
  tableSchema.value[0].columns.push({
    index: maxIndex + 1,
    name: `column_${maxIndex + 1}`,
    type: 'VARCHAR',
    max_length: 255,
  })
}
watchEffect(() => {
  if (tableInfo.add_method === 'manual' && tableSchema.value.length > 0) {
    tableSchema.value[0].table_name = manualTableName.value
  }
})
const removeColumn = (index) => {
  tableSchema.value[0].columns.splice(index, 1)
}
</script>

<template>
  <div class="loading-container" v-if="loading">
    <a-spin />
  </div>
  <div class="table-create-page" v-else>
    <div class="table-create-inner">
      <a-breadcrumb class="create-breadcrumb">
        <a-breadcrumb-item>
          <router-link :to="{ name: 'DataSpaceMain', query: { tab: 'relational-database' } }" class="crumb-link">
            <FileCabinet :size="14" />
            <span>{{ t('components.layout.basicHeader.data_space') }}</span>
          </router-link>
        </a-breadcrumb-item>
        <a-breadcrumb-item>
          <router-link :to="{ name: 'RelationalDatabaseDetail', params: { databaseId: database.rid } }" class="crumb-link">
            <DatabaseSetting :size="14" />
            <span>{{ database.name }}</span>
          </router-link>
        </a-breadcrumb-item>
        <a-breadcrumb-item>
          {{ t('workspace.databaseTableCreate.add_table') }}
        </a-breadcrumb-item>
      </a-breadcrumb>

      <header class="create-header">
        <div class="create-title-row">
          <DocDetail :size="20" class="create-title-icon" />
          <h1 class="create-title">{{ t('workspace.databaseTableCreate.add_table') }}</h1>
        </div>
      </header>

      <div class="vv-surface-card wizard-surface">
        <a-steps :current="currentStep" :items="steps" class="wizard-steps" />

        <div v-if="currentStep == 0" class="wizard-step-body">
          <a-form layout="vertical">
            <a-form-item :label="t('workspace.databaseTableCreate.add_method')">
              <a-radio-group v-model:value="tableInfo.add_method">
                <a-radio-button value="table_file">
                  {{ t('workspace.databaseTableCreate.add_method_table_file') }}
                </a-radio-button>
                <a-radio-button value="manual">
                  {{ t('workspace.databaseTableCreate.add_method_manual') }}
                </a-radio-button>
                <a-radio-button value="sql">
                  {{ t('workspace.databaseTableCreate.add_method_sql') }}
                </a-radio-button>
              </a-radio-group>
            </a-form-item>

            <template v-if="tableInfo.add_method == 'table_file'">
              <a-flex vertical gap="middle">
                <a-alert
                  :message="t('workspace.databaseTableCreate.upload_file_alert_title')"
                  :description="t('workspace.databaseTableCreate.upload_file_alert_description')"
                  type="info"
                  show-icon
                />
                <UploaderFieldUse
                  v-model="tableInfo.files"
                  :multiple="true"
                  support-file-types=".xlsx, .xls, .csv, .txt, .sql"
                />
              </a-flex>
            </template>

            <template v-else-if="tableInfo.add_method == 'sql'">
              <a-form-item :label="t('workspace.databaseTableCreate.sql_statement')">
                <a-textarea
                  v-model:value="tableInfo.sql_statement"
                  class="vv-mono"
                  :status="tableInfo.sql_statement.length > 10000 ? 'error' : ''"
                  :auto-size="{ minRows: 4, maxRows: 24 }"
                  :show-count="true"
                />
                <a-typography-text v-if="tableInfo.sql_statement.length > 10000" type="danger">
                  {{ t('workspace.databaseTableCreate.sql_statement_too_long') }}
                </a-typography-text>
              </a-form-item>
            </template>
          </a-form>
        </div>

        <div v-if="currentStep == 1" class="wizard-step-body">
          <a-flex gap="middle" vertical>
            <template v-if="tableInfo.add_method != 'manual'">
              <div v-if="tableInfo.add_method == 'table_file'" class="uploaded-files-panel">
                <div class="uploaded-files-header">
                  <span class="uploaded-files-title">{{ t('workspace.databaseTableCreate.uploaded_files') }}</span>
                  <IconButton
                    :text="t('workspace.databaseTableCreate.get_table_schema')"
                    type="default"
                    size="small"
                    @click="getTableSchema"
                    :loading="checkingTableSchema"
                  >
                    <template #icon><TableFile :size="15" /></template>
                  </IconButton>
                </div>
                <a-list size="small" :data-source="tableInfo.files">
                  <template #renderItem="{ item }">
                    <a-list-item class="uploaded-file-row">
                      <TableFile :size="14" />
                      <span class="vv-mono">{{ item }}</span>
                    </a-list-item>
                  </template>
                </a-list>
              </div>

              <div v-else-if="tableInfo.add_method == 'sql'">
                <IconButton
                  :text="t('workspace.databaseTableCreate.get_table_schema')"
                  type="default"
                  @click="getTableSchema"
                  :loading="checkingTableSchema"
                >
                  <template #icon><TableFile :size="15" /></template>
                </IconButton>
              </div>

              <a-table
                v-for="table in tableSchema"
                :key="table.table_name"
                :columns="tableSchemaColumns"
                :data-source="table.columns"
                :pagination="{ hideOnSinglePage: true }"
                style="width: 100%"
              >
                <template #title>
                  <a-flex gap="small" align="center">
                    <a-typography-text strong style="flex-shrink: 0;">
                      {{ t('workspace.databaseTableCreate.table_name') }}
                    </a-typography-text>
                    <a-input v-model:value="table.table_name" />
                  </a-flex>
                </template>
                <template #bodyCell="{ column, record }">
                  <template v-if="column.dataIndex == 'type'">
                    <a-select v-model:value="record.type" :options="columnTypes" style="width: 100%;" />
                  </template>
                  <template v-else-if="column.dataIndex == 'max_length' && record.type == 'VARCHAR'">
                    <a-input-number v-model:value="record.max_length" :min="1" class="vv-tabular" />
                  </template>
                </template>
              </a-table>
            </template>

            <template v-else-if="tableInfo.add_method == 'manual'">
              <a-table
                v-if="tableSchema.length > 0"
                :disabled="Object.keys(tableSchema).length == 0"
                :columns="manualTableSchemaColumns"
                :data-source="tableSchema[0].columns"
                :pagination="{ hideOnSinglePage: true }"
              >
                <template #title>
                  <a-flex gap="small" align="center">
                    <a-typography-text strong style="flex-shrink: 0;">
                      {{ t('workspace.databaseTableCreate.table_name') }}
                    </a-typography-text>
                    <a-input v-model:value="manualTableName" />
                  </a-flex>
                </template>
                <template #bodyCell="{ column, index, record }">
                  <template v-if="column.dataIndex == 'name'">
                    <a-input v-model:value="record.name" />
                    <a-typography-text v-if="record.name.includes(' ')" type="danger">
                      {{ t('workspace.databaseTableCreate.no_space_in_column_name') }}
                    </a-typography-text>
                  </template>
                  <template v-else-if="column.dataIndex == 'type'">
                    <a-select v-model:value="record.type" :options="columnTypes" style="width: 100%;" />
                  </template>
                  <template v-else-if="column.dataIndex == 'max_length' && record.type == 'VARCHAR'">
                    <a-input-number v-model:value="record.max_length" :min="1" class="vv-tabular" />
                  </template>
                  <template v-else-if="column.dataIndex == 'action'">
                    <IconButton :text="t('common.delete')" type="text" danger size="small" @click="removeColumn(index)">
                      <template #icon><Delete :size="15" /></template>
                    </IconButton>
                  </template>
                </template>
              </a-table>
              <div>
                <IconButton :text="t('workspace.databaseTableCreate.add_column')" type="default" @click="addColumn">
                  <template #icon><Plus :size="15" /></template>
                </IconButton>
              </div>
            </template>

            <a-flex vertical gap="middle" v-else-if="tableInfo.add_method == 'sql'">
              <IconButton
                :text="t('workspace.databaseTableCreate.get_table_schema')"
                type="default"
                @click="getTableSchema"
                :loading="checkingTableSchema"
              >
                <template #icon><TableFile :size="15" /></template>
              </IconButton>
              <a-table
                v-for="table in tableSchema"
                :key="table.table_name"
                :columns="tableSchemaColumns"
                :data-source="table.columns"
                :pagination="{ hideOnSinglePage: true }"
                style="width: 100%"
              >
                <template #title>
                  <a-flex gap="small" align="center">
                    <a-typography-text strong>{{ table.table_name }}</a-typography-text>
                  </a-flex>
                </template>
              </a-table>
            </a-flex>
          </a-flex>
        </div>

        <div v-if="currentStep == 2" class="wizard-step-body">
          <a-flex vertical gap="middle" style="width: 100%">
            <a-table
              v-for="table in tableSchema"
              :key="table.table_name"
              :columns="tableSchemaColumns"
              :data-source="table.columns"
              :pagination="{ hideOnSinglePage: true }"
              style="width: 100%"
            >
              <template #title>
                <a-flex gap="small" align="center">
                  <a-typography-text strong>{{ table.table_name }}</a-typography-text>
                </a-flex>
              </template>
            </a-table>
          </a-flex>
        </div>

        <footer class="wizard-footer">
          <a-button :disabled="currentStep == 0" @click="currentStep -= 1">
            {{ t('common.previous_step') }}
          </a-button>
          <a-button v-if="currentStep < 2" type="default" :disabled="nextStepDisabled" @click="currentStep += 1">
            {{ t('common.next_step') }}
          </a-button>
          <a-button v-else-if="currentStep == 2" type="default" :loading="creating" @click="create">
            {{ t('common.finish') }}
          </a-button>
        </footer>
      </div>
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

.table-create-page {
  min-height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
  padding: 20px 28px 44px;
}

.table-create-inner {
  max-width: 980px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.create-breadcrumb {
  font-size: 13px;
}

.crumb-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.create-header {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--vv-border);
}

.create-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.create-title-icon {
  color: var(--vv-accent);
  flex-shrink: 0;
}

.create-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--vv-text);
}

.wizard-surface {
  padding: 24px 28px;
}

.wizard-steps {
  margin-bottom: 28px;
}

.wizard-step-body {
  min-height: 220px;
}

.uploaded-files-panel {
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
  overflow: hidden;
}

.uploaded-files-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--vv-border-subtle);
}

.uploaded-files-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--vv-text);
}

.uploaded-file-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--vv-text-secondary);
}

.wizard-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--vv-border-subtle);
}

@media (max-width: 760px) {
  .table-create-page {
    padding: 16px 14px 32px;
  }

  .wizard-surface {
    padding: 18px 16px;
  }
}
</style>
