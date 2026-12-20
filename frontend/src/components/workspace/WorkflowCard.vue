<script setup>
import { computed } from "vue"
import { useI18n } from 'vue-i18n'
import { BranchTwo, More, Copy, Delete, Star, Time } from '@/icons'
import AuthorComponent from "@/components/AuthorComponent.vue"

const props = defineProps({
  id: {
    type: String,
    required: false,
    default: "",
  },
  title: {
    type: String,
    required: true,
  },
  tags: {
    type: Array,
    required: true,
    default: () => [],
  },
  images: {
    type: Array,
    required: false,
    default: () => [],
  },
  brief: {
    type: String,
    required: false,
    default: "",
  },
  author: {
    type: [Object, Boolean],
    required: false,
    default: false,
  },
  datetime: {
    type: [String, Boolean],
    required: false,
    default: false,
  },
  forks: {
    type: [Number, Boolean],
    required: false,
    default: 0,
  },
  extra: {
    type: [Object, Boolean],
    required: false,
    default: false,
  },
  starred: {
    type: [Boolean, undefined],
    required: false,
    default: undefined,
  },
  loading: {
    type: Boolean,
    required: false,
    default: false,
  },
})

const emit = defineEmits(['star', 'clone', 'delete'])

const { t } = useI18n()

const coverImage = computed(() => (
  Array.isArray(props.images) && props.images.length > 0 ? props.images[0] : ''
))

const briefSummary = computed(() => {
  if (!props.brief) return ''
  return String(props.brief)
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[#>*`_~]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
})

const hasFooter = computed(() => Boolean(props.author || props.datetime || typeof props.forks === 'number'))
</script>

<template>
  <a-spin :spinning="loading" wrapper-class-name="workflow-card-spin">
    <article :id="id || undefined" class="workflow-card vv-surface-card">
      <div v-if="coverImage" class="workflow-card-cover">
        <img :src="coverImage" :alt="title" loading="lazy" />
      </div>

      <div class="workflow-card-body">
        <div class="workflow-card-header">
          <h3 class="workflow-card-title" :title="title">
            {{ title }}
          </h3>

          <div
            v-if="typeof starred !== 'undefined' || extra"
            class="workflow-card-actions"
            @click.stop.prevent
          >
            <a-tooltip
              v-if="typeof starred !== 'undefined'"
              :title="starred
                ? t('workspace.workflowSpace.delete_from_fast_access')
                : t('workspace.workflowSpace.add_to_fast_access')"
            >
              <button
                type="button"
                class="card-action-btn vv-pressable"
                :class="{ 'is-starred': starred }"
                :aria-label="starred
                  ? t('workspace.workflowSpace.delete_from_fast_access')
                  : t('workspace.workflowSpace.add_to_fast_access')"
                :aria-pressed="starred"
                @click.stop.prevent="emit('star')"
              >
                <Star :theme="starred ? 'filled' : 'outline'" :size="15" />
              </button>
            </a-tooltip>

            <a-dropdown v-if="extra" placement="bottomRight" :trigger="['click']">
              <a-tooltip :title="t('common.action')">
                <button
                  type="button"
                  class="card-action-btn vv-pressable"
                  :aria-label="t('common.action')"
                  @click.stop.prevent
                >
                  <More :size="16" />
                </button>
              </a-tooltip>
              <template #overlay>
                <a-menu>
                  <a-menu-item key="clone" @click="emit('clone', id)">
                    <Copy :size="14" />
                    {{ t('workspace.workflowSpace.clone_workflow') }}
                  </a-menu-item>
                  <a-menu-item key="delete" @click="emit('delete', id)">
                    <a-typography-text type="danger">
                      <Delete :size="14" />
                      {{ t('common.delete') }}
                    </a-typography-text>
                  </a-menu-item>
                </a-menu>
              </template>
            </a-dropdown>
          </div>
        </div>

        <p v-if="briefSummary" class="workflow-card-brief">
          {{ briefSummary }}
        </p>

        <div v-if="tags && tags.length > 0" class="workflow-card-tags">
          <a-tag
            v-for="(tag, index) in tags"
            :key="tag.tid || index"
            :color="tag.color"
            :bordered="false"
            class="workflow-tag-chip"
          >
            {{ tag.title }}
          </a-tag>
        </div>

        <footer v-if="hasFooter" class="workflow-card-footer">
          <AuthorComponent
            v-if="author"
            :author="author"
            fontColor="var(--vv-text-secondary)"
            class="workflow-card-author"
          />

          <span v-if="datetime" class="meta-item vv-tabular">
            <Time :size="13" class="meta-icon" />
            <span>{{ datetime }}</span>
          </span>

          <span v-if="typeof forks === 'number'" class="meta-item vv-tabular">
            <BranchTwo :size="13" class="meta-icon" />
            <span>{{ forks >= 10 ? forks : '<10' }}</span>
          </span>
        </footer>
      </div>
    </article>
  </a-spin>
</template>

<style scoped>
.workflow-card-spin {
  height: 100%;
  display: block;
}

:deep(.ant-spin-container) {
  height: 100%;
}

.workflow-card {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 168px;
  overflow: hidden;
  cursor: pointer;
  background: var(--vv-bg-surface);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-md);
  box-shadow: var(--vv-shadow-xs);
  transition: border-color 160ms var(--ease-out),
    box-shadow 160ms var(--ease-out),
    transform 160ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .workflow-card:hover {
    border-color: var(--vv-border-strong);
    box-shadow: var(--vv-shadow-sm);
    transform: translateY(-1px);
  }
}

.workflow-card:active {
  transform: scale(0.99);
}

.workflow-card-cover {
  width: 100%;
  height: 120px;
  overflow: hidden;
  background: var(--vv-bg-subtle);
  border-bottom: 1px solid var(--vv-border-subtle);
  flex-shrink: 0;
}

.workflow-card-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.workflow-card-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  min-width: 0;
}

.workflow-card-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.workflow-card-title {
  margin: 0;
  flex: 1;
  min-width: 0;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.01em;
  color: var(--vv-text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}

.workflow-card-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
  margin-top: -2px;
  margin-right: -4px;
}

.card-action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  border-radius: var(--vv-radius-xs);
  background: transparent;
  color: var(--vv-text-tertiary);
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .card-action-btn:hover {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
  }
}

.card-action-btn.is-starred {
  color: var(--vv-warning);
}

.workflow-card-brief {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--vv-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.workflow-card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.workflow-tag-chip {
  margin: 0;
  font-size: 11.5px;
  line-height: 20px;
  border-radius: var(--vv-radius-xs);
}

.workflow-card-footer {
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--vv-border-subtle);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.workflow-card-author {
  min-width: 0;
}

.workflow-card-author :deep(.author-avatar) {
  width: 22px;
  height: 22px;
  font-size: 11px;
}

.workflow-card-author :deep(.author-nickname) {
  font-size: 12.5px;
  font-weight: 500;
}

.meta-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--vv-text-tertiary);
  white-space: nowrap;
}

.meta-icon {
  flex-shrink: 0;
}
</style>
