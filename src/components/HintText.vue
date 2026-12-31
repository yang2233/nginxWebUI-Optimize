<template>
  <span class="hint-text" :class="`tone-${tone}`">
    <i class="hint-mark" aria-hidden="true">{{ tone === 'warning' ? '!' : 'i' }}</i>
    <span><slot /></span>
  </span>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ tone?: 'info' | 'warning' | 'muted' }>(), { tone: 'info' })
</script>

<style scoped lang="scss">
.hint-text {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  font-size: 11px;
  line-height: 1.4;
  color: #667085;
  white-space: nowrap;
}

.hint-mark {
  flex: none;
  width: 12px;
  height: 12px;
  font-size: 9px;
  font-style: normal;
  font-weight: 700;
  line-height: 12px;
  color: #175cd3;
  text-align: center;
  background: #eff8ff;
  border-radius: 50%;
}

.tone-warning .hint-mark {
  color: #b54708;
  background: #fef0c7;
}

.tone-muted .hint-mark {
  color: #667085;
  background: #f2f4f7;
}
</style>
