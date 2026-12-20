<script setup>
import { Refresh, Add, Setting, Delete } from '@/icons'
import IconButton from '@/components/IconButton.vue'
import { computed, onMounted, onBeforeUnmount, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { message, Modal } from 'ant-design-vue'
import { knowledgeRequest, knowledgeErrorKey } from '@/api/knowledgeBase'
import { useModelCatalogStore } from '@/stores/modelCatalog'
import { validChunkSettings } from '@/utils/knowledgeBase'

const { t } = useI18n(), catalog = useModelCatalogStore()
const bases = ref([]), loading = ref(false), failed = ref(false), saving = ref(false), open = ref(false), search = ref('')
const editing = ref(null)
const form = reactive({ name: '', description: '', embedding_provider: '', embedding_model: '', chunk_size: 1000, chunk_overlap: 150 })
const models = computed(() => catalog.embeddingModels.filter(model => model.provider === form.embedding_provider))
const filtered = computed(() => bases.value.filter(base => `${base.name} ${base.description || ''}`.toLowerCase().includes(search.value.toLowerCase())))
let alive = true
const load = async () => {
  loading.value = true; failed.value = false
  try { const data = await knowledgeRequest('list'); if (alive) bases.value = data.bases || [] }
  catch { if (alive) failed.value = true }
  finally { if (alive) loading.value = false }
}
const edit = (base = null) => {
  editing.value = base
  Object.assign(form, { name: base?.name || '', description: base?.description || '', embedding_provider: '', embedding_model: '', chunk_size: 1000, chunk_overlap: 150 })
  open.value = true
  catalog.ensureLoaded()
}
const save = async () => {
  if (saving.value) return
  if (!form.name.trim() || (!editing.value && (!models.value.some(model => model.key === form.embedding_model) || !validChunkSettings(form.chunk_size, form.chunk_overlap)))) {
    message.warning(t('knowledgeBase.invalid_config')); return
  }
  saving.value = true
  try {
    const model = models.value.find(model => model.key === form.embedding_model)
    await knowledgeRequest(editing.value ? 'update' : 'create', editing.value
      ? { id: editing.value.id, name: form.name.trim(), description: form.description, expected_updated_at: editing.value.updated_at }
      : { ...form, name: form.name.trim(), ...(model?.dimensions ? { embedding_dimensions: model.dimensions } : {}) })
    open.value = false
    await load()
  } catch (error) {
    if (editing.value && (error.code === 'conflict' || error.status === 409 && error.code !== 'name_conflict')) {
      try { editing.value = await knowledgeRequest('get', { id: editing.value.id }) }
      catch { open.value = false }
      await load()
    }
    message.error(t(knowledgeErrorKey(error, 'save_failed')))
  }
  finally { saving.value = false }
}
const remove = base => Modal.confirm({
  title: t('knowledgeBase.delete_base'), content: t('knowledgeBase.delete_base_confirm', { name: base.name }),
  okText: t('knowledgeBase.delete'), cancelText: t('knowledgeBase.cancel'), okType: 'danger',
  async onOk() {
    if (!alive) return
    try { await knowledgeRequest('delete', { id: base.id, expected_updated_at: base.updated_at }); await load() }
    catch (error) {
      message.error(t(knowledgeErrorKey(error)))
      if (error.code === 'conflict' || error.status === 409 && error.code !== 'name_conflict') { await load(); return }
      return Promise.reject()
    }
  },
})
onMounted(load)
onBeforeUnmount(() => { alive = false })
</script>

<template>
  <section class="kb-catalog">
    <div class="kb-toolbar">
      <a-input-search
        v-model:value="search"
        allow-clear
        :placeholder="t('knowledgeBase.find_base')"
        :aria-label="t('knowledgeBase.find_base')"
        class="kb-search"
      />
      <div class="kb-toolbar-actions">
        <IconButton :text="t('knowledgeBase.refresh')" type="default" :loading="loading" @click="load">
          <template #icon><Refresh :size="15" /></template>
        </IconButton>
        <IconButton :text="t('knowledgeBase.create')" type="default" class="kb-create-action" @click="edit()">
          <template #icon><Add :size="15" /></template>
        </IconButton>
      </div>
    </div>

    <a-alert v-if="failed" type="warning" show-icon :message="t('knowledgeBase.load_failed')">
      <template #action>
        <IconButton :text="t('knowledgeBase.retry')" @click="load">
          <template #icon><Refresh /></template>
        </IconButton>
      </template>
    </a-alert>

    <div class="vv-surface-card kb-table-surface">
      <a-table
        :loading="loading"
        :data-source="filtered"
        row-key="id"
        :pagination="{ pageSize: 10, hideOnSinglePage: true }"
      >
        <a-table-column key="name" :title="t('knowledgeBase.name')">
          <template #default="{ record }">
            <router-link :to="{ name: 'KnowledgeBaseDetail', params: { kbId: record.id } }" class="kb-name-link">
              <strong>{{ record.name }}</strong>
            </router-link>
            <p v-if="record.description" class="description">{{ record.description }}</p>
          </template>
        </a-table-column>

        <a-table-column key="model" :title="t('knowledgeBase.model')" width="280">
          <template #default="{ record }">
            <span class="model-chip vv-mono">{{ record.embedding_provider }} / {{ record.embedding_model }}</span>
          </template>
        </a-table-column>

        <a-table-column key="count" :title="t('knowledgeBase.documents')" width="120" align="right">
          <template #default="{ record }">
            <span class="count-cell vv-tabular">{{ record.document_count ?? 0 }}</span>
          </template>
        </a-table-column>

        <a-table-column key="actions" :title="t('knowledgeBase.actions')" width="108" align="right">
          <template #default="{ record }">
            <a-space :size="4">
              <IconButton :text="t('knowledgeBase.configure')" size="small" @click="edit(record)">
                <template #icon><Setting :size="15" /></template>
              </IconButton>
              <IconButton :text="t('knowledgeBase.delete')" size="small" danger @click="remove(record)">
                <template #icon><Delete :size="15" /></template>
              </IconButton>
            </a-space>
          </template>
        </a-table-column>
      </a-table>
    </div>

    <a-modal
      ok-type="default"
      v-model:open="open"
      :title="t(editing ? 'knowledgeBase.configure' : 'knowledgeBase.create')"
      :confirm-loading="saving"
      :ok-text="t('knowledgeBase.save')"
      :cancel-text="t('knowledgeBase.cancel')"
      @ok="save"
    >
      <a-form layout="vertical" :disabled="saving" class="kb-modal-form">
        <a-form-item :label="t('knowledgeBase.name')" required>
          <a-input v-model:value="form.name" :maxlength="160" />
        </a-form-item>
        <a-form-item :label="t('knowledgeBase.description')">
          <a-textarea v-model:value="form.description" :maxlength="2000" :auto-size="{ minRows: 2, maxRows: 5 }" />
        </a-form-item>
        <template v-if="!editing">
          <a-alert
            v-if="!catalog.embeddingModels.length"
            type="info"
            show-icon
            :message="t('knowledgeBase.configure_embeddings')"
            class="kb-modal-alert"
          >
            <template #action>
              <router-link :to="{ name: 'settings', query: { section: 'embedding_models' } }">
                {{ t('settings.embedding_models') }}
              </router-link>
            </template>
          </a-alert>
          <a-form-item :label="t('knowledgeBase.provider')" required>
            <a-select
              v-model:value="form.embedding_provider"
              :options="catalog.embeddingProviders.map(item => ({ value: item.key, label: item.label }))"
              @change="form.embedding_model = ''"
            />
          </a-form-item>
          <a-form-item :label="t('knowledgeBase.model')" required>
            <a-select
              v-model:value="form.embedding_model"
              :options="models.map(item => ({ value: item.key, label: item.id }))"
            />
          </a-form-item>
          <div class="chunk-grid">
            <a-form-item :label="t('knowledgeBase.chunk_size')">
              <a-input-number v-model:value="form.chunk_size" :min="64" :max="16000" :precision="0" style="width: 100%" />
            </a-form-item>
            <a-form-item :label="t('knowledgeBase.chunk_overlap')">
              <a-input-number v-model:value="form.chunk_overlap" :min="0" :max="Math.max(0, form.chunk_size - 1)" :precision="0" style="width: 100%" />
            </a-form-item>
          </div>
        </template>
        <a-alert v-else type="info" :message="t('knowledgeBase.model_fixed')" />
      </a-form>
    </a-modal>
  </section>
</template>

<style scoped>
.kb-catalog {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.kb-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.kb-search {
  max-width: 320px;
}

.kb-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.kb-table-surface {
  overflow: hidden;
}

.kb-name-link {
  color: var(--vv-text);
  font-size: 14px;
  text-decoration: none;
  transition: color 140ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .kb-name-link:hover {
    color: var(--vv-accent);
  }
}

.description {
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  line-height: 1.5;
  margin: 4px 0 0;
  max-width: 44em;
}

.model-chip {
  display: inline-block;
  max-width: 100%;
  padding: 2px 8px;
  border-radius: var(--vv-radius-xs);
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
  color: var(--vv-text-secondary);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
}

.count-cell {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--vv-text);
}

.kb-modal-form {
  margin-top: 8px;
}

.kb-modal-alert {
  margin-bottom: 16px;
}

.chunk-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
</style>
