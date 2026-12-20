<script setup>
defineProps({
  title: { type: String, required: true },
  description: { type: String, default: '' },
})
</script>

<template>
  <header class="workspace-page-header">
    <div class="page-heading">
      <h1 class="page-title">{{ title }}</h1>
      <p v-if="description" class="page-description">
        {{ description }}
      </p>
    </div>
    <div v-if="$slots.actions" class="page-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.workspace-page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px 24px;
  padding: 4px 0 18px;
  border-bottom: 1px solid var(--vv-border);
  margin-bottom: 20px;
}

.page-heading {
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.3;
  color: var(--vv-text);
}

.page-description {
  margin: 5px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--vv-text-secondary);
}

.page-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
