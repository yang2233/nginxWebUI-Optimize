<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="min(760px, 94vw)"
    append-to-body
    destroy-on-close
    @closed="reset"
  >
    <div class="import-hint">
      粘贴 nginx 配置片段，或选择 <code>.conf</code> 文件。注释和空行会被忽略；解析后可以先预览、取消勾选再导入。
    </div>

    <div class="import-section">
      <div class="import-section-head">
        <span class="import-section-title">配置文件</span>
        <span class="import-section-hint">支持 .conf / .txt，单文件不超过 2 MB</span>
      </div>
      <el-upload
        class="import-upload"
        drag
        action="#"
        accept=".conf,.txt,text/plain"
        :auto-upload="false"
        :show-file-list="false"
        :on-change="onUploadChange"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽配置文件到此处，或 <em>点击选择</em></div>
      </el-upload>
      <div v-if="fileName" class="import-file">
        <MetaChip>{{ fileName }}</MetaChip>
        <el-button link size="small" @click="clearFile">移除</el-button>
      </div>
    </div>

    <div class="import-section">
      <div class="import-section-head">
        <span class="import-section-title">配置内容</span>
        <span class="import-section-hint">注释和空行会被忽略</span>
      </div>
      <el-input
        v-model="text"
        type="textarea"
        :rows="7"
        class="import-text"
        :placeholder="placeholder"
        spellcheck="false"
      />
    </div>

    <div class="import-actions">
      <span class="muted">也可以直接粘贴配置片段后解析。</span>
      <el-button type="primary" plain :loading="parsing" @click="parse">
        解析配置
      </el-button>
    </div>

    <div v-if="error" class="import-error">{{ error }}</div>

    <template v-else-if="rows.length">
      <div class="preview-head">
        <span>解析到 {{ rows.length }} 项</span>
        <HintText v-if="overwriteCount" tone="warning">同名 {{ overwriteCount }} 项将覆盖</HintText>
        <HintText v-if="appendCount" tone="info">同名 {{ appendCount }} 项将追加</HintText>
        <HintText v-if="skipCount" tone="muted">重复 {{ skipCount }} 项将跳过</HintText>
        <div class="grow" />
        <span class="muted">默认全部选中</span>
      </div>

      <el-table
        ref="tableRef"
        class="import-preview-table"
        :data="rows"
        size="small"
        max-height="260"
        @selection-change="onSelectionChange"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column label="指令" width="220">
          <template #default="{ row }">
            <MetaChip v-if="row.name === '__raw__'">原始配置</MetaChip>
            <span v-else class="mono">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="值">
          <template #default="{ row }">
            <pre v-if="isBlockValue(row.value)" class="mono value block-value">{{ row.value }}</pre>
            <span v-else class="mono value">{{ row.value }}</span>
          </template>
        </el-table-column>
        <el-table-column label="处理" width="80">
          <template #default="{ row }">
            <StatusText v-if="actionOf(row) === 'raw'" tone="muted">原始</StatusText>
            <StatusText v-else-if="actionOf(row) === 'duplicate'" tone="muted">重复</StatusText>
            <StatusText v-else-if="actionOf(row) === 'append'" tone="success">追加</StatusText>
            <StatusText v-else-if="actionOf(row) === 'overwrite'" tone="warning">覆盖</StatusText>
            <StatusText v-else-if="actionOf(row) === 'ignore'" tone="muted">忽略</StatusText>
            <StatusText v-else-if="actionOf(row) === 'unselected'" tone="muted">未选</StatusText>
            <StatusText v-else tone="success">新增</StatusText>
          </template>
        </el-table-column>
      </el-table>
    </template>

    <div v-if="warnings.length" class="import-warning-row">
      <HintTip tone="warning" :label="`${warnings.length} 项未导入`" title="以下内容未导入" :width="440">
        <ul>
          <li v-for="(item, index) in warnings" :key="index">{{ item }}</li>
        </ul>
      </HintTip>
      <span class="muted">不影响其余配置导入</span>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="selected.length === 0" @click="confirm">
        导入 {{ selected.length }} 项
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { UploadFile } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import HintText from '@/components/HintText.vue'
import HintTip from '@/components/HintTip.vue'
import MetaChip from '@/components/MetaChip.vue'
import StatusText from '@/components/StatusText.vue'
import { parseParams, type ParamImportContext, type ParsedParamRow } from '@/api/conf'
import { isRepeatableParam } from '@/composables/useParamImport'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title?: string
    context: ParamImportContext
    /** 当前已有的指令名，用于标记「覆盖 / 追加」 */
    existingNames?: string[]
    /** 当前已有的参数（名称 + 值），用于识别同名同值、导入时跳过 */
    existingRows?: Array<{ name?: string; value?: string }>
  }>(),
  { title: '从配置导入', existingNames: () => [], existingRows: () => [] }
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'import', rows: ParsedParamRow[]): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const text = ref('')
const fileName = ref('')
const rows = ref<ParsedParamRow[]>([])
const warnings = ref<string[]>([])
const selected = ref<ParsedParamRow[]>([])
const parsing = ref(false)
const error = ref('')
const tableRef = ref<{ toggleAllSelection: () => void }>()

