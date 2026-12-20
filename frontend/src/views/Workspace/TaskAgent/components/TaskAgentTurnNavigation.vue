<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  turns: {
    type: Array,
    default: () => [],
  },
  activeTurnId: {
    type: String,
    default: '',
  },
})

const emit = defineEmits(['select'])
const { t, te, locale } = useI18n()

const tr = (key, zh, en, params = {}) => {
  const fullKey = `workspace.taskAgentSpace.${key}`
  if (te(fullKey)) return t(fullKey, params)
  let text = String(locale.value || '').startsWith('en') ? en : zh
  for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, String(v ?? ''))
  return text
}

const hoveredTurnId = ref('')
const visible = computed(() => Array.isArray(props.turns) && props.turns.length >= 2)
const railHeight = computed(() => Math.max(44, Math.min(256, (props.turns.length - 1) * 20 + 16)))

const tickTop = index => {
  const count = props.turns.length
  if (count <= 1) return railHeight.value / 2
  const padding = 8
  const usable = Math.max(0, railHeight.value - padding * 2)
  return padding + (index / (count - 1)) * usable
}

const turnStatusClass = status => {
  const normalized = String(status || '').toLowerCase()
  if (['failed', 'error', 'cancelled', 'interrupted'].includes(normalized)) return 'is-danger'
  if (['running', 'processing', 'pending'].includes(normalized)) return 'is-running'
  return ''
}

const selectTurn = turnId => {
  if (!turnId) return
  emit('select', turnId)
}
</script>

<template>
  <nav
    v-if="visible"
    class="task-turn-navigation"
    :aria-label="tr('turn_nav_label', '对话轮次导航', 'Conversation turn navigation')"
    :style="{ height: `${railHeight}px` }"
  >
    <div
      v-for="(turn, idx) in turns"
      :key="turn.turnId"
      class="turn-tick-row"
      :style="{ top: `${tickTop(idx)}px` }"
      @mouseenter="hoveredTurnId = turn.turnId"
      @mouseleave="hoveredTurnId = ''"
    >
      <button
        type="button"
        class="turn-tick-btn"
        :class="[
          turnStatusClass(turn.status),
          {
            'is-active': activeTurnId === turn.turnId,
            'is-hovered': hoveredTurnId === turn.turnId,
          },
        ]"
        :aria-label="tr('turn_nav_item', '跳转到第 {index} 轮对话', 'Jump to turn {index}', { index: turn.index ?? idx + 1 })"
        :aria-current="activeTurnId === turn.turnId ? 'location' : undefined"
        @focus="hoveredTurnId = turn.turnId"
        @blur="hoveredTurnId = ''"
        @click="selectTurn(turn.turnId)"
      >
        <span class="turn-tick-bar" aria-hidden="true" />
      </button>

      <div v-if="hoveredTurnId === turn.turnId" class="turn-preview-card" role="tooltip">
        <div class="turn-preview-head">
          <span class="turn-index-badge vv-tabular">#{{ turn.index ?? idx + 1 }}</span>
          <span v-if="turn.status" class="turn-status-pill" :class="turnStatusClass(turn.status)">{{ turn.status }}</span>
        </div>
        <strong class="turn-preview-prompt">{{ turn.prompt }}</strong>
        <p class="turn-preview-reply">
          {{ turn.assistantPreview || tr('turn_nav_no_reply', '等待回复…', 'Waiting for reply…') }}
        </p>
      </div>
    </div>
  </nav>
</template>

<style scoped>
.task-turn-navigation {
  position: absolute;
  top: 52%;
  left: 8px;
  z-index: 18;
  width: 26px;
  transform: translateY(-50%);
}

.turn-tick-row {
  position: absolute;
  left: 0;
  width: 26px;
  height: 16px;
  transform: translateY(-50%);
}

.turn-tick-btn {
  display: flex;
  align-items: center;
  width: 26px;
  height: 16px;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.turn-tick-bar {
  display: block;
  width: 8px;
  height: 2.5px;
  border-radius: 999px;
  background: var(--vv-border-strong);
  transition: width 160ms var(--ease-out), background-color 160ms var(--ease-out), opacity 160ms var(--ease-out);
}

.turn-tick-btn:hover .turn-tick-bar,
.turn-tick-btn:focus-visible .turn-tick-bar,
.turn-tick-btn.is-hovered .turn-tick-bar {
  width: 16px;
  background: var(--vv-text-secondary);
}

.turn-tick-btn.is-active .turn-tick-bar {
  width: 22px;
  background: var(--vv-accent);
}

.turn-tick-btn.is-danger .turn-tick-bar {
  background: var(--vv-danger);
}

.turn-tick-btn.is-running:not(.is-active) .turn-tick-bar {
  width: 14px;
  background: var(--vv-accent);
  opacity: 0.72;
}

.turn-tick-btn:focus-visible {
  outline: 2px solid var(--vv-accent);
  outline-offset: 1px;
  border-radius: 4px;
}

.turn-preview-card {
  position: absolute;
  top: 50%;
  left: 32px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  width: min(272px, calc(100vw - 88px));
  padding: 10px 12px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: var(--vv-bg-elevated);
  color: var(--vv-text);
  box-shadow: var(--vv-shadow-md);
  font-size: 12px;
  line-height: 1.5;
  transform: translateY(-50%);
  pointer-events: none;
}

.turn-preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.turn-index-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
  font-size: 11px;
  font-weight: 600;
}

.turn-status-pill {
  padding: 1px 6px;
  border-radius: var(--vv-radius-pill);
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  font-size: 10.5px;
  font-weight: 500;
}

.turn-status-pill.is-danger {
  background: var(--vv-danger-soft);
  color: var(--vv-danger);
}

.turn-status-pill.is-running {
  background: var(--vv-accent-soft);
  color: var(--vv-accent);
}

.turn-preview-prompt {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  color: var(--vv-text);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.turn-preview-reply {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  color: var(--vv-text-secondary);
  overflow-wrap: anywhere;
}

@media (max-width: 720px) {
  .task-turn-navigation {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .turn-tick-bar {
    transition: none;
  }
}
</style>
