<template>
  <el-dialog
    :model-value="modelValue"
    :title="`${title}建议配置`"
    width="min(820px, 94vw)"
    top="5vh"
    class="config-wizard"
    @update:model-value="emit('update:modelValue', $event)"
    @open="onOpen"
  >
    <div class="wizard-intro">
      <div class="intro-head">
        <span class="intro-title">通用推荐</span>
        <span class="intro-count">{{ rows.length }}</span>
      </div>
      <div class="intro-desc">以下为常用配置项，可以修改后应用；同名指令更新，相同值跳过。</div>
    </div>

    <div class="wizard-rows" v-loading="loading" element-loading-text="正在加载建议配置…">
      <div v-for="row in rows" :key="row.key" class="wizard-row">
        <el-checkbox v-model="row.checked" />
        <el-input v-model="row.name" size="small" placeholder="例如 gzip" />
        <el-input
          v-model="row.value"
          type="textarea"
          size="small"
          :autosize="{ minRows: 1, maxRows: 4 }"
          placeholder="指令值，不需要写结尾分号"
        />
        <span
          class="row-state"
          :class="`is-${status(row).type}`"
          :title="currentTitle(row)"
          :aria-label="status(row).label"
        >
          {{ status(row).label }}
        </span>
        <button type="button" class="remove-row" aria-label="移除这一行" @click="removeRow(row.key)">
          <el-icon><Delete /></el-icon>
        </button>
      </div>

      <div v-if="!rows.length" class="wizard-empty">还没有建议行，点击下方「恢复推荐」或「添加一行」。</div>
    </div>

    <div class="rows-actions">
      <div class="rows-buttons">
        <el-button text size="small" @click="reset">恢复推荐</el-button>
        <el-button text size="small" @click="addRow">添加一行</el-button>
      </div>
      <span class="wizard-summary">
        已选 {{ selectedCount }} 项：新增 {{ counts.created }} / 更新 {{ counts.updated }} / 跳过 {{ counts.skipped }}
      </span>
    </div>

    <template #footer>
      <div class="wizard-footer">
        <el-button @click="close">取消</el-button>
        <el-button type="primary" :loading="applying" :disabled="!rows.length" @click="apply">
          应用配置
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Delete } from '@element-plus/icons-vue'
import { applyConfigPreset, basicApi, httpApi, streamApi, type ConfigRow } from '@/api/config'
import {
  isRepeatableDirective,
  recommendedByKind,
  type SuggestedParam,
  type SuggestionKind
} from './suggestions'

const props = defineProps<{
  modelValue: boolean
  kind: SuggestionKind
  title: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  applied: []
}>()

interface DraftRow {
  key: string
  name: string
  value: string
  checked: boolean
}

const rows = ref<DraftRow[]>([])
const existing = ref<ConfigRow[]>([])
const loading = ref(false)
const applying = ref(false)
let rowSeq = 0

const existingByName = computed(() => {
  const map = new Map<string, ConfigRow[]>()
  for (const row of existing.value) {
    const name = String(row.name ?? '').trim()
    if (!name) continue
    map.set(name, [...(map.get(name) ?? []), row])
  }
  return map
})

const selectedRows = computed(() => rows.value.filter((row) => row.checked))
const selectedCount = computed(() => selectedRows.value.length)

const counts = computed(() => {
  const result = { created: 0, updated: 0, skipped: 0 }
  for (const row of selectedRows.value) {
    const state = status(row)
    if (state.label === '存在') result.skipped += 1
    else if (state.label === '更新') result.updated += 1
    else result.created += 1
  }
  return result
})

function draftRows(items: readonly SuggestedParam[]): DraftRow[] {
  return items.map((param) => ({
    key: `row-${++rowSeq}`,
    name: param.name,
    value: param.value,
    checked: true
  }))
}

function reset() {
  rows.value = draftRows(recommendedByKind[props.kind])
}

async function loadExisting() {
  loading.value = true
  try {
    const api = props.kind === 'basic' ? basicApi : props.kind === 'http' ? httpApi : streamApi
    existing.value = (await api.list()) ?? []
  } catch {
    existing.value = []
  } finally {
    loading.value = false
  }
}

async function onOpen() {
  reset()
  await loadExisting()
}

function status(row: DraftRow): { label: string; type: 'success' | 'warning' | 'info' } {
  const name = row.name.trim()
  const value = row.value.trim()
  const matches = existingByName.value.get(name) ?? []
  if (matches.some((item) => String(item.value ?? '').trim() === value)) {
    return { label: '存在', type: 'info' }
  }
  if (!matches.length) return { label: '新增', type: 'success' }
  return isRepeatableDirective(name)
    ? { label: '追加', type: 'success' }
    : { label: '更新', type: 'warning' }
}