const existingSet = computed(() => {
  const set = new Set<string>()
  for (const name of props.existingNames) {
    const trimmed = String(name ?? '').trim()
    if (trimmed && trimmed !== '__raw__') set.add(trimmed)
  }
  for (const row of props.existingRows) {
    const name = String(row.name ?? '').trim()
    if (name && name !== '__raw__') set.add(name)
  }
  return set
})

const existingPairSet = computed(() => {
  const set = new Set<string>()
  for (const row of props.existingRows) {
    const name = String(row.name ?? '').trim()
    if (!name || name === '__raw__') continue
    set.add(`${name}\u0000${String(row.value ?? '').trim()}`)
  }
  return set
})

type ImportAction =
  | 'raw'
  | 'duplicate'
  | 'append'
  | 'overwrite'
  | 'add'
  | 'ignore'
  | 'unselected'

/**
 * 按与 mergeParsedParams 相同的规则，预先算出每一行导入后的处理方式；
 * 勾选变化时会重新计算，未勾选的行不参与模拟。
 */
const rowActions = computed(() => {
  const selectedSet = new Set(selected.value)
  const pairs = new Set(existingPairSet.value)
  const names = new Set(existingSet.value)
  const seen = new Set<string>()
  const actions = new Map<ParsedParamRow, ImportAction>()

  for (const row of rows.value) {
    if (!selectedSet.has(row)) {
      actions.set(row, 'unselected')
      continue
    }
    if (row.name === '__raw__') {
      actions.set(row, 'raw')
      continue
    }
    const name = String(row.name ?? '').trim()
    const value = String(row.value ?? '').trim()
    const key = `${name}\u0000${value}`
    if (pairs.has(key)) {
      actions.set(row, 'duplicate')
      continue
    }
    if (isRepeatableParam(name)) {
      actions.set(row, names.has(name) ? 'append' : 'add')
      pairs.add(key)
      names.add(name)
      continue
    }
    if (seen.has(name)) {
      actions.set(row, 'ignore')
      continue
    }
    seen.add(name)
    if (names.has(name)) {
      actions.set(row, 'overwrite')
    } else {
      actions.set(row, 'add')
      names.add(name)
    }
    pairs.add(key)
  }
  return actions
})

function actionOf(row: unknown): ImportAction {
  const typed = row as ParsedParamRow
  return rowActions.value.get(typed) ?? (typed?.name === '__raw__' ? 'raw' : 'add')
}

const overwriteCount = computed(
  () => [...rowActions.value.values()].filter((action) => action === 'overwrite').length
)
const appendCount = computed(
  () => [...rowActions.value.values()].filter((action) => action === 'append').length
)
const skipCount = computed(
  () =>
    [...rowActions.value.values()].filter(
      (action) => action === 'duplicate' || action === 'ignore'
    ).length
)

const placeholder = computed(() => {
  if (props.context === 'basic') {
    return '例如：\nworker_processes auto;\nevents {\n    worker_connections 1024;\n}'
  }
  if (props.context === 'template') {
    return '例如：\ngzip on;\ngzip_min_length 1k;\nproxy_read_timeout 60s;'
  }
  return '例如：\nclient_max_body_size 20m;\nkeepalive_timeout 65;'
})

