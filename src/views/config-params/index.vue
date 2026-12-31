<template>
  <div ref="pageEl" class="page config-params">
    <ProTable
      ref="tableRef"
      :key="preset.context"
      :title="preset.title"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无参数"
      @selection-change="onSelectionChange"
      @row-click="openForm"
    >
      <template #toolbar>
        <el-button v-if="preset.showWizard" size="small" @click="wizardVisible = true">
          建议配置
        </el-button>
        <el-button size="small" title="预览当前参数生成的 nginx 配置片段" @click="openPreview">
          预览
        </el-button>
        <el-button size="small" @click="openImport">导入配置</el-button>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openForm()">新增参数</el-button>
      </template>

      <template #drag>
        <span
          class="drag-handle"
          :class="{ disabled: !dragEnabled }"
          aria-label="拖动调整参数顺序"
          title="拖动排序"
          @click.stop
        >
          <DragGrip />
        </span>
      </template>

      <template #name="{ row }">
        <MetaChip v-if="row.name === '__raw__'" tone="warning">原始配置</MetaChip>
        <span v-else class="mono cell-strong">{{ row.name }}</span>
      </template>

      <template #value="{ row }">
        <pre v-if="row.name === '__raw__' || isBlockValue(row.value)" class="raw-value" :title="String(row.value)">{{ row.value }}</pre>
        <span v-else class="mono value-cell" :title="String(row.value)">{{ row.value }}</span>
      </template>

      <template #enable="{ row }">
        <el-switch
          :model-value="isEnabled(row.enable)"
          :aria-label="`${row.name || '参数'} 启用状态`"
          size="small"
          @change="(value: string | number | boolean) => toggleEnable(row, Boolean(value))"
        />
      </template>

      <template #actions="{ row }">
        <RowActions @edit="openForm(row)" @remove="removeOne(row)" />
      </template>

      <template #empty-action>
        <el-button size="small" type="primary" @click="openForm()">新增参数</el-button>
      </template>
    </ProTable>

    <ModalForm
      ref="formRef"
      :title="`${editingId ? '编辑' : '新增'}${preset.title}`"
      :fields="preset.fields"
      :defaults="defaults"
      :submit="save"
      @saved="reload"
    />

    <ConfigImportDialog
      v-model="importVisible"
      :title="`导入${preset.title}`"
      :context="preset.context"
      :existing-names="importExisting"
      :existing-rows="importExistingRows"
      @import="importRows"
    />

    <ConfigWizard
      v-if="preset.showWizard"
      v-model="wizardVisible"
      :kind="preset.context as 'basic' | 'http' | 'stream'"
      :title="preset.title"
      @applied="reload"
    />

    <el-dialog
      v-model="previewVisible"
      :title="`预览 · ${preset.title}`"
      width="min(760px, 94vw)"
      class="config-preview-dialog"
      append-to-body
    >
      <div class="preview-meta">
        <span class="preview-file">
          <el-icon><Document /></el-icon>
          {{ preset.context === 'basic' ? 'nginx.conf' : `${preset.context} { }` }}
        </span>
        <span class="preview-hint">{{ previewHint }}</span>
      </div>
      <div class="preview-body">
        <div v-if="previewLoading" class="preview-state">正在生成预览…</div>
        <div v-else-if="previewError" class="preview-state is-error" role="alert">
          <span>{{ previewError }}</span>
          <el-button link type="primary" @click="loadPreview">重试</el-button>
        </div>
        <div v-else-if="!previewText" class="preview-state">
          当前没有已启用的{{ preset.title }}，预览为空。
        </div>
        <pre v-else class="preview-code">{{ previewText }}</pre>
      </div>
      <template #footer>
        <el-button @click="previewVisible = false">关闭</el-button>
        <el-button type="primary" :disabled="!previewText" @click="copyPreview">复制配置</el-button>
      </template>
    </el-dialog>

    <ModalForm
      ref="rawFormRef"
      title="编辑原始配置"
      :fields="rawFields"
      width="min(720px, 94vw)"
      :submit="saveRaw"
      @saved="reload"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onMounted, onUpdated, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document } from '@element-plus/icons-vue'
