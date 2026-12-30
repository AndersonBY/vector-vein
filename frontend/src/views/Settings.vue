<script setup>
import { ref, reactive, toRaw, onBeforeMount, computed } from "vue"
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import {
  More,
  FolderOpen,
  Mail,
  Remind,
  Robot,
  Search,
  CubeFive,
  Acoustic,
  Microphone,
  MenuFoldOne,
  KeyboardOne,
  MenuUnfoldOne,
  DatabaseNetworkPoint,
  Api,
  LayoutFive,
} from '@/icons'
import { storeToRefs } from 'pinia'
import { useUserSettingsStore } from '@/stores/userSettings'
import { useModelCatalogStore } from '@/stores/modelCatalog'
import EndpointSettings from "@/components/settings/EndpointSettings.vue"
import ShortcutSettings from '@/components/settings/ShortcutSettings.vue'
import LLMTabsSettings from "@/components/settings/LLMTabsSettings.vue"
import EmbeddingTabsSettings from "@/components/settings/EmbeddingTabsSettings.vue"
import TTSSettings from "@/components/settings/TTSSettings.vue"
import { getChatModelOptions } from '@/utils/common'
import { CHAT_PROVIDER_LABEL_MAP } from '@/utils/modelProviders'
import { hashObject } from "@/utils/util"
import { settingAPI } from "@/api/user"
import TaskAgentApprovalSettings from '@/components/settings/TaskAgentApprovalSettings.vue'
import ModelPreferenceSettings from '@/components/settings/ModelPreferenceSettings.vue'
import { MODEL_PREFERENCES, validModelPair } from '@/utils/modelPreferences'
import { deepCopy } from '@/utils/util'
import CustomLLMSettings from "@/components/settings/CustomLLMSettings.vue"
import NotificationSettings from '@/components/settings/NotificationSettings.vue'
import DesktopWindowSettings from '@/components/settings/DesktopWindowSettings.vue'

import IconButton from '@/components/IconButton.vue'
import RerankSettings from '@/components/settings/RerankSettings.vue'
import VekaiSettings from '@/components/settings/VekaiSettings.vue'
import { validRerankSelection } from '@/components/settings/retrievalSettings'

const { t } = useI18n()
const loading = ref(true)
const loadError = ref(false)

const userSettings = useUserSettingsStore()
const modelCatalogStore = useModelCatalogStore()
const { theme } = storeToRefs(userSettings)
const componentTheme = computed(() => theme.value == 'default' ? 'light' : 'dark')

const chatModelOptions = ref(getChatModelOptions())

const settingForm = reactive({
  id: 1,
  data: {}
})

const savedSettingsHash = ref('')
const savedShortcutsHash = ref('')
const endpointEditor = ref(null)
const endpointDraftDirty = ref(false)
const unsavedChanges = computed(() => !loading.value && !loadError.value &&
  (endpointDraftDirty.value || hashObject(settingForm.data) !== savedSettingsHash.value))
onBeforeRouteLeave(() => !unsavedChanges.value || window.confirm(t('settings.leave_unsaved_confirm')))

