<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="IP 名单管理"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无名单"
      @selection-change="onSelectionChange"
      @row-click="openForm"
    >
      <template #toolbar>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openForm()">新增名单</el-button>
      </template>

      <template #name="{ row }">
        <span class="cell-strong">{{ row.name }}</span>
      </template>

      <template #descr="{ row }">
        <span :class="row.descr ? '' : 'muted'">{{ row.descr || '—' }}</span>
      </template>

      <template #ip="{ row }">
        <div class="ip-cell">
          <span class="muted">{{ countOf(row) }} 条</span>
          <span class="muted mono">{{ firstOf(row) }}</span>
        </div>
      </template>

      <template #areas="{ row }">
        <div v-if="areasOf(row).length" class="area-preview">
          <button
            v-if="areasOf(row).length > AREA_PREVIEW_LIMIT"
            type="button"
            class="area-count can-toggle"
            :title="isAreasExpanded(row) ? '收起应用区域' : '展开全部应用区域'"
            :aria-expanded="isAreasExpanded(row)"
            @click.stop="toggleAreas(row)"
          >
            {{ areasOf(row).length }} 个区域
            <el-icon class="area-count-icon" :class="{ open: isAreasExpanded(row) }">
              <ArrowDown />
            </el-icon>
          </button>
          <span v-else class="area-count">{{ areasOf(row).length }} 个区域</span>

          <div class="area-list" :class="{ 'is-expanded': isAreasExpanded(row) }">
            <div v-for="area in visibleAreas(row)" :key="area" class="area-row" :title="area">
              <span class="area-kind" :class="`kind-${areaKind(area)}`">{{ areaKindLabel(area) }}</span>
              <span class="area-text">
                <span class="area-name">{{ areaName(area) }}</span>
                <span v-if="areaMode(area)" class="area-mode"> · {{ areaMode(area) }}</span>
              </span>
            </div>
          </div>
        </div>
        <span v-else class="muted">未应用</span>
      </template>

      <template #actions="{ row }">
        <RowActions @edit="openForm(row)" @remove="removeOne(row)" />
      </template>
    </ProTable>

    <ModalForm
      ref="formRef"
      :title="editing ? '编辑名单' : '新增名单'"
      :fields="fields"
      :defaults="defaults"
      :submit="save"
      @saved="reload"
    />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowDown } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import RowActions from '@/components/RowActions.vue'
import { useCrud } from '@/composables/useCrud'
import { denyAllowApi } from '@/api/crud'

const {
  tableRef,
  formRef,
  selection,
  editing,
  loadRows,
  reload,
  openForm,
  save,
  removeOne: removeOneBase,
  removeSelected,
  onSelectionChange
} = useCrud({
  api: denyAllowApi,
  label: (row) => String(row.name ?? ''),
  match: (row, keyword) =>
    `${row.name ?? ''} ${row.descr ?? ''} ${row.ip ?? ''} ${areasOf(row).join(' ')}`
      .toLowerCase()
      .includes(keyword)
})

const defaults = { applyHttp: 0, applyStream: 0 }
const AREA_PREVIEW_LIMIT = 3
const expandedAreas = ref<Set<string>>(new Set())

const columns: ProColumn[] = [
  { key: 'name', label: '名单', slot: 'name', width: 170 },
  { key: 'descr', label: '注释', slot: 'descr', minWidth: 200 },
  { key: 'ip', label: 'IP 名单', slot: 'ip', minWidth: 220 },
  { key: 'areas', label: '应用区域', slot: 'areas', minWidth: 320 },
  { key: 'actions', label: '操作', slot: 'actions', width: 120, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '名单 / 注释 / IP / 应用区域', width: 280 }
]

const applyOptions = [
  { label: '不使用', value: 0 },
  { label: '作为黑名单', value: 1 },
  { label: '作为白名单', value: 2 }
]

const fields: FormField[] = [
  { prop: 'name', label: '名单', placeholder: '例如：办公网白名单', required: true },
  { prop: 'descr', label: '注释', placeholder: '选填，例如：办公网固定出口 IP' },
  {
    prop: 'ip',
    label: 'IP 列表',
    type: 'textarea',
    rows: 8,
    required: true,
    validator: validateIpList,
    placeholder: '一行一个，例如：\n192.168.1.0/24\n10.0.0.8\n2001:db8::/32'
  },
  {
    prop: 'applyHttp',
    label: 'HTTP 全局应用',
    type: 'select',
    options: applyOptions,
    placeholder: '不应用到 HTTP 全局'
  },
  {
    prop: 'applyStream',
    label: 'Stream 全局应用',
    type: 'select',
    options: applyOptions,
    placeholder: '不应用到 Stream 全局'
  }
]

