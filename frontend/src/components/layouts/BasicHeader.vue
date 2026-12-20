<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import {
  Moon,
  Sun,
  ToTop,
  Github,
  Setting,
  ToBottom,
  Translate,
  Robot,
  DatabaseSetting,
  WholeSiteAccelerator,
} from '@/icons'
import { storeToRefs } from 'pinia'
import { useUserSettingsStore } from '@/stores/userSettings'
import logoUrl from '@/assets/logo.svg'
import { getPageTitle } from '@/utils/title'
import { setTheme } from '@/utils/theme'
import { languageList } from '@/locales'
import HelpDropdown from '@/components/layouts/HelpDropdown.vue'
import { settingAPI } from '@/api/user'

const route = useRoute()
const userSettingsStore = useUserSettingsStore()
const { language, setting, theme } = storeToRefs(userSettingsStore)
const { locale, t, te } = useI18n({ useScope: 'global' })

const activeSection = computed(() => route.meta?.headerKey || route.path)
const isSettingsActive = computed(() => route.name === 'settings' || activeSection.value === 'setting')
const isDark = computed(() => theme.value === 'dark')

const handleLanguageChange = async (value) => {
  userSettingsStore.setLanguage(value)
  locale.value = value
  document.title = getPageTitle(te, t, route.meta.title)
  await settingAPI('update_config', { key: 'language', value })
}

const windowPinned = ref(Boolean(setting.value?.window?.on_top))
watch(
  () => setting.value?.window?.on_top,
  (val) => {
    if (typeof val === 'boolean') windowPinned.value = val
  },
)

const toggleWindowPin = async () => {
  windowPinned.value = !windowPinned.value
  const resp = await settingAPI('update_window_setting', { pin_window: windowPinned.value })
  if (resp.status !== 200) {
    message.error(resp.msg)
    windowPinned.value = !windowPinned.value
  }
}

const toggleDarkTheme = async () => {
  const newTheme = theme.value === 'dark' ? 'default' : 'dark'
  userSettingsStore.setTheme(newTheme)
  setTheme(newTheme)
  const resp = await settingAPI('update_config', { key: 'theme', value: newTheme })
  if (resp.status !== 200) {
    message.error(resp.msg)
  }
}

const navItems = computed(() => [
  {
    key: 'task-agent',
    id: 'header-task-agent-button',
    to: { name: 'taskAgentWorkbench' },
    label: t('components.layout.basicHeader.task_agent'),
    icon: Robot,
  },
  {
    key: 'workflow',
    id: 'header-workflow-button',
    to: { name: 'WorkflowSpaceMain' },
    label: t('components.layout.basicHeader.workflow_space'),
    icon: WholeSiteAccelerator,
  },
  {
    key: 'data',
    id: 'header-data-button',
    to: { name: 'DataSpaceMain' },
    label: t('components.layout.basicHeader.data_space'),
    icon: DatabaseSetting,
  },
])
</script>

