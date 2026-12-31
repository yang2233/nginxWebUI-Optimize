<template>
  <aside class="edit-preview">
    <div class="pv-hd">
      <span class="pv-title">配置预览</span>
      <span class="pv-live"><span class="pv-live-dot" />实时同步</span>
      <div class="pv-spacer" />
      <el-button link size="small" :loading="loading" @click="emit('refresh')">刷新</el-button>
      <el-button link size="small" :disabled="!preview?.conf" @click="emit('copy')">复制</el-button>
    </div>

    <div class="pv-file">
      <el-icon><Document /></el-icon>
      {{ fileLabel || (preview?.decompose ? `conf.d/${preview?.fileName}` : 'nginx.conf') }}
      <span v-if="context" class="pv-ctx">{{ context }}</span>
    </div>

    <pre v-if="preview?.conf" class="pv-code">{{ preview.conf }}</pre>
    <div v-else class="pv-empty">{{ error || '填写左侧表单后自动生成预览' }}</div>

    <div v-if="preview?.decompose && preview?.include" class="pv-extra">
      主配置插入：<code>{{ preview.include }}</code>
    </div>
    <div v-if="(preview?.files?.length ?? 0) > 1" class="pv-extra">
      另含 {{ (preview?.files?.length ?? 0) - 1 }} 个 include 文件{{ includeHint }}
    </div>
  </aside>
</template>

<script setup lang="ts">
import { Document } from '@element-plus/icons-vue'
import type { ProxyPreviewData } from '@/composables/useProxyPreview'

withDefaults(
  defineProps<{
    preview?: ProxyPreviewData
    loading?: boolean
    error?: string
    fileLabel?: string
    includeHint?: string
    /** 所属配置上下文标签，例如 http {} / stream {} */
    context?: string
  }>(),
  { loading: false, error: '', fileLabel: '', includeHint: '', context: '' }
)

const emit = defineEmits<{ (e: 'refresh'): void; (e: 'copy'): void }>()
</script>

<style scoped lang="scss">
.edit-preview {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 0;
  overflow: hidden;
  color: #d4d4d4;
  background: #1e1e1e;
  border: 0;
  border-left: 1px solid #333;
}

.pv-hd {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  height: 48px;
  padding: 0 16px;
  background: #252526;
  border-bottom: 1px solid #333;
}

.pv-title {
  font-size: 13px;
  font-weight: 600;
  color: #e6edf7;
}

.pv-live {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 6px;
  font-size: 10px;
  font-weight: 500;
  color: #34d399;
  background: rgba(52, 211, 153, 0.1);
  border: 1px solid rgba(52, 211, 153, 0.2);
  border-radius: 4px;
}

.pv-live-dot {
  width: 5px;
  height: 5px;
  background: #34d399;
  border-radius: 50%;
  animation: pv-pulse 1.8s ease-in-out infinite;
}

@keyframes pv-pulse {
  0%,
  100% {
    opacity: 0.4;
    transform: scale(0.9);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

.pv-spacer {
  flex: 1;
}

.pv-hd :deep(.el-button.is-link) {
  padding: 2px 5px;
  font-size: 11px;
  color: #a1a1aa;
}

.pv-hd :deep(.el-button.is-link:hover) {
  color: #fff;
}

.pv-file {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 9px 16px;
  margin: 0;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-bottom: 1px solid #2a2a2a;
}

.pv-ctx {
  margin-left: auto;
  padding: 1px 6px;
  font-size: 10px;
  color: #8b9bb4;
  background: #2a2d33;
  border-radius: 4px;
}

.pv-code {
  flex: 1;
  min-height: 0;
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
  color: #d4d4d4;
  white-space: pre;
  background: #1e1e1e;
  border-radius: 0;
}

.pv-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding: 24px;
  font-size: 12px;
  color: #71717a;
  text-align: center;
}

.pv-extra {
  flex: none;
  padding: 8px 16px;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-top: 1px solid #333;
}

@media (prefers-reduced-motion: reduce) {
  .pv-live-dot {
    animation: none;
  }
}
</style>
