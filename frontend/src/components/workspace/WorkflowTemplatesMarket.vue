<script setup>
import { onBeforeMount, ref, reactive, computed } from "vue"
import { useI18n } from 'vue-i18n'
import { useRouter } from "vue-router"
import { message } from 'ant-design-vue'
import WorkflowCard from '@/components/workspace/WorkflowCard.vue'
import InputSearch from "@/components/InputSearch.vue"
import { formatTime } from '@/utils/util'
import { officialSiteAPI } from '@/api/remote'

const { t } = useI18n()
const router = useRouter()
const tags = ref([])
const tagsOptions = computed(() => [
  {
    label: t('common.all_tags'),
    value: 'all',
  },
  ...tags.value.map(tag => ({
    label: tag.title,
    value: tag.tid,
  })),
])

onBeforeMount(async () => {
  const searchText = router.currentRoute.value.query.search_text
  let searchTextQuery = {}
  if (searchText) {
    searchTextQuery = { search_text: searchText }
    workflowTemplates.searchText = searchText
  }
  const [, tagsResponse] = await Promise.all([
    workflowTemplates.load({ ...searchTextQuery }),
    officialSiteAPI('list_tags', {}),
  ])
  if (tagsResponse.status == 200) {
    tags.value = tagsResponse.data
  }
})

const workflowTemplates = reactive({
  data: [],
  loading: true,
  current: 1,
  pageSize: 24,
  total: 0,
  sorter: {
    field: 'official_order',
    order: 'descend',
  },
  selectTag: 'all',
  selectTagChange: async (value) => {
    if (typeof value !== 'undefined') {
      workflowTemplates.selectTag = value
    }
    workflowTemplates.loading = true
    await workflowTemplates.load({
      page: 1,
      tags: [workflowTemplates.selectTag],
    })
    workflowTemplates.loading = false
  },
  handlePaginationChange: (page, pageSize) => {
    workflowTemplates.load({
      page_size: pageSize,
      page,
    })
  },
  searching: false,
  searchText: '',
  searchWorkflows: async () => {
    workflowTemplates.searching = true
    await workflowTemplates.load({ page: 1, search_text: workflowTemplates.searchText })
    workflowTemplates.searching = false
    await router.push({ query: { ...router.currentRoute.value.query, search_text: workflowTemplates.searchText } })
  },
  clearSearch: async () => {
    workflowTemplates.searching = true
    workflowTemplates.searchText = ''
    await workflowTemplates.load({ page: 1 })
    workflowTemplates.searching = false
    await router.push({ query: { ...router.currentRoute.value.query, search_text: undefined } })
  },
  load: async (params) => {
    workflowTemplates.loading = true
    const res = await officialSiteAPI('list_templates', {
      is_official: true,
      client: 'PC',
      page_size: workflowTemplates.pageSize,
      page: workflowTemplates.current,
      sort_field: workflowTemplates.sorter.field,
      sort_order: workflowTemplates.sorter.order,
      tags: [workflowTemplates.selectTag],
      ...params,
    })
    if (res.status == 200) {
      workflowTemplates.data = res.data.templates.map(item => {
        item.create_time = formatTime(item.create_time)
        item.update_time = formatTime(item.update_time)
        return item
      })
    } else {
      message.error(res.msg)
    }
    workflowTemplates.total = res.data.total
    workflowTemplates.pageSize = res.data.page_size
    workflowTemplates.current = res.data.page
    workflowTemplates.loading = false
  },
})

const navigateToTemplate = async (tid) => {
  await router.push({ name: 'WorkflowTemplate', params: { workflowTemplateId: tid } })
}
</script>

<template>
  <div class="templates-market">
    <div class="templates-toolbar">
      <InputSearch
        v-model="workflowTemplates.searchText"
        @search="workflowTemplates.searchWorkflows"
        @clear-search="workflowTemplates.clearSearch"
      />
      <a-select
        v-if="tagsOptions.length > 10"
        v-model:value="workflowTemplates.selectTag"
        class="tag-select"
        :options="tagsOptions"
        @change="workflowTemplates.selectTagChange"
      />
    </div>

    <div
      v-if="tagsOptions.length > 1 && tagsOptions.length <= 10"
      class="tag-filter-bar"
      role="group"
      :aria-label="t('workspace.workflowSpaceMain.tags_filter')"
    >
      <button
        v-for="option in tagsOptions"
        :key="option.value"
        type="button"
        class="tag-filter-pill vv-pressable"
        :class="{ 'is-active': workflowTemplates.selectTag === option.value }"
        @click="workflowTemplates.selectTagChange(option.value)"
      >
        {{ option.label }}
      </button>
    </div>

    <a-spin :spinning="workflowTemplates.loading">
      <div v-if="workflowTemplates.data.length > 0" class="templates-grid">
        <div
          v-for="template in workflowTemplates.data"
          :key="template.tid"
          class="template-card-item"
          role="button"
          tabindex="0"
          @click="navigateToTemplate(template.tid)"
          @keydown.enter.prevent="navigateToTemplate(template.tid)"
        >
          <WorkflowCard
            :id="template.tid"
            :title="template.title"
            :tags="template.tags"
            :images="template.images"
            :brief="template.brief"
            :author="template.user"
            :forks="false"
          />
        </div>
      </div>

      <div v-if="workflowTemplates.total > workflowTemplates.pageSize" class="pagination-row">
        <a-pagination
          v-model:current="workflowTemplates.current"
          v-model:pageSize="workflowTemplates.pageSize"
          :total="workflowTemplates.total"
          :hideOnSinglePage="true"
          show-less-items
          @change="workflowTemplates.handlePaginationChange"
        />
      </div>
    </a-spin>
  </div>
</template>

<style scoped>
.templates-market {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.templates-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.tag-select {
  width: 200px;
}

.tag-filter-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.tag-filter-pill {
  height: 28px;
  padding: 0 11px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-surface);
  color: var(--vv-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

@media (hover: hover) and (pointer: fine) {
  .tag-filter-pill:hover:not(.is-active) {
    border-color: var(--vv-border-strong);
    color: var(--vv-text);
    background: var(--vv-bg-hover);
  }
}

.tag-filter-pill.is-active {
  border-color: var(--vv-accent);
  background: var(--vv-accent-soft);
  color: var(--vv-accent-strong);
}

.templates-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.template-card-item {
  height: 100%;
  border-radius: var(--vv-radius-md);
}

.pagination-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 20px;
}
</style>
