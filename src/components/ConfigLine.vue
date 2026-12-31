<template>
  <div class="config-line" :class="`tone-${kind}`">
    <span v-if="typeLabel" class="cl-type">{{ typeLabel }}</span>
    <code class="cl-path" :title="path">{{ path }}</code>
    <span class="cl-arrow" aria-hidden="true">→</span>
    <span class="cl-target" :title="target">{{ target }}</span>
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    /** location / TCP 的代理路径 */
    path: string
    /** 转发地址、静态目录或 upstream 名 */
    target: string
    /** 用颜色区分代理 / 静态 / 负载均衡 / 重定向 / 空白 */
    kind?: 'proxy' | 'static' | 'upstream' | 'redirect' | 'blank'
    /** 路径前面的类型标记：动态 / 静态 / 负载均衡 / 重定向 / 空白 */
    typeLabel?: string
  }>(),
  { kind: 'proxy', typeLabel: '' }
)
</script>

<style scoped lang="scss">
/* 「配置行」语言：类型标记 + path → target。列表与 404 页共用同一套视觉语法。 */
.config-line {
  display: flex;
  gap: 5px;
  align-items: center;
  align-self: flex-start;
  width: fit-content;
  max-width: 100%;
  min-width: 0;
  padding: 3px 6px;
  background: var(--app-subtle);
  border-radius: 5px;

  .cl-type {
    flex: none;
    padding: 1px 5px;
    overflow: hidden;
    font-size: 10px;
    font-weight: 600;
    line-height: 1.5;
    color: #2563eb;
    white-space: nowrap;
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 3px;
  }

  .cl-path {
    flex: none;
    max-width: 120px;
    padding: 1px 5px;
    overflow: hidden;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 11px;
    font-weight: 600;
    color: var(--primary);
    text-overflow: ellipsis;
    white-space: nowrap;
    background: var(--primary-soft);
    border-radius: 3px;
  }

  .cl-arrow {
    flex: none;
    font-size: 11px;
    color: var(--app-text-3);
  }

  .cl-target {
    flex: 0 1 auto;
    min-width: 0;
    max-width: 100%;
    overflow: hidden;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 11px;
    color: var(--app-text);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &.tone-static .cl-type {
    color: #475569;
    background: #f1f5f9;
    border-color: #e2e8f0;
  }

  &.tone-upstream .cl-type {
    color: #7c3aed;
    background: #f5f3ff;
    border-color: #ddd6fe;
  }

  &.tone-redirect .cl-type {
    color: #b45309;
    background: #fffbeb;
    border-color: #fde68a;
  }

  &.tone-blank .cl-type {
    color: #94a3b8;
    background: #f8fafc;
    border-color: #e2e8f0;
  }

  &.tone-static .cl-target {
    color: var(--app-text-2);
  }

  &.tone-upstream .cl-target {
    color: var(--primary);
  }

  &.tone-redirect .cl-target {
    color: var(--warn-ink);
  }

  &.tone-blank .cl-target {
    color: var(--app-text-2);
  }
}
</style>
