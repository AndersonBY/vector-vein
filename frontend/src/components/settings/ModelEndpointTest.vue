<script setup>
import { PlayOne } from '@/icons'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { settingAPI } from '@/api/user'
import { useModelEndpointTest } from '@/utils/modelEndpointTest'
import { CHAT_PROVIDER_LABEL_MAP } from '@/utils/modelProviders'

const props = defineProps({
  endpoint: { type: Object, default: null },
  backend: { type: String, default: 'local' },
  modelId: { type: String, default: '' },
  active: { type: Boolean, default: true },
  editableModel: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  selectBackend: { type: Boolean, default: false },
})
const { t } = useI18n()
const modelId = ref(props.modelId)
const backend = ref(props.backend)
const message = ref(props.compact ? 'Hi' : 'Hi!')
watch(() => props.modelId, value => { modelId.value = value })
watch(() => props.backend, value => { backend.value = value })
const backendOptions = computed(() => [
  { value: 'local', label: t('settings.model_test_local_backend') },
  ...['openai', 'anthropic', 'deepseek', 'qwen', 'gemini', 'moonshot', 'zhipuai', 'minimax',
    'mistral', 'yi', 'baichuan', 'groq', 'ernie', 'stepfun', 'xai'].map(value => ({ value, label: CHAT_PROVIDER_LABEL_MAP[value] || value })),
])
const { state, submit } = useModelEndpointTest(() => ({
  endpoint: props.endpoint,
  backend: props.selectBackend ? backend.value : props.backend,
  modelId: props.editableModel ? modelId.value : props.modelId,
  message: message.value,
  active: props.active,
}), settingAPI, t)
</script>

<template>
  <section class="model-endpoint-test" :class="{ compact }" :aria-label="t('settings.test_model_endpoint')">
    <header v-if="!compact" class="model-test-header">
      <a-typography-title :level="5" class="model-test-title">{{ t('settings.test_model_endpoint') }}</a-typography-title>
      <a-typography-paragraph type="secondary" class="model-test-tip">{{ t('settings.model_test_tip') }}</a-typography-paragraph>
    </header>
    <a-divider v-if="compact" />
    <a-form
      :layout="compact ? 'horizontal' : 'vertical'"
      :label-col="compact ? { span: 8 } : undefined"
      :wrapper-col="compact ? { span: 16 } : undefined"
      class="model-test-form"
    >
      <div v-if="!compact && selectBackend && editableModel" class="model-test-grid">
        <a-form-item :label="t('settings.model_test_backend')">
          <a-select v-model:value="backend" :options="backendOptions" />
        </a-form-item>
        <a-form-item :label="t('settings.model_id')">
          <a-input v-model:value="modelId" :placeholder="t('settings.model_id_placeholder')" />
        </a-form-item>
      </div>
      <template v-else>
        <a-form-item v-if="selectBackend" :label="t('settings.model_test_backend')">
          <a-select v-model:value="backend" :options="backendOptions" />
        </a-form-item>
        <a-form-item v-if="!compact || editableModel" :label="t('settings.model_id')">
          <a-input v-if="editableModel" v-model:value="modelId" :placeholder="t('settings.model_id_placeholder')" />
          <a-typography-text v-else>{{ props.modelId }}</a-typography-text>
        </a-form-item>
      </template>
      <a-form-item :label="t('settings.model_test_message')">
        <a-textarea v-model:value="message" :auto-size="{ minRows: 2, maxRows: 4 }" />
      </a-form-item>
      <div class="model-test-actions">
        <a-button class="model-test-button" :loading="state.loading" :disabled="!active || state.loading" @click="submit">
          <template #icon><PlayOne :size="14" /></template>
          {{ t('settings.send_test_request') }}
        </a-button>
      </div>
    </a-form>
    <div class="model-test-result" aria-live="polite" :aria-busy="state.loading">
      <p v-if="state.error" role="alert">{{ state.error }}</p>
      <template v-if="state.completed">
        <strong>{{ t('settings.model_test_response') }}</strong>
        <pre>{{ state.content || t('settings.model_test_empty_response') }}</pre>
        <template v-if="state.reasoningContent">
          <strong>{{ t('settings.model_test_reasoning') }}</strong>
          <pre>{{ state.reasoningContent }}</pre>
        </template>
      </template>
    </div>
  </section>
</template>

<style scoped>
.model-endpoint-test:not(.compact) {
  margin-top: 4px;
  padding: 16px 18px;
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-subtle);
}

.model-endpoint-test.compact {
  margin-top: 16px;
}

.model-test-header {
  margin-bottom: 12px;
}

.model-test-title {
  margin: 0 0 4px !important;
  font-size: 14px !important;
}

.model-test-tip {
  margin-bottom: 0 !important;
  font-size: 12.5px;
}

.model-test-form :deep(.ant-form-item) {
  margin-bottom: 12px;
}

.model-test-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.model-test-actions {
  display: flex;
  align-items: center;
  justify-content: flex-start;
}

.compact .model-test-actions,
.compact .model-test-result {
  margin-left: 33.333333%;
}

.model-test-result {
  margin-top: 12px;
  overflow-wrap: anywhere;
}

.model-test-result pre {
  margin: 6px 0 12px;
  padding: 10px 12px;
  border-radius: var(--vv-radius-sm);
  border: 1px solid var(--vv-border-subtle);
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  white-space: pre-wrap;
  font-family: var(--vv-font-mono);
  font-size: 12.5px;
  line-height: 1.6;
}

.model-test-result [role="alert"] {
  color: var(--vv-danger);
  white-space: pre-wrap;
}

@media (max-width: 640px) {
  .model-test-grid {
    grid-template-columns: 1fr;
  }
}
</style>
