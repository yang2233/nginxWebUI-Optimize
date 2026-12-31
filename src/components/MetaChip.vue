<template>
  <span
    class="meta-chip"
    :class="[`tone-${tone}`, { 'is-mono': mono, 'is-muted': muted, 'is-closable': closable }]"
  >
    <slot />
    <button
      v-if="closable"
      type="button"
      class="meta-close"
      aria-label="移除"
      title="移除"
      @click="$emit('close')"
    >
      ×
    </button>
  </span>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    mono?: boolean
    muted?: boolean
    closable?: boolean
    /** 语义强调：重要标签可用彩色胶囊，其余保持中性灰 */
    tone?: 'neutral' | 'info' | 'violet' | 'success' | 'warning' | 'danger'
  }>(),
  { mono: false, muted: false, closable: false, tone: 'neutral' }
)

defineEmits<{ (e: 'close'): void }>()
</script>

<style scoped lang="scss">
.meta-chip {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  height: 18px;
  padding: 0 8px;
  font-size: 10.5px;
  line-height: 1;
  color: #475467;
  white-space: nowrap;
  background: #f2f4f7;
  border: 1px solid #e9ecf1;
  border-radius: 999px;
}

.meta-chip + .meta-chip {
  margin-left: 4px;
}

.meta-chip.is-mono {
  font-family: ui-monospace, Consolas, monospace;
}

.meta-chip.is-muted {
  color: #667085;
  background: #f8fafc;
  border-color: #eef1f5;
}

.meta-chip.tone-info {
  color: #1d4ed8;
  background: #eff6ff;
  border-color: #bfdbfe;
}

.meta-chip.tone-violet {
  color: #6d28d9;
  background: #f5f3ff;
  border-color: #ddd6fe;
}

.meta-chip.tone-success {
  color: #15803d;
  background: #ecfdf3;
  border-color: #bbf7d0;
}

.meta-chip.tone-warning {
  color: #b54708;
  background: #fffaeb;
  border-color: #fedf89;
}

.meta-chip.tone-danger {
  color: #b42318;
  background: #fef3f2;
  border-color: #fee4e2;
}

.meta-chip.is-closable {
  padding-right: 3px;
}

.meta-close {
  width: 14px;
  height: 14px;
  padding: 0;
  font-family: inherit;
  font-size: 13px;
  line-height: 12px;
  color: #98a2b3;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 3px;
}

.meta-close:hover {
  color: #475467;
  background: #e4e7ec;
}
</style>
