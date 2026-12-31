<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="参数模板"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无模板"
      @selection-change="onSelectionChange"
      @row-click="openEdit"
    >
      <template #toolbar>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openEdit()">新增模板</el-button>
      </template>

      <template #name="{ row }">
        <span class="cell-strong">{{ row.name }}</span>
      </template>

      <template #def="{ row }">
        <div class="tpl-def">
          <MetaChip>{{ defLabel(row.def) }}</MetaChip>
        </div>
      </template>

      <template #isDefault="{ row }">
        <el-switch
          v-if="row.def === 'server' || row.def === 'location'"
          :model-value="isDefault(row)"
          :title="isDefault(row) ? '新建时不再自动应用' : '新建时自动应用'"
          :aria-label="`${row.name || '参数模板'} 新建时应用`"
          size="small"
          :loading="defaultSavingId === String(row.id)"
          @change="(value: string | number | boolean) => toggleDefault(row, Boolean(value))"
        />
        <span v-else class="muted" title="只有 server / location 模板支持新建时应用">—</span>
      </template>

      <template #params="{ row }">
        <div v-if="row.paramList?.length" class="tpl-params">
          <div class="tpl-params-head">
            <button
              v-if="row.paramList.length > PARAM_PREVIEW"
              type="button"
              class="tpl-params-count can-toggle"
              :title="isExpanded(row) ? '收起' : '展开全部'"
              :aria-expanded="isExpanded(row)"
              @click.stop="toggleParams(row)"
            >
              {{ row.paramList.length }} 项
              <el-icon class="tpl-params-count-icon" :class="{ open: isExpanded(row) }">
                <ArrowDown />
              </el-icon>
            </button>
            <span v-else class="tpl-params-count">{{ row.paramList.length }} 项</span>
            <span class="tpl-params-meta">{{ paramSummary(row) }}</span>
          </div>

          <div class="tpl-param-list" :class="{ 'is-expanded': isExpanded(row) }">
            <div
              v-for="(param, index) in visibleParams(row)"
              :key="`${param.name}-${index}`"
              class="tpl-param-row"
              :class="{ 'is-raw': param.name === RAW_PARAM }"
            >
              <template v-if="param.name === RAW_PARAM">
                <span class="tpl-param-tag">原始配置</span>
                <pre v-if="isExpanded(row)" class="tpl-param-value is-pre" :title="param.value">{{ param.value }}</pre>
                <span v-else class="tpl-param-value" :title="param.value">{{ previewValue(param.value) }}</span>
              </template>
              <template v-else>
                <span class="tpl-param-name" :title="param.name">{{ param.name || '—' }}</span>
                <span class="tpl-param-value" :title="param.value">{{ param.value || '—' }}</span>
              </template>
            </div>
          </div>
        </div>
        <span v-else class="muted">—</span>
      </template>

      <template #actions="{ row }">
        <RowActions @edit="openEdit(row)" @remove="removeOne(row)" />
      </template>
    </ProTable>

    <ModalForm
      ref="formRef"
      :title="editingId ? '编辑模板' : '新增模板'"
      :fields="fields"
      width="min(640px, 94vw)"
      class="template-dialog"
      align-center
      compact
      :submit="save"
      @saved="reload"
    >
      <template #extra>
        <div class="params-block">
          <div class="params-head">
            <span class="params-title">参数列表</span>
            <span class="params-count">{{ params.length }}</span>
            <span class="params-hint">添加指令参数，或从配置导入</span>
          </div>
          <ParamTable v-model="params" plain :show-template-add="false">
            <template #footer-actions>
              <el-button size="small" type="primary" plain @click="openParamImport">
                导入配置
              </el-button>
            </template>
          </ParamTable>
        </div>
      </template>
    </ModalForm>

    <ConfigImportDialog
      v-model="importVisible"
      title="导入模板参数"
      context="template"
      :existing-names="paramExisting"
      :existing-rows="params"
      @import="importParamRows"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import RowActions from '@/components/RowActions.vue'
import ParamTable, { type ParamRow } from '@/components/ParamTable.vue'
import ConfigImportDialog from '@/components/ConfigImportDialog.vue'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { isRepeatableParam } from '@/composables/useParamImport'
import type { ParsedParamRow } from '@/api/conf'
import {
  TEMPLATE_DEFS,
  deleteTemplate,
  fetchTemplateDetail,
  listTemplates,
  saveTemplate,
  setTemplateDefault,
  type TemplateRow
} from '@/api/template'

/** 列表里默认展示的参数条数，超出后折叠 */
const PARAM_PREVIEW = 4
const RAW_PARAM = '__raw__'