const loadSettings = async () => {
  loading.value = true
  loadError.value = false

  try {
    const defaultSettingsResp = await settingAPI('get_default_settings')
    const res = await settingAPI('get', {})

    userSettings.setSetting(res.data)

    const userData = res.data.data || {}
    settingForm.id = res.data.id
    settingForm.data = deepCopy({ ...defaultSettingsResp.data, ...userData })
    settingForm.data.llm_settings ||= {}
    settingForm.data.llm_settings.embedding_backends ||= {}
    settingForm.data.llm_settings.rerank_backends ||= {}
    settingForm.data.knowledge_retrieval ||= {}
    settingForm.data.knowledge_retrieval.rerank ||= { provider: '', model: '' }
    settingForm.data.model_preferences ||= {}
    settingForm.data.task_agent_approval ||= { model_provider: '', model: '' }
    settingForm.data.notifications ||= { enabled: false, language: 'zh-CN' }

    // Merge API settings from response
    if (res.data.api) {
      settingForm.data.api = {
        ...settingForm.data.api,
        ...res.data.api
      }
    }

    // Set default API settings if not present
    if (!settingForm.data.api) {
      settingForm.data.api = {
        enabled: true,
        host: '127.0.0.1',
        port: 8787,
        current_url: ''
      }
    }

    savedSettingsHash.value = hashObject(settingForm.data)
    savedShortcutsHash.value = hashObject(settingForm.data.shortcuts || {})
  } catch (error) {
    console.error('Failed to load settings:', error)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

onBeforeMount(loadSettings)

const selectFolder = async (settingsKey) => {
  try {
    const selectedFolder = await window.pywebview.api.open_folder_dialog(
      settingForm.data[settingsKey]
    )
    if (!selectedFolder) {
      return
    }
    settingForm.data[settingsKey] = selectedFolder
  } catch (error) {
    console.error(error)
  }
}

const saving = ref(false)
const saveSetting = async (updateShortcuts = false) => {
  if (saving.value) return false
  if (!validPreferences.value) {
    selectedKeys.value = ['model_preferences']
    message.error(t('components.model_picker.invalid_preferences'))
    return false
  }
  if (!validRerankSelection(settingForm.data.llm_settings?.rerank_backends, settingForm.data.knowledge_retrieval?.rerank)) {
    selectedKeys.value = ['rerank_models']
    message.error(t('settings.rerank_invalid'))
    return false
  }
  const pendingEndpoints = endpointEditor.value?.prepareSave()
  if (pendingEndpoints === false) {
    selectedKeys.value = ['endpoints']
    return false
  }
  saving.value = true
  try {
    const original = deepCopy(toRaw(settingForm.data))
    const submitted = deepCopy(toRaw(settingForm))
    if (pendingEndpoints) submitted.data.llm_settings.endpoints = pendingEndpoints
    const response = await settingAPI('update', { ...submitted, update_shortcuts: updateShortcuts === true ||
      hashObject(submitted.data.shortcuts || {}) !== savedShortcutsHash.value })
    if (response.status !== 200) throw new Error(response.msg || t('components.model_picker.settings_save_failed'))
    const saved = response.data || submitted
    userSettings.setSetting(saved)
    modelCatalogStore.setPayloadFromSettings(saved)
    message.success(t('settings.save_success'))
    chatModelOptions.value = getChatModelOptions()
    savedSettingsHash.value = hashObject(saved.data)
    savedShortcutsHash.value = hashObject(submitted.data.shortcuts || {})
    for (const [key, value] of Object.entries(saved.data)) {
      if (hashObject({ value: settingForm.data[key] }) === hashObject({ value: original[key] })) settingForm.data[key] = deepCopy(value)
    }
    endpointEditor.value?.markSaved()
    endpointDraftDirty.value = false
    return true
  } catch (error) {
    message.error(error.message || t('components.model_picker.settings_save_failed'))
    return false
  } finally {
    saving.value = false
  }
}

const preferenceOptions = computed(() => {
  // Use the settings draft so newly enabled models can be assigned before saving.
  const backends = settingForm.data.llm_settings?.backends || {}
  const options = Object.entries(backends).filter(([key]) => key !== 'local').map(([key, backend]) => ({
    value: key, label: CHAT_PROVIDER_LABEL_MAP[key] || key, children: Object.entries(backend.models || {}).filter(([, model]) => model.enabled !== false).map(([value, model]) => ({value, label: model.id || value})),
  })).filter(provider => provider.children.length)
  for (const [family, models] of Object.entries(settingForm.data.custom_llms || {})) {
    const children = models.filter(model => backends.local?.models?.[model]?.enabled !== false).map(value => ({ value, label: value }))
    if (children.length) options.push({ value: '_local__' + family, label: family, children })
  }
  return options.map(provider => ({...provider, value: provider.value.startsWith('_local__') ? provider.value : CHAT_PROVIDER_LABEL_MAP[provider.value] || provider.value}))
})
const validPreferences = computed(() => [...MODEL_PREFERENCES.map(key => settingForm.data.model_preferences?.[key]), settingForm.data.task_agent_approval].every(value => {
  return !value || (!value.model && !value.model_provider) || validModelPair(preferenceOptions.value, value.model_provider, value.model)
}))
const selectedKeys = ref([['model_preferences', 'notifications', 'desktop', 'embedding_models', 'rerank_models'].includes(useRoute().query.section) ? useRoute().query.section : 'endpoints'])
const collapsed = ref(false)
const sidebarHover = ref(false)
const onCollapse = (switchToCollapsed) => {
  collapsed.value = switchToCollapsed
}
const menuClick = async ({ key }) => {
  selectedKeys.value = [key]
}

const navGroups = [
  {
    key: 'models',
    items: [
      { key: 'endpoints', labelKey: 'settings.endpoints', icon: DatabaseNetworkPoint },
      { key: 'llms', labelKey: 'settings.llms', icon: Robot },
      { key: 'model_preferences', labelKey: 'components.model_picker.preferences_title', icon: Robot },
      { key: 'custom_llms', labelKey: 'settings.custom_llms', icon: Robot },
      { key: 'embedding_models', labelKey: 'settings.embedding_models', icon: CubeFive },
      { key: 'rerank_models', labelKey: 'settings.rerank_models', icon: CubeFive },
    ],
  },
  {
    key: 'media_and_tools',
    items: [
      { key: 'asr', labelKey: 'settings.asr', icon: Microphone },
      { key: 'tts', labelKey: 'settings.tts', icon: Acoustic },
      { key: 'web_search', labelKey: 'settings.web_search', icon: Search },
      { key: 'api', labelKey: 'settings.api_settings', icon: Api },
      { key: 'email', labelKey: 'settings.email_settings', icon: Mail },
    ],
  },
  {
    key: 'desktop_and_app',
    items: [
      { key: 'shortcut', labelKey: 'settings.shortcut_settings', icon: KeyboardOne },
      { key: 'notifications', labelKey: 'settings.notifications', icon: Remind },
      { key: 'desktop', labelKey: 'settings.desktop_window.title', icon: LayoutFive },
      { key: 'other', labelKey: 'settings.other', icon: More },
    ],
  },
]

const activeNavItem = computed(() => {
  const currentKey = selectedKeys.value[0]
  for (const group of navGroups) {
    const match = group.items.find(item => item.key === currentKey)
    if (match) return match
  }
  return navGroups[0].items[0]
})

const websiteDomainOptions = [
  { label: 'vectorvein.ai', value: 'vectorvein.ai' },
  { label: 'vectorvein.com', value: 'vectorvein.com' },
]

</script>

<template>
  <div class="main-container" :class="{ 'is-collapsed': collapsed }">
    <div class="settings-shell">
      <aside class="settings-rail custom-scrollbar" :aria-label="t('components.layout.basicHeader.setting')">
        <nav class="settings-nav">
          <div v-for="(group, groupIndex) in navGroups" :key="group.key" class="nav-group">
            <div v-if="groupIndex > 0" class="nav-group-divider" aria-hidden="true" />
            <button
              v-for="item in group.items"
              :key="item.key"
              type="button"
              :class="['settings-nav-item', 'vv-pressable', { 'is-active': selectedKeys[0] === item.key }]"
              :title="t(item.labelKey)"
              :aria-current="selectedKeys[0] === item.key ? 'page' : undefined"
              @click="menuClick({ key: item.key })"
            >
              <component :is="item.icon" :size="16" class="nav-item-icon" />
              <span class="nav-item-label">{{ t(item.labelKey) }}</span>
            </button>
          </div>
        </nav>

        <div class="rail-footer">
          <IconButton
            size="small"
            :text="t(collapsed ? 'settings.expand_menu' : 'settings.collapse_menu')"
            @click="onCollapse(!collapsed)"
          >
            <template #icon>
              <MenuFoldOne v-if="collapsed" :size="16" />
              <MenuUnfoldOne v-else :size="16" />
            </template>
          </IconButton>
        </div>
      </aside>

      <div class="settings-main">
        <div class="settings-toolbar" :class="{ 'has-unsaved': unsavedChanges }">
          <div class="toolbar-heading">
            <component :is="activeNavItem.icon" :size="16" class="toolbar-heading-icon" />
            <span class="toolbar-heading-title">{{ t(activeNavItem.labelKey) }}</span>
          </div>
          <div class="toolbar-actions">
            <div v-if="unsavedChanges" class="toolbar-status">
              <span class="unsaved-dot" aria-hidden="true" />
              <a-typography-text type="secondary" role="status" class="unsaved-text">
                {{ t('settings.unsaved_notice') }}
              </a-typography-text>
            </div>
            <a-button type="primary" :loading="saving" :disabled="loading || !unsavedChanges" @click="saveSetting()">
              {{ t('settings.save') }}
            </a-button>
          </div>
        </div>

        <div class="settings-content custom-scrollbar">
          <div v-if="loading" class="settings-state settings-loading-state" role="status" aria-live="polite">
            <div class="settings-state-icon" aria-hidden="true">
              <DatabaseNetworkPoint :size="22" />
            </div>
            <a-spin size="small" />
            <h2>{{ t('settings.loading_config') }}</h2>
            <p>{{ t('settings.loading_config_hint') }}</p>
          </div>

          <div v-else-if="loadError" class="settings-state settings-error-state" role="alert">
            <div class="settings-state-icon is-error" aria-hidden="true">
              <Api :size="22" />
            </div>
            <h2>{{ t('settings.loading_failed') }}</h2>
            <p>{{ t('settings.loading_failed_hint') }}</p>
            <a-button type="primary" @click="loadSettings">{{ t('settings.retry_loading') }}</a-button>
          </div>

          <template v-else>
          <a-card v-show="selectedKeys == 'desktop'" :bordered="false" class="settings-section" :title="t('settings.desktop_window.title')">
            <DesktopWindowSettings v-if="!loading && selectedKeys[0] === 'desktop'" />
          </a-card>

          <a-card v-show="selectedKeys == 'notifications'" :bordered="false" class="settings-section" :title="t('settings.notifications')">
            <NotificationSettings v-if="!loading" v-model="settingForm.data.notifications" />
          </a-card>

          <a-card v-show="selectedKeys == 'endpoints'" :bordered="false" class="settings-section" :title="t('settings.endpoints')">
            <EndpointSettings
              ref="endpointEditor"
              :saving="saving"
              :save-settings="saveSetting"
              @dirty="endpointDraftDirty = $event"
              v-if="settingForm.data?.llm_settings?.endpoints && settingForm.data.llm_settings?.backends.local"
              v-model:endpoints="settingForm.data.llm_settings.endpoints"
              v-model:localModels="settingForm.data.llm_settings.backends.local"
              v-model:modelFamilyMap="settingForm.data.custom_llms"
            />
          </a-card>

          <a-card v-show="selectedKeys == 'llms'" :bordered="false" class="settings-section" :title="t('settings.llms')">
            <LLMTabsSettings
              v-if="settingForm.data.llm_settings?.backends && settingForm.data.llm_settings?.endpoints"
              v-model="settingForm.data.llm_settings.backends"
              :endpoints="settingForm.data.llm_settings.endpoints"
            />
          </a-card>

          <a-card v-show="selectedKeys == 'model_preferences'" :bordered="false" class="settings-section" :title="t('components.model_picker.preferences_title')">
            <ModelPreferenceSettings
              v-if="!loading"
              v-model="settingForm.data.model_preferences"
              :options="preferenceOptions"
              :backends="settingForm.data.llm_settings?.backends || {}"
            />
            <a-form layout="vertical" v-if="!loading && settingForm.data.workflow">
              <a-form-item :label="t('settings.workflow_tool_call_data_generate_model')">
                <a-cascader style="width: 100%;" v-model:value="settingForm.data.workflow.tool_call_data_generate_model" :options="chatModelOptions" />
              </a-form-item>
            </a-form>
            <TaskAgentApprovalSettings v-if="!loading" v-model="settingForm.data.task_agent_approval" :options="preferenceOptions" />
          </a-card>

          <a-card v-show="selectedKeys == 'custom_llms'" :bordered="false" class="settings-section" :title="t('settings.custom_llms')">
            <a-skeleton v-if="loading" active />
            <CustomLLMSettings
              v-else
              v-model:localModels="settingForm.data.llm_settings.backends.local"
              v-model:modelFamilyMap="settingForm.data.custom_llms"
              :endpoints="settingForm.data.llm_settings.endpoints"
            />
          </a-card>

          <a-card v-show="selectedKeys == 'embedding_models'" :bordered="false" class="settings-section" :title="t('settings.embedding_models')">
            <template #extra><VekaiSettings v-if="!loading" v-model="settingForm.data" kind="embedding" /></template>
            <EmbeddingTabsSettings
              v-if="settingForm.data.llm_settings?.embedding_backends && settingForm.data.llm_settings?.endpoints"
              v-model="settingForm.data.llm_settings.embedding_backends"
              :endpoints="settingForm.data.llm_settings.endpoints"
            />
          </a-card>

          <a-card v-show="selectedKeys == 'rerank_models'" :bordered="false" class="settings-section" :title="t('settings.rerank_models')">
            <template #extra><VekaiSettings v-if="!loading" v-model="settingForm.data" kind="rerank" /></template>
            <RerankSettings
              v-if="!loading"
              v-model:backends="settingForm.data.llm_settings.rerank_backends"
              v-model:selection="settingForm.data.knowledge_retrieval.rerank"
              :endpoints="settingForm.data.llm_settings.endpoints || []"
            />
          </a-card>

          <a-card v-show="selectedKeys == 'asr'" :bordered="false" class="settings-section" :title="t('settings.asr')">
            <template v-if="settingForm.data.asr">
            <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
              <a-form-item :label="t('settings.provider_for_asr')">
                <a-select v-model:value="settingForm.data.asr.provider" :options="[{ label: 'OpenAI', value: 'openai' }]" />
              </a-form-item>
            </a-form>
            <a-tabs tab-position="left">
              <a-tab-pane key="openai" tab="OpenAI">
                <a-flex vertical justify="center" gap="middle">
                  <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
                    <a-form-item>
                      <template #label>
                        <a-typography-text style="text-wrap: wrap;">
                          {{ t('settings.asr_openai_setting_same_as_llm') }}
                        </a-typography-text>
                      </template>
                      <a-checkbox v-model:checked="settingForm.data.asr.openai.same_as_llm" />
                    </a-form-item>
                    <a-form-item v-if="!settingForm.data.asr.openai.same_as_llm" :label="t('settings.openai_api_base')">
                      <a-input v-model:value="settingForm.data.asr.openai.api_base" />
                    </a-form-item>
                    <a-form-item v-if="!settingForm.data.asr.openai.same_as_llm" :label="t('settings.openai_api_key')">
                      <a-input-password v-model:value="settingForm.data.asr.openai.api_key" />
                    </a-form-item>
                    <a-form-item v-if="!settingForm.data.asr.openai.same_as_llm" :label="t('common.model')">
                      <a-input v-model:value="settingForm.data.asr.openai.model" />
                    </a-form-item>
                  </a-form>
                </a-flex>
              </a-tab-pane>
            </a-tabs>
            </template>
          </a-card>

          <a-card v-show="selectedKeys == 'tts'" :bordered="false" class="settings-section" :title="t('settings.tts')">
            <TTSSettings v-model="settingForm.data.tts" />
          </a-card>

          <a-card v-show="selectedKeys == 'web_search'" :bordered="false" class="settings-section" :title="t('settings.web_search')">
            <a-tabs tab-position="left">
              <a-tab-pane key="jina.ai" tab="jina.ai">
                <a-flex vertical justify="center" gap="middle">
                  <a-alert message="jina.ai" type="info">
                    <template #description>
                      <a-typography-link style="text-align: center;" target="_blank" href="https://jina.ai/reader/">
                        https://jina.ai/reader/
                      </a-typography-link>
                    </template>
                  </a-alert>
                  <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
                    <a-form-item label="jina.ai API Key">
                      <a-input-password v-model:value="settingForm.data.web_search.jinaai.api_key" />
                    </a-form-item>
                  </a-form>
                </a-flex>
              </a-tab-pane>
              <a-tab-pane key="deepseek" tab="DeepSeek">
                <a-flex vertical justify="center" gap="middle">
                  <a-alert :message="t('settings.deepseek_search_title')" type="info">
                    <template #description>
                      <p>{{ t('settings.deepseek_search_hint') }}</p>
                      <a-typography-link target="_blank" href="https://api-docs.deepseek.com/zh-cn/guides/search/">
                        {{ t('settings.deepseek_search_docs') }}
                      </a-typography-link>
                    </template>
                  </a-alert>
                  <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
                    <a-form-item :label="t('settings.deepseek_search_endpoint')" :extra="t('settings.deepseek_search_endpoint_hint')">
                      <a-input v-model:value="settingForm.data.web_search.deepseek.endpoint" />
                    </a-form-item>
                    <a-form-item label="API Key">
                      <a-input-password v-model:value="settingForm.data.web_search.deepseek.api_key" />
                    </a-form-item>
                  </a-form>
                </a-flex>
              </a-tab-pane>
            </a-tabs>
          </a-card>

          <a-card v-show="selectedKeys == 'api'" :bordered="false" class="settings-section" :title="t('settings.api_settings')">
            <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
              <a-form-item :label="t('settings.api_enabled')">
                <a-switch v-model:checked="settingForm.data.api.enabled" />
              </a-form-item>

              <a-form-item :label="t('settings.api_host')">
                <a-input v-model:value="settingForm.data.api.host" :disabled="!settingForm.data.api.enabled" class="vv-mono" />
              </a-form-item>

              <a-form-item :label="t('settings.api_port')">
                <a-input-number
                  v-model:value="settingForm.data.api.port"
                  :min="1024"
                  :max="65535"
                  :disabled="!settingForm.data.api.enabled"
                  class="vv-tabular"
                  style="width: 100%;"
                />
              </a-form-item>

              <a-form-item :label="t('settings.api_current_url')" v-if="settingForm.data.api.current_url">
                <a-typography-text copyable class="vv-mono">
                  {{ settingForm.data.api.current_url }}
                </a-typography-text>
              </a-form-item>

              <a-alert :message="t('settings.api_restart_notice')" type="info" show-icon style="margin-top: 16px;" />
            </a-form>
          </a-card>

          <a-card v-show="selectedKeys == 'email'" :bordered="false" class="settings-section" :title="t('settings.email_settings')">
            <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
              <a-form-item :label="t('settings.email_user')">
                <a-input v-model:value="settingForm.data.email.user" />
              </a-form-item>

              <a-form-item :label="t('settings.email_password')">
                <a-input-password v-model:value="settingForm.data.email.password" />
              </a-form-item>

              <a-form-item :label="t('settings.email_smtp_host')">
                <a-input v-model:value="settingForm.data.email.smtp_host" />
              </a-form-item>

              <a-form-item :label="t('settings.email_smtp_port')">
                <a-input-number v-model:value="settingForm.data.email.smtp_port" class="vv-tabular" />
              </a-form-item>

              <a-form-item :label="t('settings.email_smtp_ssl')">
                <a-switch v-model:checked="settingForm.data.email.smtp_ssl" />
              </a-form-item>
            </a-form>
          </a-card>

          <a-card v-if="selectedKeys == 'shortcut'" :bordered="false" class="settings-section" :title="t('settings.shortcut_settings')">
            <ShortcutSettings v-model="settingForm.data.shortcuts" />
          </a-card>

          <a-card v-show="selectedKeys == 'other'" :bordered="false" class="settings-section" :title="t('settings.other')">
            <a-form :label-col="{ span: 8 }" :wrapper-col="{ span: 16 }">
              <a-form-item :label="t('settings.website_domain')">
                <a-select v-model:value="settingForm.data.website_domain" :options="websiteDomainOptions" style="width: 100%;" />
              </a-form-item>

              <a-form-item :label="t('settings.pexels_api_key')">
                <a-input-password v-model:value="settingForm.data.pexels_api_key" />
              </a-form-item>

              <a-form-item :label="t('settings.stable_diffusion_base_url')">
                <a-input v-model:value="settingForm.data.stable_diffusion_base_url" />
              </a-form-item>

              <a-form-item :label="t('settings.stability_key')">
                <a-input-password v-model:value="settingForm.data.stability_key" />
              </a-form-item>

              <a-form-item :label="t('settings.use_system_proxy')">
                <a-checkbox v-model:checked="settingForm.data.use_system_proxy" />
              </a-form-item>

              <a-form-item :label="t('settings.skip_ssl_verification')">
                <a-checkbox v-model:checked="settingForm.data.skip_ssl_verification" />
              </a-form-item>

              <a-form-item :label="t('settings.output_folder')">
                <div class="directory-picker">
                  <span class="directory-path" :title="settingForm.data.output_folder">{{ settingForm.data.output_folder }}</span>
                  <IconButton :text="t('settings.select_folder')" @click="selectFolder('output_folder')"><template #icon><FolderOpen /></template></IconButton>
                </div>
              </a-form-item>

              <a-form-item :label="t('settings.log_path')">
                <div class="directory-picker">
                  <span class="directory-path" :title="settingForm.data.log_path">{{ settingForm.data.log_path }}</span>
                  <IconButton :text="t('settings.select_folder')" @click="selectFolder('log_path')"><template #icon><FolderOpen /></template></IconButton>
                </div>
              </a-form-item>

              <a-form-item :label="t('settings.data_path')">
                <div class="directory-picker">
                  <span class="directory-path" :title="settingForm.data.data_path">{{ settingForm.data.data_path }}</span>
                  <IconButton :text="t('settings.select_folder')" @click="selectFolder('data_path')"><template #icon><FolderOpen /></template></IconButton>
                </div>
              </a-form-item>
            </a-form>
          </a-card>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.main-container {
  background-color: var(--vv-bg-canvas);
  color: var(--vv-text);
  height: calc(100vh - var(--vv-header-height, 56px));
  overflow: hidden;
}

.settings-shell {
  display: flex;
  align-items: stretch;
  gap: 24px;
  max-width: 1320px;
  height: 100%;
  margin: 0 auto;
  padding: 18px 24px;
  box-sizing: border-box;
  overflow: hidden;
}

.settings-rail {
  width: 220px;
  flex: 0 0 220px;
  height: 100%;
  overflow-y: auto;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  padding: 8px;
  background: var(--vv-bg-surface);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  box-shadow: var(--vv-shadow-xs);
  transition: width 180ms var(--ease-out), flex-basis 180ms var(--ease-out);
}

.settings-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-group-divider {
  height: 1px;
  margin: 6px 8px;
  background: var(--vv-border-subtle);
}

.settings-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 34px;
  padding: 0 10px;
  border: none;
  border-radius: var(--vv-radius-sm);
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
}

.nav-item-icon {
  flex-shrink: 0;
  color: var(--vv-text-tertiary);
  transition: color 140ms var(--ease-out);
}

.nav-item-label {
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (hover: hover) and (pointer: fine) {
  .settings-nav-item:hover:not(.is-active) {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
  }

  .settings-nav-item:hover:not(.is-active) .nav-item-icon {
    color: var(--vv-text-secondary);
  }
}

.settings-nav-item.is-active {
  background: var(--vv-accent-soft);
  color: var(--vv-text);
}

.settings-nav-item.is-active .nav-item-icon {
  color: var(--vv-accent);
}

.rail-footer {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--vv-border-subtle);
  display: flex;
  justify-content: flex-end;
}

.is-collapsed .settings-rail {
  width: 54px;
  flex-basis: 54px;
  padding: 8px 6px;
}

.is-collapsed .settings-nav-item {
  justify-content: center;
  padding: 0;
}

.is-collapsed .nav-item-label {
  display: none;
}

.is-collapsed .rail-footer {
  justify-content: center;
}

.settings-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.settings-toolbar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 18px;
  margin: 0 0 14px;
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
  border: 1px solid var(--vv-border);
  box-shadow: var(--vv-shadow-xs);
  transition: border-color 160ms var(--ease-out), box-shadow 160ms var(--ease-out);
}

