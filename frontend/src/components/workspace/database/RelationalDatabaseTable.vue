<script setup>
import IconButton from '@/components/IconButton.vue'
import { ref, reactive, computed, onBeforeMount } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from "vue-router"
import { message } from 'ant-design-vue'
import { LoadingFour, Delete, Add, Refresh } from '@/icons'
import { storeToRefs } from 'pinia'
import { useUserRelationalDatabasesStore } from "@/stores/userRelationalDatabase"
import { statusColorMap } from '@/utils/common'
import { relationalDatabaseAPI } from '@/api/database'

const { t } = useI18n()
const loading = ref(true)
const search = ref('')
const router = useRouter()

const userDatabasesStore = useUserRelationalDatabasesStore()
const { userRelationalDatabases } = storeToRefs(userDatabasesStore)

const databases = reactive({
  columns: [
    {
      name: t('workspace.dataSpace.database_name'),
      dataIndex: 'name',
      key: 'name',
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      key: 'status',
      width: '130px',
    },
    {
      title: t('common.action'),
      key: 'action',
      width: '92px',
      align: 'right',
    }
  ],
  data: [],
  hoverRowRid: null,
  customRow: (record) => {
    return {
      style: { cursor: record.status == 'VALID' ? 'pointer' : 'not-allowed' },
      onClick: async (event) => {
        if (record.status != 'VALID') return
        if (event.target.classList.contains('ant-table-cell') || event.target.classList.contains('database-title')) {
          await router.push({ name: 'RelationalDatabaseDetail', params: { databaseId: record.rid } })
        }
      },
      onMouseenter: () => { databases.hoverRowRid = record.rid },
      onMouseleave: () => { databases.hoverRowRid = null }
    }
  },
})

const filteredDatabases = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return databases.data
  return databases.data.filter(item => String(item.name || '').toLowerCase().includes(q))
})

const getDatabases = async () => {
  loading.value = true
  const response = await relationalDatabaseAPI('list')
  if (response.status == 200) {
    userDatabasesStore.setUserRelationalDatabases(response.data)
    databases.data = response.data.map(database => ({
      ...database,
      key: database.rid,
      color: statusColorMap[database.status],
      tags: [],
    }))
  } else {
    message.error(response.msg)
  }
  loading.value = false
}

onBeforeMount(async () => {
  await getDatabases()
})

const createNewDatabaseModal = reactive({
  open: false,
  creating: false,
  databaseName: '',
  create: async () => {
    createNewDatabaseModal.creating = true
    const response = await relationalDatabaseAPI('create', {
      name: createNewDatabaseModal.databaseName,
    })
    if (response.status === 200) {
      message.success(t('workspace.dataSpace.create_success'))
      let timer = setInterval(async () => {
        await getDatabases()
        const database = databases.data.find(db => db.rid === response.data.rid)
        if (database && database.status === 'VALID') {
          clearInterval(timer)
        }
      }, 5000)
    } else {
      message.error(t('workspace.dataSpace.create_failed'))
    }
    await getDatabases()
    createNewDatabaseModal.creating = false
    createNewDatabaseModal.open = false
  },
})

const deleteDatabase = async (rid) => {
  const response = await relationalDatabaseAPI('delete', { rid })
  if (response.status === 200) {
    message.success(t('workspace.dataSpace.delete_success'))
  } else {
    message.error(t('workspace.dataSpace.delete_failed'))
  }
  await getDatabases()
}
</script>

<template>
  <section class="rdb-catalog">
    <div class="rdb-toolbar">
      <a-input-search
        v-model:value="search"
        allow-clear
        :placeholder="t('workspace.dataSpace.database_name')"
        :aria-label="t('workspace.dataSpace.database_name')"
        class="rdb-search"
      />
      <div class="rdb-toolbar-actions">
        <IconButton :text="t('common.refresh')" type="default" :loading="loading" @click="getDatabases">
          <template #icon><Refresh :size="15" /></template>
        </IconButton>
        <IconButton :text="t('workspace.dataSpace.create')" type="default" @click="createNewDatabaseModal.open = true">
          <template #icon><Add :size="15" /></template>
        </IconButton>
      </div>
    </div>

    <div class="vv-surface-card rdb-table-surface">
      <a-table
        :columns="databases.columns"
        :customRow="databases.customRow"
        :data-source="filteredDatabases"
        :pagination="{ hideOnSinglePage: true }"
        :loading="loading"
      >
        <template #headerCell="{ column }">
          <template v-if="column.key === 'name'">
            {{ t('workspace.dataSpace.database_name') }}
          </template>
        </template>

        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'name'">
            <a-typography-text strong class="database-title">
              {{ record.name }}
            </a-typography-text>
          </template>

          <template v-else-if="column.key === 'status'">
            <a-tag :color="record.color" :bordered="false" class="status-tag">
              <LoadingFour :spin="true" v-if="record.status === 'CREATING'" />
              {{ t(`workspace.dataSpace.status_${record.status.toLowerCase()}`) }}
            </a-tag>
          </template>

          <template v-else-if="column.key === 'action'">
            <div @click.stop>
              <a-popconfirm
                ok-type="default"
                :title="t('workspace.dataSpace.delete_confirm')"
                @confirm="deleteDatabase(record.rid)"
              >
                <IconButton :text="t('common.delete')" danger type="text" size="small">
                  <template #icon><Delete :size="15" /></template>
                </IconButton>
              </a-popconfirm>
            </div>
          </template>
        </template>
      </a-table>
    </div>

    <a-modal
      ok-type="default"
      v-model:open="createNewDatabaseModal.open"
      :title="t('workspace.dataSpace.create')"
      @ok="createNewDatabaseModal.create"
      :confirmLoading="createNewDatabaseModal.creating"
    >
      <a-form layout="vertical" class="rdb-modal-form">
        <a-form-item :label="t('workspace.dataSpace.database_name')" required>
          <a-input v-model:value="createNewDatabaseModal.databaseName" @press-enter="createNewDatabaseModal.create" />
        </a-form-item>
      </a-form>
    </a-modal>
  </section>
</template>

<style scoped>
.rdb-catalog {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.rdb-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.rdb-search {
  max-width: 320px;
}

.rdb-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rdb-table-surface {
  overflow: hidden;
}

.database-title {
  font-size: 14px;
  color: var(--vv-text);
}

.status-tag {
  margin: 0;
  border-radius: var(--vv-radius-pill);
}

.rdb-modal-form {
  margin-top: 8px;
}
</style>
