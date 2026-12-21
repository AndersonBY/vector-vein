<script setup>
import { computed, onBeforeMount, watch, h } from 'vue'
import zhCN from 'ant-design-vue/es/locale/zh_CN'
import enUS from 'ant-design-vue/es/locale/en_US'
import { theme, Spin } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from "vue-router"
import { storeToRefs } from 'pinia'
import { useUserSettingsStore } from '@/stores/userSettings'
import { initTheme, setTheme } from '@/utils/theme'
import LoadingElement from "@/components/LoadingElement.vue"
import DesktopCloseModal from "@/components/DesktopCloseModal.vue"

const { locale } = useI18n({ useScope: "global" })
const router = useRouter()

const userSettings = useUserSettingsStore()
const { theme: userTheme } = storeToRefs(userSettings)

// Apply cached locale and theme synchronously so frame 0 matches user preferences.
locale.value = userSettings.language
initTheme(userSettings.theme)

onBeforeMount(async () => {
  // Expose router to window for python usage immediately.
  window.router = router

  // Only wait when in production mode
  if (import.meta.env.PROD) {
    while (!window.pywebview?.api) {
      await new Promise((resolve) => setTimeout(resolve, 25))
    }
  }
  await userSettings.init()
  locale.value = userSettings.language
  setTheme(userSettings.theme)
})

watch(userTheme, (nextTheme) => {
  setTheme(nextTheme)
})

const antDesignLocale = computed(() => {
  const languageMap = {
    'zh-CN': zhCN,
    'en-US': enUS,
  }
  return languageMap[userSettings.language]
})

const themeMap = {
  default: theme.defaultAlgorithm,
  dark: theme.darkAlgorithm,
  compact: theme.compactAlgorithm,
}

const customTheme = computed(() => {
  const isDark = userTheme.value === 'dark'
  return {
    token: {
      colorPrimary: isDark ? '#28c5e5' : '#0ea5c6',
      colorLink: isDark ? '#28c5e5' : '#0ea5c6',
      colorLinkHover: isDark ? '#58d5ee' : '#0284a8',
      colorTextBase: isDark ? '#f1f5f9' : '#0f172a',
      colorBgContainer: isDark ? '#13171d' : '#ffffff',
      colorBgElevated: isDark ? '#191f27' : '#ffffff',
      colorBgLayout: isDark ? '#0d1014' : '#f6f8fa',
      colorBorder: isDark ? 'rgba(255, 255, 255, 0.14)' : 'rgba(15, 23, 42, 0.12)',
      colorBorderSecondary: isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(15, 23, 42, 0.07)',
      borderRadius: 8,
      controlHeight: 34,
      fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', Roboto, sans-serif",
    },
    algorithm: themeMap[userTheme.value] || theme.defaultAlgorithm,
  }
})

Spin.setDefaultIndicator({
  indicator: h(LoadingElement),
})
</script>

<template>
  <a-config-provider :locale="antDesignLocale" :theme="customTheme">
    <router-view :class="`theme-${userTheme}`" />
    <DesktopCloseModal />
  </a-config-provider>
</template>

<style>
.theme-dark .ant-menu.ant-menu-dark,
.theme-dark .ant-layout .ant-layout-sider {
  background-color: var(--vv-bg-surface);
}

.ant-tour.ant-tour-primary .ant-tour-inner {
  background-color: #0284a8;
}

.ant-tour.ant-tour-primary .ant-tour-arrow::before {
  background: #0284a8;
}

.ant-popover-inner-content p:last-child {
  margin-bottom: 0px;
}

.custom-hljs pre code.hljs {
  display: block;
  overflow-x: auto;
  padding: 1em;
}

.custom-hljs code.hljs {
  padding: 3px 5px;
}

.custom-hljs .hljs {
  background: #161b22;
  color: #e6edf3;
}

.markdown-body .highlight pre,
.markdown-body pre {
  padding: 0 !important;
}

.markdown {
  line-height: 1.85;
  font-size: 0.96rem;
}

.markdown-body {
  user-select: text;
}

.markdown-body .code-block .header {
  background-color: #1c222b;
  display: flex;
  justify-content: space-between;
  color: #cbd5e1;
  padding: 8px 14px;
  border-top-left-radius: var(--vv-radius-sm);
  border-top-right-radius: var(--vv-radius-sm);
}

.markdown-body .code-block .header .copy-container .ant-typography {
  margin-bottom: 0;
}

.markdown-body .code-block code {
  border-radius: 0;
}

.markdown-body .code-block .ant-typography-copy {
  color: #e2e8f0;
}

.slick-dots {
  position: relative;
  height: auto;
}

.slick-slide img {
  border: 4px solid var(--vv-bg-surface);
  display: block;
  margin: auto;
  max-width: 80%;
  max-height: 60vh;
}

.slick-arrow {
  display: none !important;
}

.slick-thumb {
  bottom: 0px;
}

.slick-thumb li {
  width: 60px;
  height: 45px;
}

.slick-thumb li img {
  width: 100%;
  height: 100%;
  filter: grayscale(100%);
  display: block;
}

.slick-thumb li.slick-active img {
  filter: grayscale(0%);
}

.no-header-bottom-line.ant-card>.ant-card-head {
  border-bottom: none;
}

.no-header-bottom-line.ant-card>.ant-card-body {
  padding-top: 0;
}

.ant-btn>.vv-icon+span,
.ant-btn>span+.vv-icon {
  margin-inline-start: 6px;
}
</style>
