<script setup>
import { ref, watch, nextTick, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { Copy, Refresh, Pause, PlayOne } from '@/icons'
import { logAPI } from "@/api/user"

const props = defineProps({
  logId: {
    type: String,
    default: 'default',
  },
  title: {
    type: String,
    default: '',
  },
})

const open = defineModel('open', { default: false })

const { t } = useI18n()
const loading = ref(true)
const refreshing = ref(false)
const error = ref(null)
const logContent = ref('')
const isAutoRefreshing = ref(false)
const logViewportRef = ref(null)
let refreshInterval = null

const scrollToBottom = async () => {
  await nextTick()
  const el = logViewportRef.value
  if (el) {
    el.scrollTop = el.scrollHeight
  }
}

const loadLogContent = async (silent = false) => {
  error.value = null
  if (!silent) refreshing.value = true
  try {
    const response = await logAPI('get_log_content', {
      log_id: props.logId,
    })
    if (response.status === 200) {
      logContent.value = response.data?.content || ''
    } else {
      throw new Error('log_load_failed')
    }
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

const stopAutoRefresh = () => {
  if (refreshInterval) {
    clearInterval(refreshInterval)
    refreshInterval = null
  }
  isAutoRefreshing.value = false
}

const toggleAutoRefresh = () => {
  if (isAutoRefreshing.value) {
    stopAutoRefresh()
  } else {
    isAutoRefreshing.value = true
    refreshInterval = setInterval(async () => {
      await loadLogContent(true)
      await scrollToBottom()
    }, 500)
  }
}

const handleManualRefresh = async () => {
  await loadLogContent(false)
  await scrollToBottom()
}

const copyLogs = async () => {
  if (!logContent.value) return
  try {
    await navigator.clipboard.writeText(logContent.value)
    message.success(t('components.copyButton.copy_success'))
  } catch {
    message.error(t('common.failed'))
  }
}

const resetLogContent = () => {
  logContent.value = ''
  loading.value = true
  refreshing.value = false
  error.value = null
}

watch(() => open.value, async (newValue) => {
  if (newValue) {
    resetLogContent()
    await loadLogContent(false)
    await scrollToBottom()
  } else {
    stopAutoRefresh()
    resetLogContent()
  }
})

function handleClose() {
  open.value = false
  stopAutoRefresh()
  resetLogContent()
}

onUnmounted(() => {
  stopAutoRefresh()
})
</script>

<template>
  <a-modal
    v-model:open="open"
    :title="title"
    :footer="null"
    width="min(960px, 88vw)"
    class="log-modal"
    @cancel="handleClose"
  >
    <div class="log-modal-shell">
      <a-skeleton v-if="loading" active :paragraph="{ rows: 8 }" />

      <a-alert
        v-else-if="error"
        type="warning"
        show-icon
        :message="t('components.help.logModal.load_error')"
      >
        <template #action>
          <a-button size="small" @click="handleManualRefresh">
            <Refresh :size="14" />
            <span>{{ t('common.refresh') }}</span>
          </a-button>
        </template>
      </a-alert>

      <template v-else>
        <div ref="logViewportRef" class="log-modal-content custom-scrollbar">
          <pre class="log-pre vv-mono">{{ logContent }}</pre>
        </div>

        <footer class="log-modal-footer">
          <div class="log-status">
            <span v-if="isAutoRefreshing" class="live-dot" aria-hidden="true" />
            <span v-if="isAutoRefreshing" class="live-label">
              {{ t('components.help.logModal.auto_refresh') }}
            </span>
          </div>

          <div class="log-actions">
            <a-button size="small" :disabled="!logContent" @click="copyLogs">
              <Copy :size="14" />
              <span>{{ t('components.copyButton.click_to_copy') }}</span>
            </a-button>

            <a-button size="small" :loading="refreshing" @click="handleManualRefresh">
              <Refresh :size="14" />
              <span>{{ t('common.refresh') }}</span>
            </a-button>

            <a-button
              size="small"
              :type="isAutoRefreshing ? 'primary' : 'default'"
              @click="toggleAutoRefresh"
            >
              <Pause v-if="isAutoRefreshing" :size="14" />
              <PlayOne v-else :size="14" />
              <span>
                {{ isAutoRefreshing ? t('components.help.logModal.stop_refresh') : t('components.help.logModal.auto_refresh') }}
              </span>
            </a-button>
          </div>
        </footer>
      </template>
    </div>
  </a-modal>
</template>

<style scoped>
.log-modal-shell {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-top: 6px;
}

.log-modal-content {
  height: 62vh;
  max-height: 62vh;
  overflow: auto;
  padding: 14px 16px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
}

.log-pre {
  margin: 0;
  font-family: var(--vv-font-mono);
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--vv-text);
  white-space: pre-wrap;
  word-break: break-word;
  user-select: text;
}

.log-modal-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.log-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 20px;
}

.live-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--vv-success);
}

.live-label {
  font-size: 12.5px;
  color: var(--vv-text-secondary);
}

.log-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
