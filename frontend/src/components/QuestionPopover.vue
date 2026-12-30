<script setup>
import { ref } from "vue"
import { Help, Share } from '@/icons'

const props = defineProps({
  contents: {
    type: Array,
    required: false,
    default: () => {
      return []
    },
  },
  fixedWidth: {
    type: Boolean,
    default: true,
  },
  color: {
    type: String,
    default: '#28c5e5',
  },
  size: {
    type: Number,
    default: 14,
  },
})
const open = defineModel('open', { default: false })
const overlayClassName = ref(['question-popover'])
if (props.fixedWidth) overlayClassName.value.push('question-popover-fixed-width')
</script>

<template>
  <a-popover v-model:open="open" :overlayClassName="(overlayClassName).join(' ')">
    <template #content>
      <template v-for="content in props.contents" :key="content">
        <a-typography-paragraph v-if="typeof content == 'string'">
          {{ content }}
        </a-typography-paragraph>
        <a-typography-paragraph v-else-if="content.type == 'link'">
          <a-typography-link :href="content.url" target="_blank">
            {{ content.text }}
            <Share />
          </a-typography-link>
        </a-typography-paragraph>
        <div v-else>
          <img v-if="content.type == 'image'" :src="content.url" />
        </div>
      </template>
      <slot></slot>
    </template>
    <Help style="margin: 0 2px;" :size="size" :fill="color" />
  </a-popover>
</template>

<style>
.question-popover-fixed-width.ant-popover {
  max-width: 300px;
}

.question-popover-auto-width.ant-popover {
  max-width: 100%;
}

.question-popover .ant-popover-inner-content .ant-typography:last-child {
  margin-bottom: 0;
}
</style>