async function removeOne(row: Row) {
  try {
    await removeOneBase(row)
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

function areasOf(row: Row): string[] {
  const value = row.areas
  return Array.isArray(value) ? value.map(String).filter(Boolean) : []
}

function isAreasExpanded(row: Row): boolean {
  return expandedAreas.value.has(String(row.id))
}

function toggleAreas(row: Row) {
  const id = String(row.id)
  const next = new Set(expandedAreas.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedAreas.value = next
}

function visibleAreas(row: Row): string[] {
  const all = areasOf(row)
  return isAreasExpanded(row) ? all : all.slice(0, AREA_PREVIEW_LIMIT)
}

function areaKind(area: string): 'http' | 'stream' | 'server' | 'forward' | 'other' {
  if (area.startsWith('HTTP 全局')) return 'http'
  if (area.startsWith('Stream 全局')) return 'stream'
  if (area.startsWith('反向代理')) return 'server'
  if (area.startsWith('正向代理')) return 'forward'
  return 'other'
}

function areaKindLabel(area: string): string {
  return { http: 'HTTP', stream: 'STREAM', server: '反代', forward: '正向', other: '其他' }[
    areaKind(area)
  ]
}

function areaText(area: string): string {
  return area
    .replace(/^HTTP 全局\s*·\s*/, '全局 · ')
    .replace(/^Stream 全局\s*·\s*/, '全局 · ')
    .replace(/^反向代理\s+/, '')
    .replace(/^正向代理\s+/, '')
}

function splitArea(area: string): { name: string; mode: string } {
  const text = areaText(area)
  const index = text.lastIndexOf(' · ')
  if (index < 0) return { name: text, mode: '' }
  return { name: text.slice(0, index), mode: text.slice(index + 3) }
}

function areaName(area: string): string {
  return splitArea(area).name
}

function areaMode(area: string): string {
  return splitArea(area).mode
}

/** 一行一个 IP / CIDR；错误最终由后端和 nginx -t 兜底，这里先拦截明显格式问题 */
function isIpLine(line: string): boolean {
  const [address, mask] = line.split('/')
  if (address.includes(':')) {
    if (mask !== undefined && (!/^\d{1,3}$/.test(mask) || Number(mask) > 128)) return false
    return /^[0-9a-fA-F:]+$/.test(address) && (address.match(/:/g)?.length ?? 0) >= 2
  }
  if (mask !== undefined && (!/^\d{1,3}$/.test(mask) || Number(mask) > 32)) return false
  const parts = address.split('.')
  return parts.length === 4 && parts.every((part) => /^\d{1,3}$/.test(part) && Number(part) <= 255)
}

function validateIpList(value: unknown): string | null {
  const lines = String(value ?? '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  if (!lines.length) return '请至少填写一个 IP 或网段'
  const bad = lines.find((line) => !isIpLine(line))
  return bad ? `「${bad}」不是有效的 IP 或 CIDR` : null
}

function linesOf(row: Row): string[] {
  return String(row.ip ?? '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

function countOf(row: Row): number {
  return linesOf(row).length
}

function firstOf(row: Row): string {
  const lines = linesOf(row)
  return lines.length > 1 ? `${lines[0]} …` : (lines[0] ?? '—')
}
</script>

<style scoped lang="scss">
.cell-strong {
  font-weight: 600;
}

.ip-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.area-preview {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.area-count {
  display: inline-flex;
  flex: none;
  gap: 2px;
  align-items: center;
  align-self: flex-start;
  padding: 1px 6px;
  font-family: inherit;
  font-size: 9.5px;
  font-weight: 550;
  line-height: 16px;
  color: #667085;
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

.area-count-icon {
  font-size: 10px;
  transition: transform 0.2s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.area-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  &.is-expanded {
    max-height: 220px;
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

.area-row {
  display: flex;
  gap: 5px;
  align-items: center;
  min-width: 0;
  padding: 2px 6px;
  margin: 0 -6px;
  font-size: 11px;
  line-height: 1.6;
  border-radius: 4px;
}

.area-kind {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  height: 18px;
  padding: 0 8px;
  font-size: 9.5px;
  font-weight: 550;
  line-height: 1;
  white-space: nowrap;
  border: 1px solid transparent;
  border-radius: 999px;

  &.kind-http {
    color: #1d4ed8;
    background: #eff6ff;
  }

  &.kind-stream {
    color: #6d28d9;
    background: #f5f3ff;
  }

  &.kind-server {
    color: #475467;
    background: #f2f4f7;
  }

  &.kind-forward {
    color: #b54708;
    background: #fffaeb;
  }

  &.kind-other {
    color: #667085;
    background: #f8fafc;
  }
}

.area-text {
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.area-name {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.6;
  color: var(--primary);
}

.area-mode {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  line-height: 1.6;
  color: var(--app-text-2);
}
</style>