function currentTitle(row: DraftRow): string {
  const matches = existingByName.value.get(row.name.trim()) ?? []
  if (!matches.length) return '当前没有同名指令'
  if (isRepeatableDirective(row.name)) return `当前已有 ${matches.length} 条同名指令`
  return `当前值：${String(matches[0].value ?? '')}`
}

function addRow() {
  rows.value.push({ key: `row-${++rowSeq}`, name: '', value: '', checked: true })
}

function removeRow(key: string) {
  rows.value = rows.value.filter((row) => row.key !== key)
}

function close() {
  emit('update:modelValue', false)
}

async function apply() {
  const payload = selectedRows.value
    .map((row) => ({ name: row.name.trim(), value: row.value.trim() }))
    .filter((row) => row.name || row.value)

  if (!payload.length) {
    ElMessage.warning('请至少勾选一条建议配置')
    return
  }
  if (payload.some((row) => !row.name || !row.value)) {
    ElMessage.warning('指令和值不能为空；不需要的行可以取消勾选或删除')
    return
  }

  applying.value = true
  try {
    const result = await applyConfigPreset(props.kind, payload)
    ElMessage.success(
      `已应用：新增 ${result.created}，更新 ${result.updated}，跳过 ${result.skipped}`
    )
    emit('applied')
    close()
  } catch (error) {
    ElMessage.error((error as Error).message || '应用建议配置失败')
  } finally {
    applying.value = false
  }
}
</script>

<style scoped lang="scss">
.wizard-intro {
  margin-bottom: 12px;
  padding: 0 2px;
}

.intro-head {
  display: flex;
  gap: 8px;
  align-items: center;

  &::before {
    flex: none;
    width: 4px;
    height: 16px;
    content: '';
    background: #4f46e5;
    border-radius: 2px;
  }
}

.intro-title {
  font-size: 15px;
  font-weight: 600;
  color: #101828;
}

.intro-desc {
  margin-top: 6px;
  padding-left: 12px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.intro-count {
  min-width: 22px;
  padding: 2px 8px;
  margin-left: 2px;
  font-size: 11px;
  font-weight: 500;
  color: #667085;
  text-align: center;
  background: #f2f4f7;
  border-radius: 999px;
}

.wizard-rows {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 180px;
}

/* 整个弹窗内容区统一滚动，避免内层小列表和外层页面抢滚轮 */
:global(.config-wizard .el-dialog__body) {
  max-height: calc(100vh - 230px);
  padding-top: 8px;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
}

.wizard-row {
  display: grid;
  grid-template-columns: 26px minmax(150px, 200px) minmax(220px, 1fr) 70px 26px;
  gap: 8px;
  align-items: center;
  padding: 9px 12px;
  background: #f9fafb;
  border: 1px solid #f3f4f6;
  border-radius: 6px;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;

  &:hover {
    background: #f5f7fa;
    border-color: #eef1f5;
  }

  &:focus-within {
    background: #fff;
    border-color: rgba(79, 70, 229, 0.18);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.06);
  }

  :deep(.el-input__wrapper) {
    min-height: 30px;
    padding: 0 8px;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    box-shadow: none !important;
  }

  :deep(.el-input__inner) {
    font-size: 12.5px;
    color: #344054;
  }

  :deep(.el-textarea__inner) {
    padding: 6px 8px;
    font-size: 12px;
    color: #344054;
    background: transparent;
    border: 1px solid transparent;
    box-shadow: none !important;
  }

  &:hover :deep(.el-input__wrapper) {
    background: #fff;
    border-color: #e8edf3;
  }

  &:hover :deep(.el-textarea__inner) {
    background: #fff;
    border-color: #e8edf3;
  }

  :deep(.el-input__wrapper.is-focus),
  :deep(.el-textarea__inner:focus) {
    background: #fff;
    border-color: rgba(79, 70, 229, 0.45);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
  }
}

.remove-row {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  color: var(--app-text-3);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;

  &:hover {
    color: var(--el-color-danger);
    background: rgba(239, 68, 68, 0.08);
  }
}

.row-state {
  justify-self: start;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.4;
  color: #98a2b3;
  white-space: nowrap;
}

.row-state.is-success {
  color: #16a34a;
}

.row-state.is-warning {
  color: #d97706;
}

.wizard-empty {
  padding: 34px 16px;
  font-size: 12px;
  color: var(--app-text-3);
  text-align: center;
}

.rows-actions {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 2px 0;
}

.rows-buttons {
  display: flex;
  gap: 2px;
}

.wizard-summary {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.wizard-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
