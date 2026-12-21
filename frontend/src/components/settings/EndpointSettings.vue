<script setup>
import { ref, reactive, toRaw, computed, watch } from "vue"
import { useI18n } from 'vue-i18n'
import { message, Modal } from 'ant-design-vue'
import { Api, Delete, Down, Plus, Refresh, Search } from '@/icons'
import IconButton from '@/components/IconButton.vue'
import { deepCopy, hashObject } from '@/utils/util'
import { settingAPI } from "@/api/user"
import ModelEndpointTest from '@/components/settings/ModelEndpointTest.vue'

const { t } = useI18n()
const props = defineProps({
  saveSettings: { type: Function, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['dirty'])

const endpoints = defineModel('endpoints')
const localModels = defineModel('localModels')
const modelFamilyMap = defineModel('modelFamilyMap')

const endpointSearch = ref('')
const cloudAdvancedOverride = ref(null)
const endpointFormStatus = ref('')
const endpointEditIndex = ref()
const defaultParams = {
  id: '',
  api_base: '',
  api_key: '',
  rpm: 10,
  tpm: 300000,
  concurrent_requests: 1,
  region: '',
  endpoint_type: 'default',
  credentials: '',
}
const endpointForm = reactive(deepCopy(defaultParams))
const hasSavedSecret = key => endpointForm._saved_secret_fields?.includes(key)
const editSecret = key => {
  if (endpointForm._saved_secret_fields) {
    endpointForm._saved_secret_fields = endpointForm._saved_secret_fields.filter(field => field !== key)
  }
}
const originalFormHash = ref(0)
const testBackend = computed(() => endpointForm.endpoint_type?.startsWith('anthropic') ? 'anthropic' : 'local')

const isCloudEndpointType = computed(() => ['anthropic_vertex', 'anthropic_bedrock', 'openai_azure'].includes(endpointForm.endpoint_type))
const hasCloudValues = computed(() => {
  const region = String(endpointForm.region || '').trim()
  const rawCreds = typeof endpointForm.credentials === 'string'
    ? endpointForm.credentials.trim()
    : JSON.stringify(endpointForm.credentials || {})
  return Boolean(region) || (Boolean(rawCreds) && rawCreds !== '{}')
})
const showCloudAdvanced = computed(() => (
  isCloudEndpointType.value || hasCloudValues.value || cloudAdvancedOverride.value === true
))
const toggleCloudAdvanced = () => {
  if (isCloudEndpointType.value) return
  cloudAdvancedOverride.value = !showCloudAdvanced.value
}

const isEndpointConfigured = endpoint => Boolean(
  endpoint?.api_key
  || (Array.isArray(endpoint?._saved_secret_fields) && endpoint._saved_secret_fields.length > 0)
  || (endpoint?.credentials && typeof endpoint.credentials === 'object' && Object.keys(endpoint.credentials).length > 0)
)

const extractEndpointHost = apiBase => {
  const raw = String(apiBase || '').trim()
  if (!raw) return ''
  try {
    const parsed = new URL(raw)
    return parsed.host + (parsed.pathname && parsed.pathname !== '/' ? parsed.pathname.replace(/\/$/, '') : '')
  } catch {
    return raw
  }
}

const filteredEndpoints = computed(() => {
  const list = Array.isArray(endpoints.value) ? endpoints.value : []
  const query = endpointSearch.value.trim().toLowerCase()
  return list
    .map((endpoint, index) => ({ endpoint, index }))
    .filter(({ endpoint }) => {
      if (!query) return true
      const id = String(endpoint?.id || '').toLowerCase()
      const base = String(endpoint?.api_base || '').toLowerCase()
      return id.includes(query) || base.includes(query)
    })
})

const endpointFormRemove = (index) => {
  if (props.saving) return
  endpoints.value.splice(index, 1)
  if (endpointFormStatus.value === 'edit') {
    if (endpointEditIndex.value === index) closeEditor()
    else if (endpointEditIndex.value > index) endpointEditIndex.value--
  }
}

const hasUnsavedChanges = () => {
  return !!endpointFormStatus.value && hashObject(endpointForm) !== originalFormHash.value
}
watch(hasUnsavedChanges, value => emit('dirty', value), { immediate: true })

const switchEndpoint = (endpoint, index) => {
  clearForm()
  cloudAdvancedOverride.value = null
  const copiedEndpoint = deepCopy(toRaw(endpoint))
  copiedEndpoint.credentials = copiedEndpoint.credentials ? JSON.stringify(copiedEndpoint.credentials, null, 2) : ''
  Object.assign(endpointForm, copiedEndpoint)
  endpointFormStatus.value = 'edit'
  endpointEditIndex.value = index

  // 保存初始状态的哈希值，用于后续比较
  originalFormHash.value = hashObject(toRaw(endpointForm))
}

const endpointFormEdit = (endpoint, index) => {
  if (props.saving) return
  // 检查当前表单是否有未保存的更改
  if (endpointFormStatus.value !== '' && hasUnsavedChanges()) {
    Modal.confirm({
      title: t('settings.unsaved_changes'),
      content: t('settings.save_changes_confirm'),
      okText: t('settings.save'),
      cancelText: t('common.cancel'),
      onOk: async () => {
        if (!await props.saveSettings()) throw new Error('Settings save failed')
        switchEndpoint(endpoint, index)
      },
    })
  } else {
    switchEndpoint(endpoint, index)
  }
}

const readEndpoint = () => {
  const formData = deepCopy(toRaw(endpointForm))
  if (!formData.api_base) {
    message.error(t('settings.api_base_empty'))
    return ''
  }
  if (!formData.id) {
    message.error(t('settings.endpoint_id_empty'))
    return ''
  }
  if (endpoints.value.some((endpoint, index) => endpoint.id === formData.id &&
      (endpointFormStatus.value !== 'edit' || index !== endpointEditIndex.value))) {
    message.error(t('settings.endpoint_id_duplicate'))
    return ''
  }
  try {
    formData.credentials = formData.credentials ? JSON.parse(formData.credentials) : {}
  } catch (error) {
    message.error(t('settings.credentials_parse_failed'))
    return ''
  }

  return formData
}
const clearForm = () => {
  Object.keys(endpointForm).forEach(key => delete endpointForm[key])
  Object.assign(endpointForm, defaultParams)
}
const closeEditor = () => {
  clearForm()
  cloudAdvancedOverride.value = null
  endpointFormStatus.value = ''
  endpointEditIndex.value = undefined
  originalFormHash.value = 0
}
const prepareSave = () => {
  if (!endpointFormStatus.value) return null
  const endpoint = readEndpoint()
  if (!endpoint) return false
  const submitted = deepCopy(toRaw(endpoints.value))
  if (endpointFormStatus.value === 'edit') submitted[endpointEditIndex.value] = endpoint
  else submitted.push(endpoint)
  return submitted
}
defineExpose({ prepareSave, markSaved: closeEditor })

const addNewEndpoint = () => {
  if (props.saving) return
  // 检查当前表单是否有未保存的更改
  if (endpointFormStatus.value !== '' && hasUnsavedChanges()) {
    Modal.confirm({
      title: t('settings.unsaved_changes'),
      content: t('settings.save_changes_confirm'),
      okText: t('settings.save'),
      cancelText: t('common.cancel'),
      onOk: async () => {
        if (!await props.saveSettings()) throw new Error('Settings save failed')
        resetForm()
      },
    })
  } else {
    resetForm()
  }
}

const resetForm = () => {
  clearForm()
  cloudAdvancedOverride.value = null
  endpointForm.id = 'new-endpoint'
  endpointFormStatus.value = 'add'
  originalFormHash.value = hashObject(toRaw(endpointForm))
}

const availableModelsState = reactive({
  listing: false,
  list: async () => {
    const endpoint = readEndpoint()
    if (!endpoint) return
    availableModelsState.listing = true
    try {
      const response = await settingAPI('list_models', { endpoint })
      if (response?.status !== 200) {
        message.error(response?.msg || t('settings.list_models_failed'))
        return
      }
      availableModelsState.availableModels = (response?.data?.models?.data || []).map(item => ({ key: item.id, ...item }))
      availableModelsState.total = response?.data?.models?.data?.length || 0
      availableModelsState.modalOpen = true
    } catch (error) {
      message.error(t('settings.list_models_failed'))
      availableModelsState.modalOpen = false
    } finally {
      availableModelsState.listing = false
    }
  },
  availableModels: [],
  selectedModel: [],
  onSelectChange: (selectedRowKeys) => {
    availableModelsState.selectedModel = selectedRowKeys
  },
  total: 0,
  current: 1,
  pageSize: 10,
  pagination: computed(() => ({
    total: availableModelsState.total,
    current: availableModelsState.current,
    pageSize: availableModelsState.pageSize,
  })),
  handleTableChange: (page, filters, sorter) => {
    availableModelsState.current = page.current
    availableModelsState.pageSize = page.pageSize
  },
  columns: [
    {
      title: t('settings.model_id'),
      dataIndex: 'id',
      key: 'id',
    },
    {
      title: t('settings.model_owned_by'),
      dataIndex: 'owned_by',
      key: 'owned_by',
    }
  ],
  modalOpen: false,
  selectAll: () => {
    availableModelsState.selectedModel = availableModelsState.availableModels.map(item => item.id)
  },
  addToCustomModels: async () => {
    if (props.saving) return
    const endpoint = readEndpoint()
    if (endpoint) {
      const endpointId = endpoint.id
      availableModelsState.selectedModel.forEach(item => {
        localModels.value.models[item] = {
          "id": item,
          "endpoints": [endpointId],
          "function_call_available": false,
          "response_format_available": false,
          "native_multimodal": false,
          "context_length": 32768,
          "max_output_tokens": 4096
        }
      })
      modelFamilyMap.value[endpointId] = availableModelsState.selectedModel
      if (await props.saveSettings()) availableModelsState.modalOpen = false
    }
  },
})
</script>

<template>
  <div class="endpoint-workbench">
    <aside class="endpoint-master">
      <div class="endpoint-master-header">
        <span class="endpoint-count vv-tabular">{{ t('settings.endpoint_count', { count: endpoints?.length || 0 }) }}</span>
        <a-button size="small" :disabled="saving" @click="addNewEndpoint">
          <template #icon><Plus :size="13" /></template>
          {{ t('settings.add_endpoint') }}
        </a-button>
      </div>
      <div class="endpoint-search-wrap">
        <a-input
          v-model:value="endpointSearch"
          size="small"
          allow-clear
          :placeholder="t('settings.endpoint_search_placeholder')"
        >
          <template #prefix><Search :size="13" class="search-prefix-icon" /></template>
        </a-input>
      </div>
      <div class="endpoint-list custom-scrollbar">
        <div
          v-for="{ endpoint, index } in filteredEndpoints"
          :key="endpoint.id"
          class="endpoint-row"
          :class="{ 'is-selected': endpointFormStatus === 'edit' && endpointEditIndex === index }"
        >
          <button
            type="button"
            class="endpoint-select"
            :disabled="saving"
            :title="endpoint.api_base ? `${endpoint.id} — ${endpoint.api_base}` : endpoint.id"
            :aria-pressed="endpointFormStatus === 'edit' && endpointEditIndex === index"
            @click="endpointFormEdit(endpoint, index)"
          >
            <span
              class="endpoint-status-dot"
              :class="{ 'is-configured': isEndpointConfigured(endpoint) }"
              :title="t(isEndpointConfigured(endpoint) ? 'settings.endpoint_configured' : 'settings.endpoint_unconfigured')"
              aria-hidden="true"
            />
            <span class="endpoint-meta">
              <span class="endpoint-name">{{ endpoint.id }}</span>
              <span v-if="extractEndpointHost(endpoint.api_base)" class="endpoint-host">{{ extractEndpointHost(endpoint.api_base) }}</span>
            </span>
          </button>
          <IconButton
            :text="t('common.delete')"
            size="small"
            class="endpoint-delete"
            :disabled="saving"
            @click="endpointFormRemove(index)"
          >
            <template #icon>
              <Delete :size="14" class="endpoint-delete-icon" />
            </template>
          </IconButton>
        </div>
        <p v-if="!filteredEndpoints.length" class="endpoint-no-match">
          {{ t('settings.endpoint_no_match') }}
        </p>
      </div>
    </aside>

    <section class="endpoint-detail">
      <div v-if="!['edit', 'add'].includes(endpointFormStatus)" class="endpoint-empty-guide">
        <div class="empty-guide-icon" aria-hidden="true">
          <Api :size="24" />
        </div>
        <h3 class="empty-guide-title">{{ t('settings.endpoint_empty_title') }}</h3>
        <p class="empty-guide-desc">{{ t('settings.endpoint_empty_desc') }}</p>
        <p class="empty-guide-hint">{{ t('settings.endpoint_empty_hint') }}</p>
        <a-button type="primary" :disabled="saving" @click="addNewEndpoint">
          <template #icon><Plus :size="14" /></template>
          {{ t('settings.add_endpoint') }}
        </a-button>
      </div>

      <div v-show="['edit', 'add'].includes(endpointFormStatus)" class="endpoint-editor-panel">
        <header class="editor-header">
          <div class="editor-header-identity">
            <span class="editor-mode-pill" :class="`mode-${endpointFormStatus}`">
              {{ t(endpointFormStatus === 'add' ? 'settings.endpoint_mode_add' : 'settings.endpoint_mode_edit') }}
            </span>
            <h3 class="editor-endpoint-title">{{ endpointForm.id || '—' }}</h3>
          </div>
          <a-button size="small" :disabled="saving" @click="closeEditor">
            {{ t('settings.cancel_endpoint_edit') }}
          </a-button>
        </header>

        <a-form layout="vertical" :disabled="saving" class="endpoint-form">
          <div class="form-group-block">
            <div class="form-group-heading">{{ t('settings.endpoint_section_connection') }}</div>
            <div class="form-grid-two">
              <a-form-item :label="t('settings.endpoint_id')" :required="true">
                <a-input v-model:value="endpointForm.id" />
              </a-form-item>
              <a-form-item :label="t('settings.endpoint_type')">
                <a-select v-model:value="endpointForm.endpoint_type" :options="[
                  { label: t('settings.endpoint_type_default'), value: 'default' },
                  { label: 'OpenAI', value: 'openai' },
                  { label: 'OpenAI Azure', value: 'openai_azure' },
                  { label: 'Anthropic', value: 'anthropic' },
                  { label: 'Anthropic Vertex', value: 'anthropic_vertex' },
                  { label: 'Anthropic Bedrock', value: 'anthropic_bedrock' },
                ]" />
              </a-form-item>
            </div>
            <a-form-item :label="t('settings.api_base')">
              <a-input
                v-model:value="endpointForm.api_base"
                :placeholder="t('settings.endpoint_api_base_placeholder')"
              />
            </a-form-item>
            <a-form-item :label="t('settings.api_key')">
              <a-input-password
                v-model:value="endpointForm.api_key"
                @change="editSecret('api_key')"
                :placeholder="hasSavedSecret('api_key') ? t('settings.saved_secret_placeholder') : ''"
              />
              <a-typography-text v-if="hasSavedSecret('api_key')" type="secondary" class="saved-secret-hint">
                {{ t('settings.saved_secret_hint') }}
              </a-typography-text>
            </a-form-item>
          </div>

          <div class="form-group-block">
            <div class="form-group-heading">{{ t('settings.endpoint_section_limits') }}</div>
            <div class="form-grid-three">
              <a-form-item label="RPM">
                <a-input-number v-model:value="endpointForm.rpm" :min="0" class="full-width-number" />
              </a-form-item>
              <a-form-item label="TPM">
                <a-input-number v-model:value="endpointForm.tpm" :min="0" class="full-width-number" />
              </a-form-item>
              <a-form-item :label="t('settings.concurrent_requests')">
                <a-input-number v-model:value="endpointForm.concurrent_requests" :min="1" class="full-width-number" />
              </a-form-item>
            </div>
          </div>

          <div class="form-group-block form-group-cloud">
            <button
              type="button"
              class="cloud-disclosure-toggle"
              :aria-expanded="showCloudAdvanced"
              @click="toggleCloudAdvanced"
            >
              <Down :size="13" class="cloud-chevron" :class="{ collapsed: !showCloudAdvanced }" />
              <span>{{ t('settings.endpoint_section_cloud') }}</span>
            </button>
            <div v-show="showCloudAdvanced" class="cloud-fields">
              <a-form-item
                :label="t('settings.region')"
                :required="['anthropic_vertex', 'anthropic_bedrock'].includes(endpointForm.endpoint_type)"
              >
                <a-input v-model:value="endpointForm.region" />
              </a-form-item>
              <a-form-item
                :label="t('settings.credentials')"
                :required="['anthropic_vertex', 'anthropic_bedrock'].includes(endpointForm.endpoint_type)"
              >
                <a-textarea
                  v-model:value="endpointForm.credentials"
                  @change="editSecret('credentials')"
                  :placeholder="hasSavedSecret('credentials') ? t('settings.saved_secret_placeholder') : t('settings.credentials_placeholder')"
                  :auto-size="{ minRows: 3, maxRows: 7 }"
                />
              </a-form-item>
            </div>
          </div>
        </a-form>

        <div class="editor-action-bar">
          <a-button
            :disabled="saving"
            :loading="availableModelsState.listing"
            @click="availableModelsState.list"
          >
            <template #icon><Refresh :size="14" /></template>
            {{ t('settings.list_models') }}
          </a-button>
          <a-space>
            <a-button :disabled="saving" @click="closeEditor">
              {{ t('settings.cancel_endpoint_edit') }}
            </a-button>
            <a-button type="primary" :loading="saving" :disabled="saving" @click="props.saveSettings()">
              {{ t('settings.save') }}
            </a-button>
          </a-space>
        </div>

        <a-modal v-model:open="availableModelsState.modalOpen" :title="t('settings.available_models')">
          <a-table :dataSource="availableModelsState.availableModels" :columns="availableModelsState.columns"
            :rowSelection="{ selectedRowKeys: availableModelsState.selectedModel, onChange: availableModelsState.onSelectChange }"
            :pagination="availableModelsState.pagination" @change="availableModelsState.handleTableChange">
          </a-table>
          <template #footer>
            <a-flex justify="space-between" gap="small">
              <a-space>
                <a-button @click="availableModelsState.selectAll">
                  {{ t('settings.select_all') }}
                </a-button>
                <a-button @click="availableModelsState.selectedModel = []"
                  :disabled="!availableModelsState.selectedModel.length">
                  {{ t('settings.clear') }}
                </a-button>
              </a-space>
              <a-button type="primary" @click="availableModelsState.addToCustomModels"
                :loading="saving" :disabled="!availableModelsState.selectedModel.length || saving">
                {{ t('settings.add_to_custom_models') }}
              </a-button>
            </a-flex>
          </template>
        </a-modal>

        <ModelEndpointTest
          :endpoint="endpointForm"
          :backend="testBackend"
          :active="!!endpointFormStatus"
          editable-model
          select-backend
        />
      </div>
    </section>
  </div>
</template>

<style scoped>
.endpoint-workbench {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.endpoint-master {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
  min-width: 0;
}

.endpoint-master-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.endpoint-count {
  font-size: 12px;
  font-weight: 500;
  color: var(--vv-text-tertiary);
}

.endpoint-search-wrap {
  min-width: 0;
}

.search-prefix-icon {
  color: var(--vv-text-tertiary);
}

.endpoint-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
  max-height: 540px;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-right: 2px;
}

.endpoint-row {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  border-radius: var(--vv-radius-xs);
  border: 1px solid transparent;
  transition: background-color 140ms var(--ease-out), border-color 140ms var(--ease-out);
}

.endpoint-row:hover {
  background: var(--vv-bg-hover);
}

.endpoint-row.is-selected {
  background: var(--vv-accent-soft);
  border-color: color-mix(in srgb, var(--vv-accent) 32%, transparent);
}

.endpoint-select {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 8px;
  border: 0;
  background: transparent;
  color: var(--vv-text);
  text-align: left;
  cursor: pointer;
}

.endpoint-select:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.endpoint-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
  background: transparent;
  border: 1.5px solid var(--vv-border-strong);
}