<template>
  <header class="basic-header">
    <div class="header-left">
      <router-link :to="{ name: 'taskAgentWorkbench' }" class="brand-link" aria-label="VectorVein">
        <img alt="VectorVein" :src="logoUrl" class="brand-logo" />
      </router-link>

      <nav class="workspace-nav" :aria-label="t('components.layout.basicHeader.task_agent')">
        <router-link
          v-for="item in navItems"
          :key="item.key"
          :to="item.to"
          :id="item.id"
          :title="item.label"
          :class="['nav-pill', 'vv-pressable', { 'is-active': activeSection === item.key }]"
        >
          <component :is="item.icon" :size="15" class="nav-pill-icon" />
          <span class="nav-pill-label">{{ item.label }}</span>
        </router-link>
      </nav>
    </div>

    <div class="header-right">
      <a-tooltip :title="t('components.layout.basicHeader.opensource_code')">
        <a
          href="https://github.com/AndersonBY/vector-vein"
          target="_blank"
          rel="noopener noreferrer"
          class="header-utility-btn vv-pressable"
          aria-label="GitHub"
        >
          <Github :size="16" />
        </a>
      </a-tooltip>

      <a-dropdown placement="bottomRight" :trigger="['click']">
        <button
          type="button"
          class="header-lang-btn vv-pressable"
          :title="languageList[language]"
        >
          <Translate :size="15" />
          <span class="header-lang-label">{{ languageList[language] }}</span>
        </button>
        <template #overlay>
          <a-menu :selectedKeys="[language]">
            <a-menu-item
              v-for="value in Object.keys(languageList)"
              :key="value"
              @click="handleLanguageChange(value)"
            >
              {{ languageList[value] }}
            </a-menu-item>
          </a-menu>
        </template>
      </a-dropdown>

      <a-tooltip :title="t('components.layout.basicHeader.setting')">
        <router-link
          :to="{ name: 'settings' }"
          :class="['header-utility-btn', 'vv-pressable', { 'is-active': isSettingsActive }]"
          :aria-label="t('components.layout.basicHeader.setting')"
        >
          <Setting :size="16" />
        </router-link>
      </a-tooltip>

      <HelpDropdown />

      <span class="header-divider" aria-hidden="true" />

      <a-tooltip :title="t('components.layout.basicHeader.theme_dark')">
        <button
          type="button"
          class="header-utility-btn vv-pressable"
          :aria-label="t('components.layout.basicHeader.theme_dark')"
          @click="toggleDarkTheme"
        >
          <Sun v-if="isDark" :size="16" />
          <Moon v-else :size="16" />
        </button>
      </a-tooltip>

      <a-tooltip
        :title="!windowPinned ? t('components.layout.basicHeader.pin_window') : t('components.layout.basicHeader.unpin_window')"
      >
        <button
          type="button"
          :class="['header-utility-btn', 'vv-pressable', { 'is-active': windowPinned }]"
          :aria-label="!windowPinned ? t('components.layout.basicHeader.pin_window') : t('components.layout.basicHeader.unpin_window')"
          @click="toggleWindowPin"
        >
          <ToTop v-if="!windowPinned" :size="16" />
          <ToBottom v-else :size="16" />
        </button>
      </a-tooltip>
    </div>
  </header>
</template>

<style scoped>
.basic-header {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 40;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  height: var(--vv-header-height, 56px);
  padding: 0 18px;
  background: var(--vv-bg-glass);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--vv-border);
  user-select: none;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.brand-link {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 4px;
  border-radius: var(--vv-radius-xs);
  flex-shrink: 0;
}

.brand-logo {
  height: 26px;
  width: auto;
  display: block;
}

.workspace-nav {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
}

.nav-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 30px;
  padding: 0 12px;
  border-radius: 7px;
  color: var(--vv-text-secondary);
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  text-decoration: none;
  white-space: nowrap;
}

@media (hover: hover) and (pointer: fine) {
  .nav-pill:hover:not(.is-active) {
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.nav-pill.is-active {
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  box-shadow: var(--vv-shadow-xs);
}

.nav-pill.is-active .nav-pill-icon {
  color: var(--vv-accent);
}

.nav-pill-icon {
  flex-shrink: 0;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.header-utility-btn,
.header-lang-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 32px;
  border: 1px solid transparent;
  border-radius: var(--vv-radius-sm);
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
}

.header-utility-btn {
  width: 32px;
  padding: 0;
}

.header-lang-btn {
  padding: 0 9px;
}

@media (hover: hover) and (pointer: fine) {
  .header-utility-btn:hover,
  .header-lang-btn:hover {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
  }
}

.header-utility-btn.is-active {
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
}

.header-divider {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--vv-border);
}

@media (max-width: 820px) {
  .basic-header {
    padding: 0 12px;
    gap: 10px;
  }

  .nav-pill {
    padding: 0 9px;
  }

  .nav-pill-label,
  .header-lang-label {
    display: none;
  }

  .header-lang-btn {
    width: 32px;
    padding: 0;
  }
}
</style>