const tableRef = ref<{ reload: () => void }>()
const formRef = ref<{ open: (row?: Row) => void }>()
const selection = ref<Row[]>([])
const params = ref<ParamRow[]>([])
const expandedParams = ref(new Set<string>())
const editingId = ref<string | undefined>()
const editingDefault = ref(false)
const defaultSavingId = ref('')
const importVisible = ref(false)
const paramExisting = ref<string[]>([])

const columns: ProColumn[] = [
  { key: 'name', label: '模板名称', slot: 'name', minWidth: 220 },
  { key: 'def', label: '挂载位置', slot: 'def', width: 190 },
  { key: 'params', label: '参数列表', slot: 'params', minWidth: 360 },
  { key: 'isDefault', label: '新建时应用', slot: 'isDefault', width: 110, align: 'center' },
  { key: 'actions', label: '操作', slot: 'actions', width: 120, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '模板名称 / 挂载位置', width: 240 }
]

const fields = computed<FormField[]>(() => [
  { prop: 'name', label: '模板名称', placeholder: '例如：常用代理头', required: true },
  { prop: 'def', label: '挂载位置', type: 'select', options: TEMPLATE_DEFS }
])

async function loadRows(
  params: { curr: number; limit: number; keywords?: unknown; [key: string]: unknown },
  signal?: AbortSignal
) {
  const all = await listTemplates(signal)
  const keyword = String(params?.keywords ?? '').trim().toLowerCase()

  // 列表需要参数明细；模板数量不大，逐条补详情，失败时退化为空列表
  const withParams = await Promise.all(
    all.map(async (row) => {
      if (!row.id) return { ...row, paramList: [] as ParamRow[] }
      try {
        const detail = await fetchTemplateDetail(String(row.id))
        return { ...row, paramList: detail.paramList ?? [] }
      } catch {
        return { ...row, paramList: [] as ParamRow[] }
      }
    })
  )

  const rows = keyword
    ? withParams.filter((row) => `${row.name ?? ''} ${defLabel(row.def)}`.toLowerCase().includes(keyword))
    : withParams
  return { count: rows.length, curr: 1, limit: rows.length, records: rows as unknown as Row[] }
}

function reload() {
  tableRef.value?.reload()
}

function defLabel(def?: string): string {
  const key = def || 'none'
  return TEMPLATE_DEFS.find((item) => item.value === key)?.label ?? key
}

function isExpanded(row: Row): boolean {
  return expandedParams.value.has(String(row.id ?? ''))
}

function toggleParams(row: Row) {
  const id = String(row.id ?? '')
  const next = new Set(expandedParams.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedParams.value = next
}

function visibleParams(row: Row): ParamRow[] {
  const list = (row.paramList ?? []) as ParamRow[]
  return isExpanded(row) ? list : list.slice(0, PARAM_PREVIEW)
}

function paramSummary(row: Row): string {
  const list = (row.paramList ?? []) as ParamRow[]
  const rawCount = list.filter((item) => item.name === RAW_PARAM).length
  return rawCount ? `含 ${rawCount} 段原始配置` : ''
}

function previewValue(value: unknown): string {
  const text = String(value ?? '').replace(/\s+/g, ' ').trim()
  if (!text) return '—'
  return text
}

function isDefault(row: Row): boolean {
  return Boolean(row.defaultServer || row.defaultLocation)
}

async function toggleDefault(row: Row, value: boolean) {
  const id = String(row.id ?? '')
  if (!id) return
  defaultSavingId.value = id
  try {
    await setTemplateDefault(id, value)
    row.defaultServer = String(row.def) === 'server' ? value : Boolean(row.defaultServer)
    row.defaultLocation = String(row.def) === 'location' ? value : Boolean(row.defaultLocation)
    ElMessage.success(value ? '已启用，新建时将自动应用' : '已取消，新建时不再自动应用')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '更新应用状态失败')
  } finally {
    defaultSavingId.value = ''
  }
}

async function openEdit(row?: Row) {
  if (row?.id) {
    editingId.value = String(row.id)
    const detail = await fetchTemplateDetail(String(row.id))
    params.value = (detail.paramList ?? []) as ParamRow[]
    editingDefault.value = Boolean(detail.template.defaultServer || detail.template.defaultLocation)
    formRef.value?.open({
      ...(detail.template as unknown as Row),
      def: detail.template.def || 'none'
    })
  } else {
    editingId.value = undefined
    editingDefault.value = false
    params.value = []
    formRef.value?.open({ name: '', def: 'none' })
  }
}

async function save(values: Record<string, unknown>) {
  await saveTemplate(
    { ...(values as unknown as TemplateRow), isDefault: editingDefault.value },
    params.value
  )
  ElMessage.success('已保存')
}

