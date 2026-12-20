<script setup>
import { ref, reactive, onBeforeMount } from "vue"
import { Help, BookOpen, Communication, OpenExternal, DocDetail, Info } from '@/icons'
import { useI18n } from 'vue-i18n'
import { storeToRefs } from 'pinia'
import TextOutput from "@/components/TextOutput.vue"
import LogModal from "@/components/help/LogModal.vue"
import { useUserSettingsStore } from '@/stores/userSettings'
import { websiteBase } from '@/utils/common'
import { officialSiteAPI } from '@/api/remote'

const { t } = useI18n()
const userSettingsStore = useUserSettingsStore()
const { language } = storeToRefs(userSettingsStore)
const updateInfo = reactive({
  updatable: false,
  version: '',
  download_url: '',
  release_date: '',
  release_notes: '',
})

onBeforeMount(async () => {
  try {
    const res = await officialSiteAPI('get_update_info', {})
    if (res?.status === 200 && res.data) {
      updateInfo.updatable = res.data.updatable
      updateInfo.version = res.data.version
      updateInfo.release_date = res.data.release_date
      updateInfo.release_notes = res.data.release_notes
    }
  } catch {
    // Offline or unreachable update endpoint should not block header rendering.
  }
})

const openAboutVectorVein = ref(false)
const openUpdateInfo = ref(false)
const openLogModal = ref(false)
</script>

<template>
  <a-dropdown placement="bottomRight" :trigger="['click']">
    <button
      type="button"
      class="header-utility-btn vv-pressable"
      :title="t('components.layout.helpDropdown.help')"
      :aria-label="t('components.layout.helpDropdown.help')"
    >
      <Help :size="16" />
      <span v-if="updateInfo.updatable" class="help-update-dot" aria-hidden="true" />
    </button>

    <template #overlay>
      <a-menu class="header-dropdown-menu">
        <a-menu-item key="document">
          <template #icon><BookOpen :size="14" /></template>
          <a :href="`${websiteBase}/help/docs/introduction`" target="_blank" rel="noopener noreferrer">
            {{ t('components.layout.helpDropdown.documentation') }}
          </a>
        </a-menu-item>

        <a-menu-item key="slack">
          <template #icon><Communication :size="14" /></template>
          <a
            href="https://join.slack.com/t/vectorveinhq/shared_invite/zt-1vit9yh0n-CPhrqdA5zZVEHHyW75qkQA"
            target="_blank"
            rel="noopener noreferrer"
          >
            Slack
          </a>
        </a-menu-item>

        <a-menu-item v-if="updateInfo.updatable" key="/update" @click="openUpdateInfo = true">
          <template #icon><OpenExternal :size="14" /></template>
          <span>{{ t('components.layout.helpDropdown.update_available') }}</span>
          <span class="help-new-pill">New</span>
        </a-menu-item>

        <a-menu-divider />

        <a-menu-item key="/log" @click="openLogModal = true">
          <template #icon><DocDetail :size="14" /></template>
          {{ t('components.layout.helpDropdown.view_logs') }}
        </a-menu-item>

        <a-menu-item key="/about" @click="openAboutVectorVein = true">
          <template #icon><Info :size="14" /></template>
          {{ t('components.layout.helpDropdown.about_vectorvein') }}
        </a-menu-item>
      </a-menu>
    </template>
  </a-dropdown>

  <a-modal :open="openUpdateInfo" :footer="null" @cancel="openUpdateInfo = false">
    <template #title>
      <a href="https://github.com/AndersonBY/vector-vein/releases" target="_blank" rel="noopener noreferrer">
        {{ t('components.layout.helpDropdown.new_version', {
          version: updateInfo.version,
          releaseDatetime: updateInfo.release_date ? new Date(updateInfo.release_date).toLocaleString() : '',
        }) }}
      </a>
    </template>
    <TextOutput :text="updateInfo.release_notes?.[language] || ''" :showCopy="false" />
  </a-modal>

  <a-modal
    :title="t('components.layout.helpDropdown.about_vectorvein')"
    :open="openAboutVectorVein"
    :footer="null"
    @cancel="openAboutVectorVein = false"
  >
    <TextOutput :text="t('components.layout.helpDropdown.about_vectorvein_description')" :showCopy="false" />
  </a-modal>

  <LogModal
    v-model:open="openLogModal"
    :title="t('components.layout.helpDropdown.view_logs')"
    @close="openLogModal = false"
  />
</template>

<style scoped>
.header-utility-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: var(--vv-radius-sm);
  background: transparent;
  color: var(--vv-text-secondary);
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .header-utility-btn:hover {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
  }
}

.help-update-dot {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--vv-success);
  box-shadow: 0 0 0 2px var(--vv-bg-surface);
}

.help-new-pill {
  display: inline-flex;
  align-items: center;
  margin-left: 8px;
  padding: 1px 6px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-success-soft);
  color: var(--vv-success);
  font-size: 11px;
  font-weight: 600;
}
</style>