.settings-toolbar.has-unsaved {
  border-color: var(--vv-border-focus);
  box-shadow: var(--vv-shadow-sm);
}

.toolbar-heading {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.toolbar-heading-icon {
  flex-shrink: 0;
  color: var(--vv-accent);
}

.toolbar-heading-title {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--vv-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

.toolbar-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 10px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-warning-soft);
  min-width: 0;
}

.unsaved-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--vv-warning);
  flex-shrink: 0;
}

.unsaved-text {
  font-size: 12.5px;
  color: var(--vv-warning);
}

.settings-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-right: 4px;
  padding-bottom: 24px;
}

.settings-state {
  min-height: 360px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 48px 24px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  background: var(--vv-bg-surface);
  box-shadow: var(--vv-shadow-xs);
  text-align: center;
}

.settings-state-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  color: var(--vv-accent);
  background: var(--vv-accent-soft);
}

.settings-state-icon.is-error {
  color: var(--vv-danger);
  background: var(--vv-danger-soft);
}

.settings-state h2 {
  margin: 0;
  color: var(--vv-text);
  font-size: 16px;
  font-weight: 600;
}

.settings-state p {
  max-width: 360px;
  margin: -4px 0 4px;
  color: var(--vv-text-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.settings-section {
  background: var(--vv-bg-surface);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  box-shadow: var(--vv-shadow-xs);
}

.settings-section :deep(.ant-card-head) {
  padding: 16px 22px 14px;
  min-height: auto;
  border-bottom: 1px solid var(--vv-border-subtle);
  background: transparent;
}

.settings-section :deep(.ant-card-head-title) {
  padding: 0;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--vv-text);
}

.settings-section :deep(.ant-card-extra) {
  padding: 0;
}

.settings-section :deep(.ant-card-body) {
  padding: 20px 22px 22px;
}

.directory-picker {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  width: 100%;
  padding: 4px 8px 4px 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-surface);
}

.directory-path {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--vv-font-mono);
  font-size: 12.5px;
  color: var(--vv-text-secondary);
}

@media (max-width: 860px) {
  .settings-shell {
    gap: 14px;
    padding: 12px 12px;
  }

  .settings-rail {
    width: 54px;
    flex-basis: 54px;
    padding: 8px 6px;
  }

  .settings-nav-item {
    justify-content: center;
    padding: 0;
  }

  .nav-item-label {
    display: none;
  }

  .rail-footer {
    justify-content: center;
  }
}
</style>
