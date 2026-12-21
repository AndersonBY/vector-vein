/**
 * @Author: Bi Ying
 * @Date:   2022-12-01 17:43:11
 * @Last Modified by:   Bi Ying
 * @Last Modified time: 2024-07-13 16:40:38
 */
import { defineStore } from "pinia"
import { settingAPI } from "@/api/user"
import { useModelCatalogStore } from "@/stores/modelCatalog"

const safeGetItem = (key) => {
  try {
    if (typeof localStorage !== 'undefined' && typeof localStorage?.getItem === 'function') {
      return localStorage.getItem(key)
    }
  } catch { /* Storage unavailable */ }
  return null
}

const safeSetItem = (key, value) => {
  try {
    if (typeof localStorage !== 'undefined' && typeof localStorage?.setItem === 'function') {
      localStorage.setItem(key, value)
    }
  } catch { /* Storage unavailable */ }
}

const getNavigatorLanguage = () => {
  const raw = typeof navigator !== 'undefined' ? (navigator.language || '') : ''
  if (raw.startsWith('zh')) return 'zh-CN'
  if (raw.startsWith('en')) return 'en-US'
  return 'en-US'
}

const userLanguage = getNavigatorLanguage()

const getVueFlowStyleSettingsFromLocalStoreage = () => {
  const defaultStyleSettings = {
    edge: {
      type: 'default',
      animated: true,
      style: {
        strokeWidth: 3,
        stroke: '#28c5e5',
      },
    },
  }
  try {
    const localStyleSettings = JSON.parse(safeGetItem("userSettings.vueFlowStyleSettings"))
    return localStyleSettings || defaultStyleSettings
  } catch {
    return defaultStyleSettings
  }
}

const getValidLanguage = () => {
  let language = safeGetItem("userSettings.language") || userLanguage || 'zh-CN'
  if (!['zh-CN', 'en-US'].includes(language)) {
    language = import.meta.env?.VITE_APP_DEFAULT_LANG || 'zh-CN'
  }
  return language
}

const getCachedTheme = () => {
  const saved = safeGetItem("userSettings.theme")
  return ['default', 'dark', 'compact'].includes(saved) ? saved : 'default'
}

const getCachedSetting = () => {
  try {
    const parsed = JSON.parse(safeGetItem("userSettings.setting"))
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

const getPopoverRecords = () => {
  try {
    return JSON.parse(safeGetItem("userSettings.popoverRecords")) || {}
  } catch {
    return {}
  }
}

let inFlightSettingsPromise = null
let lastResolvedSettingsResponse = null

export const useUserSettingsStore = defineStore('userSettings', {
  state: () => ({
    theme: getCachedTheme(),
    language: getValidLanguage(),
    setting: getCachedSetting(),
    tourVersion: Number(safeGetItem("userSettings.tourVersion") || 0) || 0,
    vueFlowStyleSettings: getVueFlowStyleSettingsFromLocalStoreage(),
    workflowDisplayPreference: safeGetItem("userSettings.workflowDisplayPreference") || 'card',
    popoverRecords: getPopoverRecords(),
  }),
  actions: {
    setTheme(theme) {
      this.theme = theme
      safeSetItem("userSettings.theme", theme)
    },
    setLanguage(language) {
      this.language = language
      safeSetItem("userSettings.language", language)
    },
    setSetting(setting) {
      this.setting = setting
      safeSetItem("userSettings.setting", JSON.stringify(setting))
    },
    setTourVersion(tourVersion) {
      this.tourVersion = tourVersion
      safeSetItem("userSettings.tourVersion", String(tourVersion))
    },
    setVueFlowStyleSettings(vueFlowStyleSettings) {
      this.vueFlowStyleSettings = vueFlowStyleSettings
      safeSetItem("userSettings.vueFlowStyleSettings", JSON.stringify(this.vueFlowStyleSettings))
    },
    setWorkflowDisplayPreference(workflowDisplayPreference) {
      this.workflowDisplayPreference = workflowDisplayPreference
      safeSetItem("userSettings.workflowDisplayPreference", workflowDisplayPreference)
    },
    popoverShowable(key) {
      return !this.popoverRecords[key]
    },
    setPopoverShown(key) {
      this.popoverRecords[key] = true
      safeSetItem("userSettings.popoverRecords", JSON.stringify(this.popoverRecords))
    },
    async ensureLoaded({ force = false } = {}) {
      if (!force && lastResolvedSettingsResponse) {
        return lastResolvedSettingsResponse
      }
      if (!force && inFlightSettingsPromise) {
        return inFlightSettingsPromise
      }
      const request = settingAPI('get', {}).then((res) => {
        if (!res || !res.data) {
          throw new Error('Empty settings response')
        }
        this.setSetting(res.data)
        useModelCatalogStore().setPayloadFromSettings(res.data)
        if (res.data.language) this.setLanguage(res.data.language)
        if (res.data.theme) this.setTheme(res.data.theme)
        lastResolvedSettingsResponse = res
        return res
      }).finally(() => {
        if (inFlightSettingsPromise === request) {
          inFlightSettingsPromise = null
        }
      })
      inFlightSettingsPromise = request
      return request
    },
    async init() {
      try {
        await this.ensureLoaded()
      } catch (err) {
        console.error("Failed to initialize user settings:", err)
      }
    },
  },
})