import Sortable from 'sortablejs'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import DragGrip from '@/components/DragGrip.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import ConfigImportDialog from '@/components/ConfigImportDialog.vue'
import ConfigWizard from './ConfigWizard.vue'
import RowActions from '@/components/RowActions.vue'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { isRepeatableParam } from '@/composables/useParamImport'
import { presets } from './presets'
import { previewConfig, reorderConfig, type ConfigRow } from '@/api/config'
import type { ParsedParamRow } from '@/api/conf'
import { copyText } from '@/utils/clipboard'

const route = useRoute()
const preset = computed(() => presets[String(route.name)] ?? presets.basic)

const pageEl = ref<HTMLElement>()
const tableRef = ref<InstanceType<typeof ProTable>>()
const formRef = ref<InstanceType<typeof ModalForm>>()
const rawFormRef = ref<InstanceType<typeof ModalForm>>()
const selection = ref<Row[]>([])
const editingId = ref<string | undefined>()
const rawEditing = ref<ConfigRow>()
const importVisible = ref(false)
const wizardVisible = ref(false)
const previewVisible = ref(false)
const previewLoading = ref(false)
const previewError = ref('')
const previewText = ref('')
const importExisting = ref<string[]>([])
const importExistingRows = ref<ConfigRow[]>([])
const allRows = ref<Row[]>([])
const dragEnabled = ref(true)
const dragSaving = ref(false)
let pageStart = 0
let sortable: Sortable | undefined

const rawFields: FormField[] = [
  { prop: 'value', label: '原始配置', type: 'textarea', rows: 12, required: true }
]

const previewHint = computed(() => {
  if (preset.value.context === 'basic') {
    return '当前已启用的基础参数，将写入 nginx.conf 顶层；不包含站点、代理与自动生成内容。'
  }
  if (preset.value.context === 'http') {
    return '当前已启用的 HTTP 参数，生成在 http { } 块内；不包含站点、正向代理与自动生成内容。'
  }
  return '当前已启用的 Stream 参数，生成在 stream { } 块内；不包含四层代理、负载均衡与自动生成的日志格式。'
})

function isBlockValue(value: unknown): boolean {
  const text = String(value ?? '').trim()
  return text.startsWith('{') && text.endsWith('}')
}

const defaults = computed(() => (preset.value.showEnable ? { enable: true } : {}))

function isEnabled(value: unknown): boolean {
  return value !== 0 && value !== false && value !== '0' && value !== 'false'
}

const columns = computed<ProColumn[]>(() => {
  const list: ProColumn[] = [
    { key: 'drag', label: '排序', slot: 'drag', width: 52, align: 'center' },
    { key: 'name', label: '指令', slot: 'name', width: 280 },
    { key: 'value', label: '值', slot: 'value', minWidth: 320 }
  ]
  if (preset.value.showEnable) {
  list.push({ key: 'enable', label: '状态', slot: 'enable', width: 90, align: 'center' })
  }
  list.push({ key: 'actions', label: '操作', slot: 'actions', width: 140, align: 'right' })
  return list
})

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '指令 / 值', width: 240 }
]

async function loadRows(params?: unknown, signal?: AbortSignal) {
  const query = (params ?? {}) as { curr?: number; limit?: number; keywords?: unknown }
  const curr = Math.max(1, Number(query.curr) || 1)
  const limit = Math.max(1, Number(query.limit) || 10)
  const keyword = String(query.keywords ?? '').trim().toLowerCase()
  const all = (await preset.value.api.list(signal)) ?? []
  const rows = all.filter(
    (row) => !keyword || `${row.name ?? ''} ${row.value ?? ''}`.toLowerCase().includes(keyword)
  )
  const start = (curr - 1) * limit
  allRows.value = rows as unknown as Row[]
  pageStart = start
  dragEnabled.value = !keyword
  return {
    count: rows.length,
    curr,
    limit,
    records: rows.slice(start, start + limit) as unknown as Row[]
  }
}

function ensureSortable() {
  const tbody = pageEl.value?.querySelector<HTMLElement>('.el-table__body tbody')
  if (!tbody) return
  if (sortable?.el === tbody) {
    sortable.option('disabled', !dragEnabled.value)
    return
  }
  sortable?.destroy()
  sortable = Sortable.create(tbody, {
    handle: '.drag-handle',
    animation: 150,
    ghostClass: 'drag-ghost',
    disabled: !dragEnabled.value,
    onEnd: (event) => void handleDragEnd(event)
  })
  tbody.dataset.dragSortable = '1'
}

