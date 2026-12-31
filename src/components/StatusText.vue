<template>
  <span class="status-text" :class="[`tone-${tone}`, `variant-${variant}`]">
    <i v-if="variant === 'dot'" class="status-dot" aria-hidden="true" />
    <span class="status-label"><slot /></span>
    <span v-if="sub" class="status-sub">{{ sub }}</span>
  </span>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    tone?: 'success' | 'warning' | 'danger' | 'info' | 'muted'
    /** dot：状态；text：结果。 */
    variant?: 'dot' | 'text'
    /** 英文补充，例如 down / backup。 */
    sub?: string
  }>(),
  { tone: 'info', variant: 'dot', sub: '' }
)
</script>

<style scoped lang="scss">
.status-text {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.4;
  color: #475467;
  white-space: nowrap;
}

.status-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-dot {
  flex: none;
  width: 6px;
  height: 6px;
  background: #98a2b3;
  border-radius: 50%;
}

.tone-success .status-dot { background: #17b26a; }
.tone-warning .status-dot { background: #f79009; }
.tone-danger .status-dot { background: #f04438; }
.tone-muted .status-dot { background: #d0d5dd; }

.status-sub {
  flex: none;
  overflow: hidden;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 10.5px;
  color: #98a2b3;
  text-overflow: ellipsis;
}

.variant-text {
  font-weight: 500;
}

.variant-text.tone-success { color: #067647; }
.variant-text.tone-warning { color: #b54708; }
.variant-text.tone-danger { color: #b42318; }
.variant-text.tone-muted { color: #98a2b3; }
</style>
