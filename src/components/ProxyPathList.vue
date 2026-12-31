<template>
  <div v-if="items.length" class="proxy-paths">
    <div v-if="items.length > PREVIEW_LIMIT" class="pp-head">
      <button
        type="button"
        class="pp-count can-toggle"
        :title="expanded ? '收起' : '展开全部'"
        :aria-expanded="expanded"
        @click.stop="toggleExpanded"
      >
        {{ items.length }} 条
        <el-icon class="pp-count-icon" :class="{ open: expanded }">
          <ArrowDown />
        </el-icon>
      </button>
    </div>

    <div class="pp-list" :class="{ 'is-expanded': expanded }">
      <div
        v-for="(item, index) in visibleItems"
        :key="`${item.path}-${index}`"
        class="pp-row"
        :class="`tone-${kindOf(item)}`"
      >
        <span class="pp-type">{{ labelOf(item) }}</span>
        <code class="pp-path" :title="item.path">{{ item.path }}</code>
        <span class="pp-target">
          <span class="pp-arrow" aria-hidden="true">→</span>
          <span class="pp-target-text" :title="targetText(item)">{{ targetText(item) }}</span>
        </span>
      </div>
    </div>
  </div>
  <span v-else class="muted">—</span>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import type { ServerTargetItem } from '@/api/types'

type TargetKind = 'proxy' | 'static' | 'upstream' | 'redirect' | 'blank'

/** 默认展示条数，超出后折叠（与参数模板预览保持一致） */
const PREVIEW_LIMIT = 4

const props = withDefaults(defineProps<{ items?: ServerTargetItem[] }>(), { items: () => [] })

const expanded = ref(false)

const visibleItems = computed(() =>
  expanded.value ? props.items : props.items.slice(0, PREVIEW_LIMIT)
)

function toggleExpanded() {
  if (props.items.length > PREVIEW_LIMIT) expanded.value = !expanded.value
}

function kindOf(item: ServerTargetItem): TargetKind {
  // TCP / UDP 行没有 location 类型，按动态代理配色
  if (item.path === 'TCP/UDP') return 'proxy'
  const type = Number(item.type)
  if (type === 1) return 'static'
  if (type === 2) return 'upstream'
  if (type === 4) return 'redirect'
  if (type === 3) return 'blank'
  return 'proxy'
}

function labelOf(item: ServerTargetItem): string {
  if (item.path === 'TCP/UDP') return Number(item.type) === 2 ? 'UDP' : 'TCP'
  const type = Number(item.type)
  if (type === 1) return '静态'
  if (type === 2) return '负载均衡'
  if (type === 4) return '重定向'
  if (type === 3) return '空白'
  return '动态'
}

/** 列表 API 的 target 会带「负载均衡 / 重定向」前缀，类型标记已经表达过，这里去掉避免重复 */
function targetText(item: ServerTargetItem): string {
  const target = String(item.target ?? '')
  if (labelOf(item) === '负载均衡' && target.startsWith('负载均衡 ')) {
    return target.slice('负载均衡 '.length)
  }
  if (labelOf(item) === '重定向' && target.startsWith('重定向 ')) {
    return target.slice('重定向 '.length)
  }
  return target
}
</script>

<style scoped lang="scss">
.proxy-paths {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.pp-head {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.pp-count {
  display: inline-flex;
  flex: none;
  gap: 2px;
  align-items: center;
  padding: 1px 6px;
  font-family: inherit;
  font-size: 9.5px;
  font-weight: 550;
  line-height: 16px;
  color: #667085;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  background: #f2f4f7;
  border: 0;
  border-radius: 4px;
  cursor: default;

  &.can-toggle {
    cursor: pointer;
  }

  &.can-toggle:hover {
    color: #344054;
    background: #eaecf0;
  }
}

.pp-count-icon {
  font-size: 10px;
  transition: transform 0.2s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.pp-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;

  &.is-expanded {
    max-height: 300px;
    padding-right: 2px;
    overflow-x: hidden;
    overflow-y: auto;

    &::-webkit-scrollbar {
      width: 5px;
    }

    &::-webkit-scrollbar-thumb {
      background: #dbe3ec;
      border-radius: 999px;
    }
  }
}

.pp-row {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.pp-type {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  min-width: 46px;
  height: 18px;
  padding: 0 8px;
  font-size: 9.5px;
  font-weight: 600;
  line-height: 1;
  color: #1d4ed8;
  text-align: center;
  white-space: nowrap;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
}

.pp-path {
  display: block;
  flex: 0 1 auto;
  max-width: 42%;
  padding: 1px 8px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 18px;
  color: #667085;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: #f7f8fa;
  border: 1px solid #eef1f5;
  border-radius: 999px;
}

.pp-target {
  display: flex;
  flex: 1 1 auto;
  gap: 4px;
  align-items: center;
  min-width: 0;
  overflow: hidden;
}

.pp-arrow {
  flex: none;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 10.5px;
  font-weight: 600;
  color: #98a2b3;
}

.pp-target-text {
  display: block;
  flex: 0 1 auto;
  max-width: 100%;
  padding: 1px 8px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 10.5px;
  font-weight: 550;
  line-height: 18px;
  color: #1d2939;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: #f4f5f7;
  border: 1px solid #e9edf2;
  border-radius: 999px;
}

/* 类型标签恢复语义分色：动态蓝 / 静态紫 / 负载均衡靛 / 重定向琥珀 / 空白灰 */
.tone-static .pp-type {
  color: #6d28d9;
  background: #f5f3ff;
  border-color: #ddd6fe;
}

.tone-upstream .pp-type {
  color: #4338ca;
  background: #eef2ff;
  border-color: #c7d2fe;
}

.tone-redirect .pp-type {
  color: #b54708;
  background: #fffaeb;
  border-color: #fedf89;
}

.tone-blank .pp-type {
  color: #475467;
  background: #f2f4f7;
  border-color: #e9ecf1;
}
</style>
