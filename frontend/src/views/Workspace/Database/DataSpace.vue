<script setup>
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from "vue-router"
import { BookOpen, DatabaseSetting } from '@/icons'
import KnowledgeBaseCatalog from "@/components/workspace/database/KnowledgeBaseCatalog.vue"
import RelationalDatabaseTable from '@/components/workspace/database/RelationalDatabaseTable.vue'
import { getFullUrl } from "@/utils/util"

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const normalizeTab = (tab) => (
  tab === 'relational-database' ? 'relational-database' : 'knowledge-bases'
)

const activeKey = ref(normalizeTab(route.query.tab))

watch(() => route.query.tab, (tab) => {
  activeKey.value = normalizeTab(tab)
})

const tabChange = async (key) => {
  const nextKey = normalizeTab(key)
  activeKey.value = nextKey
  if (route.query.tab !== nextKey) {
    await router.push(getFullUrl(route.path, { tab: nextKey }))
  }
}
</script>

<template>
  <div class="dataspace-shell">
    <header class="dataspace-topbar">
      <div class="dataspace-topbar-inner">
        <div class="dataspace-heading">
          <h1 class="dataspace-title">{{ t('workspace.dataSpace.hero_title') }}</h1>
          <p class="dataspace-subtitle">{{ t('workspace.dataSpace.hero_description') }}</p>
        </div>

        <nav class="dataspace-tabs" role="tablist" :aria-label="t('components.layout.basicHeader.data_space')">
          <button
            type="button"
            role="tab"
            :aria-selected="activeKey === 'knowledge-bases'"
            :class="['dataspace-tab-pill', 'vv-pressable', { 'is-active': activeKey === 'knowledge-bases' }]"
            @click="tabChange('knowledge-bases')"
          >
            <BookOpen :size="15" class="tab-icon" />
            <span>{{ t('knowledgeBase.title') }}</span>
          </button>

          <button
            type="button"
            role="tab"
            :aria-selected="activeKey === 'relational-database'"
            :class="['dataspace-tab-pill', 'vv-pressable', { 'is-active': activeKey === 'relational-database' }]"
            @click="tabChange('relational-database')"
          >
            <DatabaseSetting :size="15" class="tab-icon" />
            <span>{{ t('workspace.dataSpace.relational_database') }}</span>
          </button>
        </nav>
      </div>
    </header>

    <main class="dataspace-canvas">
      <KnowledgeBaseCatalog v-if="activeKey === 'knowledge-bases'" />
      <RelationalDatabaseTable v-else />
    </main>
  </div>
</template>

<style scoped>
.dataspace-shell {
  min-height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
  color: var(--vv-text);
  display: flex;
  flex-direction: column;
}

.dataspace-topbar {
  background: var(--vv-bg-surface);
  border-bottom: 1px solid var(--vv-border);
}

.dataspace-topbar-inner {
  max-width: 1240px;
  margin: 0 auto;
  padding: 20px 28px;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 24px;
}

.dataspace-heading {
  min-width: 0;
}

.dataspace-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--vv-text);
}

.dataspace-subtitle {
  margin: 5px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--vv-text-secondary);
}

.dataspace-tabs {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
  flex-shrink: 0;
}

.dataspace-tab-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 30px;
  padding: 0 13px;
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

.tab-icon {
  flex-shrink: 0;
}

@media (hover: hover) and (pointer: fine) {
  .dataspace-tab-pill:hover:not(.is-active) {
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.dataspace-tab-pill.is-active {
  background: var(--vv-bg-surface);
  color: var(--vv-text);
  box-shadow: var(--vv-shadow-xs);
}

.dataspace-tab-pill.is-active .tab-icon {
  color: var(--vv-accent);
}

.dataspace-canvas {
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 24px 28px 44px;
  flex: 1;
  min-width: 0;
}

@media (max-width: 760px) {
  .dataspace-topbar-inner {
    padding: 16px;
  }

  .dataspace-canvas {
    padding: 16px 16px 32px;
  }
}
</style>