async function handleDragEnd(event: { oldIndex?: number; newIndex?: number }) {
  const { oldIndex, newIndex } = event
  if (dragSaving.value || !dragEnabled.value || oldIndex === undefined || newIndex === undefined || oldIndex === newIndex) {
    return
  }

  const from = pageStart + oldIndex
  const to = pageStart + newIndex
  if (from < 0 || to < 0 || from >= allRows.value.length || to >= allRows.value.length) return

  const [moved] = allRows.value.splice(from, 1)
  if (!moved) return
  allRows.value.splice(to, 0, moved)

  const ids = allRows.value.map((row) => String(row.id ?? '')).filter(Boolean)
  if (!ids.length) {
    reload()
    return
  }

  dragSaving.value = true
  try {
    await reorderConfig(String(preset.value.context), ids)
    ElMessage.success('排序已保存')
  } catch (error) {
    ElMessage.error((error as Error).message || '排序保存失败')
  } finally {
    dragSaving.value = false
    reload()
  }
}

watch([allRows, dragEnabled], async () => {
  await nextTick()
  ensureSortable()
})

onMounted(async () => {
  await nextTick()
  ensureSortable()
})

onActivated(async () => {
  await nextTick()
  ensureSortable()
})

onUpdated(async () => {
  await nextTick()
  ensureSortable()
})

onBeforeUnmount(() => {
  sortable?.destroy()
  sortable = undefined
})

// 基础 / HTTP / Stream 共用同一个组件，且被 keep-alive 缓存；
// 用 ProTable 的 key 强制换表，避免路由切换时把上一组参数短暂显示在新页面上。
watch(
  () => route.name,
  () => {
    selection.value = []
    editingId.value = undefined
  }
)

// 支持 #/basic?add=1 直接打开新增弹窗（可收藏、可被旧页面的引导链接复用）
onMounted(() => {
  if (route.query.add === '1') openForm()
})

function reload() {
  tableRef.value?.reload()
}

function onSelectionChange(rows: Row[]) {
  selection.value = rows
}

function openForm(row?: Row) {
  const data = row as ConfigRow | undefined
  if (data?.name === '__raw__') {
    rawEditing.value = data
    rawFormRef.value?.open({ value: data.value })
    return
  }
  editingId.value = data?.id
  formRef.value?.open(data ? { ...data } : undefined)
}

async function saveRaw(values: Record<string, unknown>) {
  if (!rawEditing.value?.id) return
  await preset.value.api.save({ ...rawEditing.value, value: String(values.value ?? '') })
  ElMessage.success('已保存')
}

async function openImport() {
  try {
    const rows = await preset.value.api.list()
    importExisting.value = (rows ?? []).map((row) => String(row.name ?? ''))
    importExistingRows.value = rows ?? []
  } catch {
    importExisting.value = []
    importExistingRows.value = []
  }
  importVisible.value = true
}

async function loadPreview() {
  previewLoading.value = true
  previewError.value = ''
  try {
    const kind = preset.value.context as 'basic' | 'http' | 'stream'
    const result = await previewConfig(kind)
    previewText.value = String(result?.conf ?? '')
  } catch (error) {
    previewText.value = ''
    previewError.value = (error as Error)?.message || '生成预览失败，请稍后重试'
  } finally {
    previewLoading.value = false
  }
}

function openPreview() {
  previewVisible.value = true
  previewText.value = ''
  previewError.value = ''
  void loadPreview()
}

async function copyPreview() {
  if (!previewText.value) return
  if (await copyText(previewText.value)) {
    ElMessage.success('已复制配置预览')
  } else {
    ElMessage.error('复制失败，请手动选择文本复制')
  }
}

