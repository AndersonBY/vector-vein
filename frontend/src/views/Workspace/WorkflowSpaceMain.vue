<script setup>
import { ref, watch } from "vue"
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { User, ViewGridCard } from '@/icons'
import { getFullUrl } from "@/utils/util"
import MyWorkflows from '@/components/workspace/MyWorkflows.vue'
import WorkflowTemplatesMarket from "@/components/workspace/WorkflowTemplatesMarket.vue"

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const normalizeTab = (tab) => (
  tab === 'official-workflow-templates' ? 'official-workflow-templates' : 'my-workflows'
)

const activeKey = ref(normalizeTab(route.query.tab))

watch(
  () => route.query.tab,
  (tab) => {
    activeKey.value = normalizeTab(tab)
  },
)

const tabChange = async (key) => {
  const nextKey = normalizeTab(key)
  activeKey.value = nextKey
  if (route.query.tab !== nextKey) {
    await router.push(getFullUrl(route.path, { tab: nextKey }))
  }
}
</script>

<template>
  <div class="workflow-home">
    <header class="workflow-home-header">
      <div class="workflow-home-heading">
        <h1 class="workflow-home-title">
          {{ activeKey === 'official-workflow-templates'
            ? t('workspace.workflowSpaceMain.official_workflow_template')
            : t('workspace.workflowSpaceMain.my_workflows') }}
        </h1>
        <p class="workflow-home-subtitle">
          {{ t('workspace.workflowSpaceMain.hero_description') }}
        </p>
      </div>

      <div class="workflow-tab-switcher" role="tablist" :aria-label="t('workspace.workflowSpace.workflow_index')">
        <button
          type="button"
          role="tab"
          :aria-selected="activeKey === 'my-workflows'"
          :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'my-workflows' }]"
          @click="tabChange('my-workflows')"
        >
          <User :size="15" class="tab-pill-icon" />
          <span>{{ t('workspace.workflowSpaceMain.my_workflows') }}</span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeKey === 'official-workflow-templates'"
          :class="['tab-pill', 'vv-pressable', { 'is-active': activeKey === 'official-workflow-templates' }]"
          @click="tabChange('official-workflow-templates')"
        >
          <ViewGridCard :size="15" class="tab-pill-icon" />
          <span>{{ t('workspace.workflowSpaceMain.official_workflow_template') }}</span>
        </button>
      </div>
    </header>

    <div class="workflow-home-body">
      <MyWorkflows v-if="activeKey === 'my-workflows'" v-model="activeKey" />
      <WorkflowTemplatesMarket v-else />
    </div>
  </div>
</template>

<style scoped>
.workflow-home {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.workflow-home-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 24px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--vv-border);
}

.workflow-home-heading {
  min-width: 0;
}

.workflow-home-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--vv-text);
}

.workflow-home-subtitle {
  margin: 5px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--vv-text-secondary);
}

.workflow-tab-switcher {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
  flex-shrink: 0;
}

.tab-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 30px;
  padding: 0 12px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;
}

.tab-pill-icon {
  flex-shrink: 0;
}

@media (hover: hover) and (pointer: fine) {
  .tab-pill:hover:not(.is-active) {
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.tab-pill.is-active {
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  box-shadow: var(--vv-shadow-xs);
}

.tab-pill.is-active .tab-pill-icon {
  color: var(--vv-accent);
}

.workflow-home-body {
  min-width: 0;
}
</style>