function openParamImport() {
  paramExisting.value = params.value.map((row) => row.name)
  importVisible.value = true
}

function importParamRows(input: ParsedParamRow[]) {
  const seen = new Set<string>()
  const hasExact = (name: string, value: string) =>
    params.value.some(
      (item) =>
        !item.templateValue &&
        String(item.name ?? '').trim() === name &&
        String(item.value ?? '').trim() === value
    )
  let added = 0
  let updated = 0
  let skipped = 0

  for (const row of input) {
    if (row.name === '__raw__') {
      params.value.push({ name: '__raw__', value: row.value })
      added += 1
      continue
    }
    const name = String(row.name ?? '').trim()
    const value = String(row.value ?? '').trim()
    if (hasExact(name, value)) {
      skipped += 1
      continue
    }
    if (isRepeatableParam(name)) {
      params.value.push({ name: row.name, value: row.value })
      added += 1
      continue
    }
    if (seen.has(name)) {
      skipped += 1
      continue
    }
    seen.add(name)

    const existing = params.value.find(
      (item) => String(item.name ?? '').trim() === name && !item.templateValue
    )
    if (existing) {
      existing.value = row.value
      updated += 1
    } else {
      params.value.push({ name: row.name, value: row.value })
      added += 1
    }
  }

  ElMessage.success(
    `已导入模板参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(`确认删除模板「${row.name}」？`, '删除确认', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  await deleteTemplate(String(row.id))
  ElMessage.success('已删除')
  reload()
}

async function removeSelected() {
  if (selection.value.length === 0) return
  const rows = [...selection.value]
  const confirmed = await ElMessageBox.confirm(`确认删除选中的 ${rows.length} 个模板？`, '批量删除', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return

  const result = await batchRemove(
    rows,
    (row) => deleteTemplate(String(row.id)),
    (row) => String(row.name ?? '未命名模板'),
    '个模板'
  )
  await reportBatchResult(result, '个模板')
  selection.value = []
  reload()
}

function onSelectionChange(rows: Row[]) {
  selection.value = rows
}
</script>

<style scoped lang="scss">
/* 列表数据行 hover 反馈 */
.pro-list :deep(.el-table__body tr:hover > td.el-table__cell) {
  background-color: #f9fafb;
}

.cell-strong {
  font-weight: 600;
}

.tpl-def {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.tpl-params {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  padding: 1px 0;
}

.tpl-params-head {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.tpl-params-count {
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

.tpl-params-count-icon {
  font-size: 10px;
  transition: transform 0.2s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.tpl-params-meta {
  min-width: 0;
  overflow: hidden;
  font-size: 10.5px;
  color: #94a3b8;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tpl-param-list {
  display: flex;
  flex-direction: column;
  min-width: 0;

  &.is-expanded {
    max-height: 280px;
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

.tpl-param-row {
  display: grid;
  grid-template-columns: 140px minmax(0, 1fr);
  gap: 8px;
  align-items: baseline;
  min-width: 0;
  padding: 2px 6px;
  margin: 0 -6px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  line-height: 1.7;
  border-radius: 4px;
}

.tpl-param-name {
  min-width: 0;
  overflow: hidden;
  font-weight: 600;
  color: #475569;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tpl-param-value {
  min-width: 0;
  overflow: hidden;
  color: #64748b;
  text-overflow: ellipsis;
  white-space: nowrap;

  &.is-pre {
    margin: 0;
    font: inherit;
    color: #b45309;
    white-space: pre-wrap;
    word-break: break-word;
  }
}

.tpl-param-tag {
  justify-self: start;
  padding: 0 8px;
  font-family: inherit;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  color: #b45309;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 999px;
}

.tpl-param-row.is-raw .tpl-param-value {
  color: #b45309;
}

.tpl-param-list.is-expanded .tpl-param-row.is-raw {
  align-items: start;
}

.tpl-param-list.is-expanded .tpl-param-value {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.params-block {
  padding-top: 16px;
  margin-top: 18px;
  border-top: 1px solid #eef2f6;
}

.params-head {
  display: flex;
  gap: 7px;
  align-items: center;
  margin-bottom: 9px;
}

.params-title {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 12.5px;
  font-weight: 600;
  color: #0f172a;

  &::before {
    width: 3px;
    height: 12px;
    content: '';
    background: #6366f1;
    border-radius: 999px;
  }
}

.params-count {
  min-width: 20px;
  padding: 1px 6px;
  font-size: 10px;
  font-weight: 600;
  color: #64748b;
  text-align: center;
  background: #f1f5f9;
  border-radius: 999px;
}

.params-hint {
  margin-left: 2px;
  font-size: 11px;
  color: #94a3b8;
}
</style>
