<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { message, theme } from 'ant-design-vue'
import { InboxOut } from '@/icons'
import { settingAPI } from '@/api/user'

const { t } = useI18n()
const { token } = theme.useToken()
const tr = key => t(`settings.desktop_window.${key}`)

const open = ref(false)
const trayAvailable = ref(true)
const remember = ref(false)
const submittingAction = ref('')
const submitting = computed(() => Boolean(submittingAction.value))

const openDialog = payload => {
  trayAvailable.value = Boolean(payload?.tray_available)
  remember.value = false
  submittingAction.value = ''
  open.value = true
  return true
}

const choose = async action => {
  if (submitting.value || !['cancel', 'tray', 'exit'].includes(action)) return
  if (action === 'tray' && !trayAvailable.value) return
  const shouldRemember = action !== 'cancel' && Boolean(remember.value)
  submittingAction.value = action
  try {
    const response = await settingAPI('resolve_close_prompt', {
      action,
      remember: shouldRemember,
    })
    if (response?.status === 200) {
      open.value = false
      if (shouldRemember && typeof window !== 'undefined' && typeof CustomEvent === 'function') {
        window.dispatchEvent?.(new CustomEvent('vectorvein:window-setting-changed'))
      }
      return
    }
    if (typeof response?.data?.tray_available === 'boolean') {
      trayAvailable.value = response.data.tray_available
    }
    message.error(tr(action === 'tray' ? 'minimize_failed' : 'close_dialog_failed'))
  } catch {
    message.error(tr(action === 'tray' ? 'minimize_failed' : 'close_dialog_failed'))
  } finally {
    submittingAction.value = ''
  }
}

onMounted(() => {
  if (typeof window !== 'undefined') {
    window.__vectorveinRequestClose = openDialog
  }
})

onBeforeUnmount(() => {
  if (typeof window !== 'undefined' && window.__vectorveinRequestClose === openDialog) {
    delete window.__vectorveinRequestClose
  }
})
</script>

<template>
  <a-modal
    :open="open"
    :title="tr('close_dialog_title')"
    :width="440"
    centered
    :closable="!submitting"
    :mask-closable="!submitting"
    :keyboard="!submitting"
    :footer="null"
    class="desktop-close-modal"
    @cancel="choose('cancel')">
    <div
      class="desktop-close-body"
      :style="{
        '--close-text': token.colorText,
        '--close-secondary': token.colorTextSecondary,
        '--close-surface': token.colorFillQuaternary,
        '--close-border': token.colorBorderSecondary,
      }">
      <div v-if="trayAvailable" class="close-hints">
        <p class="close-hint-primary">{{ tr('close_dialog_tray_hint') }}</p>
        <p class="close-hint-secondary">{{ tr('close_dialog_exit_hint') }}</p>
      </div>
      <div v-else class="close-hints">
        <p class="close-hint-primary">{{ tr('close_dialog_unavailable') }}</p>
      </div>

      <label class="close-remember-box">
        <a-checkbox v-model:checked="remember" :disabled="submitting">
          <span class="close-remember-text">{{ tr('close_dialog_remember') }}</span>
        </a-checkbox>
      </label>

      <div class="close-actions">
        <a-button :disabled="submitting" @click="choose('cancel')">
          {{ tr('close_dialog_cancel') }}
        </a-button>
        <a-button
          danger
          :type="trayAvailable ? 'default' : 'primary'"
          :loading="submittingAction === 'exit'"
          :disabled="submitting"
          @click="choose('exit')">
          {{ tr('close_dialog_exit') }}
        </a-button>
        <a-button
          v-if="trayAvailable"
          type="primary"
          :loading="submittingAction === 'tray'"
          :disabled="submitting"
          @click="choose('tray')">
          <template #icon><InboxOut :size="15" /></template>
          {{ tr('close_dialog_tray') }}
        </a-button>
      </div>
    </div>
  </a-modal>
</template>

<style scoped>
.desktop-close-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-top: 4px;
}

.close-hints {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.close-hints p {
  margin: 0;
  font-size: 14px;
  line-height: 1.65;
}

.close-hint-primary {
  color: var(--close-text);
}

.close-hint-secondary {
  color: var(--close-secondary);
}

.close-remember-box {
  display: flex;
  align-items: center;
  padding: 10px 12px;
  border: 1px solid var(--close-border);
  border-radius: 8px;
  background: var(--close-surface);
  cursor: pointer;
}

.close-remember-text {
  color: var(--close-secondary);
  font-size: 13px;
  line-height: 1.5;
}

.close-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

.close-actions :deep(.ant-btn) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
</style>