function isBlockValue(value: unknown): boolean {
  const text = String(value ?? '').trim()
  return text.startsWith('{') && text.endsWith('}')
}

function onSelectionChange(selection: ParsedParamRow[]) {
  selected.value = selection
}

function reset() {
  text.value = ''
  fileName.value = ''
  rows.value = []
  warnings.value = []
  selected.value = []
  error.value = ''
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset()
  }
)

async function onUploadChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return
  if (file.size > 2 * 1024 * 1024) {
    error.value = '文件超过 2 MB，请拆分后再导入'
    return
  }
  fileName.value = file.name
  text.value = await file.text()
  await parse()
}

function clearFile() {
  fileName.value = ''
  rows.value = []
  selected.value = []
  error.value = ''
}

async function parse() {
  if (!text.value.trim()) {
    error.value = '请先粘贴配置内容或选择文件'
    rows.value = []
    return
  }
  parsing.value = true
  error.value = ''
  rows.value = []
  warnings.value = []
  selected.value = []
  try {
    const result = await parseParams(text.value, props.context)
    rows.value = result.rows
    warnings.value = result.warnings ?? []
    await nextTick()
    tableRef.value?.toggleAllSelection()
  } catch (err) {
    error.value = (err as Error).message || '解析失败'
  } finally {
    parsing.value = false
  }
}

function confirm() {
  if (selected.value.length === 0) return
  emit(
    'import',
    selected.value.map((row) => ({ name: row.name, value: row.value }))
  )
  visible.value = false
}
</script>

<style scoped lang="scss">
.import-hint {
  margin-bottom: 16px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--app-text-2);

  code {
    padding: 1px 4px;
    font-family: ui-monospace, Consolas, monospace;
    background: var(--app-subtle);
    border-radius: 3px;
  }
}

.import-section {
  margin-top: 14px;
}

.import-section-head {
  display: flex;
  gap: 12px;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 8px;
}

.import-section-title {
  font-size: 12px;
  font-weight: 600;
  color: #101828;
}

.import-section-hint {
  font-size: 11.5px;
  color: #98a2b3;
}

.import-upload {
  width: 100%;

  :deep(.el-upload) {
    width: 100%;
  }

  :deep(.el-upload-dragger) {
    padding: 18px 12px;
    background: #fafbfc;
    border: 1px dashed #d0d5dd;
    border-radius: 8px;
    transition:
      border-color 0.16s ease,
      background-color 0.16s ease;
  }

  :deep(.el-upload-dragger:hover) {
    background: #f8fafc;
    border-color: #4f46e5;
  }

  :deep(.el-icon--upload) {
    margin-bottom: 4px;
    font-size: 24px;
    color: #98a2b3;
  }

  :deep(.el-upload__text) {
    font-size: 12px;
    color: #667085;
  }

  :deep(.el-upload__text em) {
    font-style: normal;
    color: #4f46e5;
  }
}

.import-file {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.import-actions {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}

.import-text {
  :deep(textarea) {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    line-height: 1.7;
  }
}

.import-error {
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-color-danger);
}

.preview-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 12px 0 6px;
  font-size: 12px;
  color: var(--app-text-2);
}

.value {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.block-value {
  max-height: 90px;
  margin: 0;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.import-preview-table {
  margin-top: 10px;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 8px;

  :deep(.el-table) {
    font-size: 12px;
    --el-table-border-color: #f3f4f6;
  }

  :deep(th.el-table__cell) {
    height: 38px;
    padding: 0;
    font-size: 11.5px;
    font-weight: 500;
    color: #667085;
    background: #fafafa;
    border-bottom: 1px solid #e5e7eb;
  }

  :deep(td.el-table__cell) {
    padding: 9px 0;
    border-bottom: 1px solid #f3f4f6;
  }

  :deep(.cell) {
    padding: 0 10px;
  }
}

.import-warning-row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.mono {
  font-family: ui-monospace, Consolas, monospace;
}
</style>