async function importRows(input: ParsedParamRow[]) {
  // 同名同值跳过；可重复指令保留多行；其余指令按名称覆盖，未出现过的追加
  const current = await preset.value.api.list().catch(() => [] as ConfigRow[])
  const byName = new Map<string, ConfigRow[]>()
  for (const row of current ?? []) {
    const name = String(row.name ?? '').trim()
    if (!name) continue
    const list = byName.get(name) ?? []
    list.push(row)
    byName.set(name, list)
  }

  const seen = new Set<string>()
  let added = 0
  let updated = 0
  let skipped = 0
  const failed: string[] = []

  for (const row of input) {
    if (row.name === '__raw__') {
      try {
        await preset.value.api.save({
          name: row.name,
          value: row.value,
          ...(preset.value.showEnable ? { enable: true } : {})
        })
        added += 1
      } catch (error) {
        failed.push(`${row.name}: ${(error as Error).message || '保存失败'}`)
      }
      continue
    }
    const name = String(row.name ?? '').trim()
    const value = String(row.value ?? '').trim()
    const candidates = byName.get(name) ?? []
    if (candidates.some((item) => String(item.value ?? '').trim() === value)) {
      skipped += 1
      continue
    }
    if (!isRepeatableParam(name)) {
      if (seen.has(name)) {
        skipped += 1
        continue
      }
      seen.add(name)
    }

    const existing = isRepeatableParam(name) ? undefined : candidates[0]
    try {
      if (existing) {
        await preset.value.api.save({ ...existing, value: row.value })
        existing.value = row.value
        updated += 1
      } else {
        await preset.value.api.save({
          name: row.name,
          value: row.value,
          ...(preset.value.showEnable ? { enable: true } : {})
        })
        candidates.push({ name: row.name, value: row.value } as ConfigRow)
        byName.set(name, candidates)
        added += 1
      }
    } catch (error) {
      failed.push(`${row.name}: ${(error as Error).message || '保存失败'}`)
    }
  }

  selection.value = []
  reload()
  if (failed.length) {
    ElMessage.warning(
      `导入完成：新增 ${added}，覆盖 ${updated}，跳过 ${skipped}，失败 ${failed.length}`
    )
  } else {
    ElMessage.success(
      `导入完成：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过 ${skipped}` : ''}`
    )
  }
}

async function save(values: Record<string, unknown>) {
  await preset.value.api.save(values as unknown as ConfigRow)
  ElMessage.success('已保存')
}

async function toggleEnable(row: Row, value: boolean) {
  try {
    await preset.value.api.save({ ...(row as unknown as ConfigRow), enable: value })
    ElMessage.success(value ? '已启用' : '已停用')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

async function removeOne(row: Row) {
  const name = String(row.name ?? '')
  const confirmed = await ElMessageBox.confirm(`确认删除「${name}」？`, '删除确认', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return

  await preset.value.api.remove(String(row.id))
  ElMessage.success('已删除')
  reload()
}

async function removeSelected() {
  if (selection.value.length === 0) return
  const rows = [...selection.value]
  const confirmed = await ElMessageBox.confirm(`确认删除选中的 ${rows.length} 项？`, '批量删除', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return

  const result = await batchRemove(
    rows,
    (row) => preset.value.api.remove(String(row.id)),
    (row) => String(row.name ?? '未命名参数')
  )
  await reportBatchResult(result)
  selection.value = []
  reload()
}
</script>

<style scoped lang="scss">
.value-cell {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
}

.raw-value {
  max-height: 72px;
  padding: 4px 7px;
  margin: 0;
  overflow: auto;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.7;
  color: #344054;
  white-space: pre-wrap;
  word-break: break-all;
  background: #f8fafc;
  border: 1px solid #eef2f7;
  border-radius: 4px;
}

.drag-handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 28px;
  color: #cbd5e1;
  cursor: grab;
  border-radius: 4px;
  transition: color 0.16s ease;

  &:hover {
    color: #4f46e5;
    background: transparent;
  }

  &:active {
    cursor: grabbing;
  }

  &.disabled {
    color: #e2e8f0;
    cursor: not-allowed;
    background: transparent;
    opacity: 0.7;
  }
}

:deep(.drag-ghost) {
  opacity: 0.35;
}

/* ---------------- 全局参数预览 ---------------- */
.preview-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  margin-bottom: 12px;
}

.preview-file {
  display: inline-flex;
  flex: none;
  gap: 5px;
  align-items: center;
  height: 24px;
  padding: 0 9px;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text);
  background: var(--app-subtle);
  border: 1px solid var(--app-line);
  border-radius: 999px;
}

.preview-hint {
  min-width: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.preview-body {
  overflow: hidden;
  background: #0f141c;
  border: 1px solid var(--app-line);
  border-radius: 10px;
}

.preview-code {
  max-height: min(56vh, 500px);
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 12px;
  line-height: 1.75;
  color: #d6e0ec;
  white-space: pre;
  tab-size: 2;
}

.preview-state {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  min-height: 148px;
  padding: 24px 18px;
  font-size: 12.5px;
  line-height: 1.6;
  color: #8b98ab;
  text-align: center;
}

.preview-state.is-error {
  color: #fca5a5;
}
</style>