.endpoint-status-dot.is-configured {
  background: var(--vv-success);
  border-color: var(--vv-success);
}

.endpoint-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 1px;
}

.endpoint-name {
  display: block;
  min-width: 0;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--vv-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.endpoint-row.is-selected .endpoint-name {
  color: var(--vv-accent-strong);
  font-weight: 600;
}

.endpoint-host {
  display: block;
  min-width: 0;
  font-family: var(--vv-font-mono);
  font-size: 11px;
  line-height: 1.3;
  color: var(--vv-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.endpoint-delete {
  flex-shrink: 0;
  margin-right: 4px;
  opacity: 0.45;
  transition: opacity 140ms var(--ease-out), color 140ms var(--ease-out);
}

.endpoint-row:hover .endpoint-delete,
.endpoint-row.is-selected .endpoint-delete,
.endpoint-delete:focus-within {
  opacity: 1;
}

.endpoint-delete-icon {
  color: var(--vv-text-tertiary);
  transition: color 140ms var(--ease-out);
}

.endpoint-delete:hover .endpoint-delete-icon {
  color: var(--vv-danger);
}

.endpoint-no-match {
  margin: 18px 0;
  text-align: center;
  font-size: 12.5px;
  color: var(--vv-text-tertiary);
}

.endpoint-detail {
  min-width: 0;
}

.endpoint-empty-guide {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 56px 28px;
  border: 1px dashed var(--vv-border-strong);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.empty-guide-icon {
  width: 44px;
  height: 44px;
  border-radius: var(--vv-radius-sm);
  display: grid;
  place-items: center;
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
  margin-bottom: 14px;
}

.empty-guide-title {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
  color: var(--vv-text);
}

.empty-guide-desc {
  margin: 0 0 8px;
  max-width: 440px;
  font-size: 13px;
  line-height: 1.65;
  color: var(--vv-text-secondary);
}

.empty-guide-hint {
  margin: 0 0 18px;
  font-size: 12px;
  color: var(--vv-text-tertiary);
}

.endpoint-editor-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--vv-border-subtle);
}

.editor-header-identity {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.editor-mode-pill {
  flex-shrink: 0;
  padding: 2px 9px;
  border-radius: var(--vv-radius-pill);
  font-size: 11.5px;
  font-weight: 500;
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.editor-mode-pill.mode-add {
  background: var(--vv-success-soft);
  color: var(--vv-success);
}

.editor-endpoint-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--vv-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.endpoint-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.endpoint-form :deep(.ant-form-item) {
  margin-bottom: 12px;
}

.endpoint-form :deep(.ant-form-item:last-child) {
  margin-bottom: 0;
}

.form-group-block {
  padding: 14px 16px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
}

.form-group-heading {
  margin-bottom: 12px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--vv-text-secondary);
}

.form-grid-two {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.form-grid-three {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.full-width-number {
  width: 100%;
}

.saved-secret-hint {
  display: block;
  margin-top: 4px;
  font-size: 12px;
}

.form-group-cloud {
  padding: 10px 16px;
  background: var(--vv-bg-subtle);
}

.cloud-disclosure-toggle {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: color 140ms var(--ease-out);
}

.cloud-disclosure-toggle:hover {
  color: var(--vv-text);
}

.cloud-chevron {
  flex-shrink: 0;
  transition: transform 160ms var(--ease-out);
}

.cloud-chevron.collapsed {
  transform: rotate(-90deg);
}

.cloud-fields {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--vv-border-subtle);
}

.editor-action-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

@media (max-width: 960px) {
  .endpoint-workbench {
    grid-template-columns: 1fr;
  }

  .endpoint-list {
    max-height: 240px;
  }
}

@media (max-width: 640px) {
  .form-grid-two,
  .form-grid-three {
    grid-template-columns: 1fr;
  }
}
</style>
