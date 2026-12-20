<script setup>
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { useUserSettingsStore } from '@/stores/userSettings'
import SimpleFormItem from '@/components/SimpleFormItem.vue'
import { languageList } from '@/locales'
import { settingAPI } from "@/api/user"

const { t, locale } = useI18n()

const props = defineProps({
  open: {
    type: Boolean,
    default: false,
  },
  settings: {
    type: Object,
    default: () => ({}),
  },
})

const open = ref(props.open)
const settings = ref(props.settings)
const saving = ref(false)

watch(() => props.open, (value) => {
  open.value = value
})

watch(() => props.settings, (value) => {
  settings.value = value
})

const userSettingsStore = useUserSettingsStore()

const saveSettings = async () => {
  saving.value = true
  settings.value.data.initial_setup = true
  await settingAPI('update', settings.value)
  message.success(t('settings.save_success'))
  saving.value = false
  open.value = false
}

const handleLanguageChange = async (value) => {
  userSettingsStore.setLanguage(value)
  await settingAPI('update_config', { key: 'language', value })
}
</script>

<template>
  <a-modal
    v-model:open="open"
    :title="t('layouts.workspaceLayout.initial_setup')"
    :confirm-loading="saving"
    :closable="false"
    :maskClosable="false"
    :width="480"
    :cancelButtonProps="{ style: { display: 'none' } }"
    @ok="saveSettings"
  >
    <div class="initial-setup-body">
      <div class="setup-fields">
        <SimpleFormItem
          type="select"
          v-model="settings.data.website_domain"
          :title="t('settings.website_domain')"
          :description="t('layouts.workspaceLayout.domain_tip')"
          :options="[
            { label: 'vectorvein.ai', value: 'vectorvein.ai' },
            { label: 'vectorvein.com', value: 'vectorvein.com' },
          ]"
        />
        <SimpleFormItem
          type="select"
          v-model="locale"
          :title="t('common.language')"
          :options="Object.entries(languageList).map(([value, label]) => ({ value, label }))"
          @change="handleLanguageChange"
        />
      </div>

      <a-alert
        class="setup-notice"
        :message="t('layouts.workspaceLayout.setting_tip1')"
        :description="t('layouts.workspaceLayout.setting_tip2')"
        type="info"
        show-icon
      />
    </div>
  </a-modal>
</template>

<style scoped>
.initial-setup-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding-top: 8px;
}

.setup-fields {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.setup-notice {
  border-radius: var(--vv-radius-sm);
}
</style>
