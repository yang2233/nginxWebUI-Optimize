<template>
  <div class="param-table" :class="{ 'has-position': showPosition, 'is-plain': plain }">
    <div
      v-if="modelValue.length"
      ref="listRef"
      class="pt-list"
      @dragover.prevent="onDragOver"
      @dragleave="onDragLeave"
      @drop.prevent="onDrop"
    >
      <div class="pt-head">
        <span class="pt-drag-head" aria-hidden="true" />
        <span class="pt-name">参数名</span>
        <span class="pt-value">参数值</span>
        <el-tooltip
          v-if="showPosition"
          content="追加：放在自动生成的指令之后；前置：放在自动生成的指令之前"
          placement="top"
        >
          <span class="pt-pos">位置</span>
        </el-tooltip>
        <span class="pt-op" />
      </div>

      <div
        v-for="(row, index) in modelValue"
        :key="rowKey(row)"
        class="pt-row"
        :class="{
          'pt-row-raw': row.name === RAW_PARAM,
          'has-conflict': !!rowConflicts[index],
          'is-info-conflict': rowConflicts[index]?.tone === 'info',
          'is-dragging': dragIndex === index,
          'is-drop-before':
            dragIndex !== null && dropIndex === index && index !== dragIndex && index !== dragIndex + 1
        }"
      >
        <span
          class="pt-drag"
          :class="{ 'is-disabled': modelValue.length < 2 }"
          role="button"
          :tabindex="modelValue.length > 1 ? 0 : -1"
          :draggable="modelValue.length > 1"
          :aria-label="`调整第 ${index + 1} 个参数的位置`"
          title="拖动调整顺序；聚焦后按 ↑ / ↓ 也可以移动"
          @dragstart="onDragStart(index, $event)"
          @dragend="resetDrag"
          @keydown.up.prevent="moveTo(index, index - 1)"
          @keydown.down.prevent="moveTo(index, index + 1)"
        >
          <DragGrip />
        </span>
        <template v-if="row.name === RAW_PARAM">
          <div class="pt-raw-block">
            <el-input
              v-model="row.value"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 10 }"
              placeholder="if (...) { ... }"
              class="pt-value pt-raw"
              aria-label="原始配置"
              title="原始配置"
            />
          </div>
        </template>
        <template v-else-if="row.templateValue">
          <MetaChip class="pt-name">
            {{ row.templateName || nameOfTemplate(String(row.templateValue)) }}
          </MetaChip>
          <span class="pt-value pt-template-hint">由模板展开</span>
        </template>
        <template v-else>
          <el-input v-model="row.name" size="small" placeholder="参数名" class="pt-name" />
          <el-input v-model="row.value" size="small" placeholder="参数值" class="pt-value" />
        </template>

        <el-select
          v-if="showPosition"
          v-model="row.position"
          size="small"
          class="pt-pos"
          title="插入位置"
        >
          <el-option label="追加" :value="0" />
          <el-option label="前置" :value="1" />
        </el-select>
        <el-button
          link
          type="danger"
          :icon="Delete"
          class="pt-op"
          title="删除参数"
          @click="remove(index)"
        />

        <div
          v-if="rowConflicts[index]"
          class="pt-conflict"
          :class="{ 'is-info': rowConflicts[index]?.tone === 'info' }"
        >
          <el-icon class="pt-conflict-icon">
            <InfoFilled v-if="rowConflicts[index]?.tone === 'info'" />
            <WarningFilled v-else />
          </el-icon>
          <span>{{ rowConflicts[index]?.message }}</span>
        </div>
      </div>

      <div
        v-if="dragIndex !== null && dropIndex === modelValue.length && dragIndex !== modelValue.length - 1"
        class="pt-drop-tail"
      />
    </div>

    <div v-if="!modelValue.length" class="pt-empty">
      <el-icon class="pt-empty-icon"><DocumentAdd /></el-icon>
      <div class="pt-empty-text">
        <span class="pt-empty-title">暂无参数</span>
        <span class="pt-empty-hint">点击下方「添加参数」逐条添加，或从模板 / 配置导入</span>
      </div>
    </div>

    <div class="pt-footer">
      <span v-if="modelValue.length > 1" class="pt-hint">拖动左侧图标可调整顺序</span>
      <el-button class="pt-add" size="small" type="primary" plain :icon="Plus" @click="add">添加参数</el-button>

      <template v-if="plain">
        <el-button class="pt-add pt-raw-btn" size="small" type="primary" plain :icon="Plus" @click="addRaw">
          添加原始参数
        </el-button>
        <el-popover
          v-model:visible="moreOpen"
          placement="top-end"
          :width="220"
          trigger="click"
          popper-class="pt-more-pop"
        >
          <template #reference>
            <el-button
              class="pt-more-btn pt-more-icon"
              size="small"
              :icon="MoreFilled"
              title="更多"
              aria-label="更多"
            />
          </template>

          <div class="pt-more">
            <template v-if="showTemplateAdd">
              <div class="pt-more-label">从模板添加</div>
              <template v-if="templates.length">
                <el-input
                  v-if="templates.length > 5"
                  v-model="templateFilter"
                  class="pt-template-search"
                  size="small"
                  clearable
                  placeholder="搜索模板"
                />
                <div v-if="visibleTemplates.length" class="pt-more-list">
                  <button
                    v-for="item in visibleTemplates"
                    :key="item.id ?? item.name"
                    type="button"
                    class="pt-more-item"
                    @click="addTemplateAndClose(item.id ?? '')"
                  >
                    {{ item.name }}
                  </button>
                </div>
                <div v-else class="pt-more-empty">没有匹配的模板</div>
                <div v-if="hiddenTemplateCount" class="pt-more-more">
                  还有 {{ hiddenTemplateCount }} 个，继续输入关键字查找
                </div>
              </template>
              <div v-else class="pt-more-empty">暂无参数模板</div>
              <div class="pt-more-divider" />
            </template>

            <div class="pt-more-slot" @click="moreOpen = false">
              <slot name="footer-actions" />
            </div>
          </div>
        </el-popover>
      </template>

      <template v-else>
        <el-dropdown
          v-if="showTemplateAdd && templates.length"
          trigger="click"
          @command="addTemplate"
        >
          <el-button size="small" type="primary" plain :loading="templateLoading">
            从模板添加
            <el-icon class="el-icon--right"><ArrowDown /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="item in templates" :key="item.id ?? item.name" :command="item.id ?? ''">
                {{ item.name }}
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-tooltip v-else-if="showTemplateAdd" content="暂无参数模板，请先到「参数模板」创建" placement="top">
          <el-button size="small" type="primary" plain disabled>从模板添加</el-button>
        </el-tooltip>

        <slot name="footer-actions" />

        <el-button size="small" type="primary" plain @click="addRaw">添加原始参数</el-button>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowDown, Delete, InfoFilled, MoreFilled, Plus, WarningFilled } from '@element-plus/icons-vue'
import { fetchTemplateDetail } from '@/api/template'
import DragGrip from '@/components/DragGrip.vue'
import MetaChip from '@/components/MetaChip.vue'

export interface ParamRow {
  name: string
  value: string
  position?: number
  /** 参数模板 ID：有值时保存的是模板引用，由后端展开为多行 */
  templateValue?: string
  templateName?: string
}

/** 参数与开关/表单自动生成指令的冲突提示（key 为小写指令名） */
export interface ParamConflict {
  message: string
  tone?: 'info' | 'warning'
}

export interface ParamTemplateOption {
  id?: string
  name: string
}

const RAW_PARAM = '__raw__'

const props = withDefaults(
  defineProps<{
    modelValue: ParamRow[]
    /** 是否显示"前置/追加"选择（server/location/upstream 用，模板参数不需要） */
    showPosition?: boolean
    /** 可选的参数模板（server / location 参数用） */
    templates?: ParamTemplateOption[]
    /** 是否显示“从参数模板添加”（模板编辑页自身不再嵌套添加） */
    showTemplateAdd?: boolean
    /** 与开关自动生成指令的冲突：指令名（小写）→ 提示 */
    conflicts?: Record<string, ParamConflict>
    /** 无表头、无外框的轻量列表样式（反向代理编辑弹窗） */
    plain?: boolean
  }>(),
  { showPosition: false, templates: () => [], showTemplateAdd: true, conflicts: () => ({}), plain: false }
)

const emit = defineEmits<{ (e: 'update:modelValue', value: ParamRow[]): void }>()
const templateLoading = ref(false)
const moreOpen = ref(false)
const templateFilter = ref('')

const filteredTemplates = computed(() => {
  const q = templateFilter.value.trim().toLowerCase()
  if (!q) return props.templates
  return props.templates.filter((item) => item.name.toLowerCase().includes(q))
})

const visibleTemplates = computed(() => {
  const limit = templateFilter.value.trim() ? 12 : 5
  return filteredTemplates.value.slice(0, limit)
})

const hiddenTemplateCount = computed(() =>
  Math.max(0, filteredTemplates.value.length - visibleTemplates.value.length)
)

watch(moreOpen, (open) => {
  if (open) templateFilter.value = ''
})

const listRef = ref<HTMLElement>()
const dragIndex = ref<number | null>(null)
const dropIndex = ref<number | null>(null)

/**
 * 参数行没有数据库 ID（模板展开、导入都会临时生成），
 * 用对象身份生成 v-for key，拖拽/上下移动时 Vue 才能带着输入框状态一起移动。
 */
const rowKeyMap = new WeakMap<ParamRow, number>()
let rowKeySeed = 0

function rowKey(row: ParamRow): number {
  let key = rowKeyMap.get(row)
  if (key === undefined) {
    rowKeySeed += 1
    key = rowKeySeed
    rowKeyMap.set(row, key)
  }
  return key
}

/** 按当前行顺序取出冲突提示，供模板直接按 index 使用 */
const rowConflicts = computed<Array<ParamConflict | undefined>>(() =>
  props.modelValue.map((row) => {
    const name = String(row.name ?? '').trim().toLowerCase()
    return name ? props.conflicts[name] : undefined
  })
)

function moveTo(from: number, to: number) {
  if (from === to || to < 0 || to >= props.modelValue.length) return
  const next = [...props.modelValue]
  const [moved] = next.splice(from, 1)
  if (!moved) return
  next.splice(to, 0, moved)
  emit('update:modelValue', next)
}

function resetDrag() {
  dragIndex.value = null
  dropIndex.value = null
}

/** 根据鼠标位置算出插入下标：落在某行上半区就插到它前面 */
function dropTargetIndex(clientY: number): number {
  const rows = Array.from(listRef.value?.querySelectorAll<HTMLElement>('.pt-row') ?? [])
  for (let i = 0; i < rows.length; i += 1) {
    const rect = rows[i].getBoundingClientRect()
    if (clientY < rect.top + rect.height / 2) return i
  }
  return rows.length
}

function onDragStart(index: number, event: DragEvent) {
  if (props.modelValue.length < 2) return
  dragIndex.value = index
  dropIndex.value = index

  const handle = event.currentTarget as HTMLElement | null
  const row = handle?.closest<HTMLElement>('.pt-row') ?? null
  if (!event.dataTransfer) return
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', String(index))
  if (row) {
    const rect = row.getBoundingClientRect()
    try {
      event.dataTransfer.setDragImage(row, Math.min(28, rect.width / 2), Math.min(20, rect.height / 2))
    } catch {
      // 个别浏览器不支持自定义拖拽图，退回默认样式即可
    }
  }
}

function onDragOver(event: DragEvent) {
  if (dragIndex.value === null) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  dropIndex.value = dropTargetIndex(event.clientY)
}

function onDragLeave(event: DragEvent) {
  if (dragIndex.value === null || event.relatedTarget === null) return
  const list = listRef.value
  const related = event.relatedTarget as Node
  if (list?.contains(related)) return
  dropIndex.value = null
}

function onDrop(event: DragEvent) {
  event.preventDefault()
  const from = dragIndex.value
  const to = dropIndex.value
  resetDrag()
  if (from === null || to === null) return
  moveTo(from, to > from ? to - 1 : to)
}

function nameOfTemplate(id: string): string {
  return props.templates.find((item) => item.id === id)?.name ?? id
}

function add() {
  emit('update:modelValue', [...props.modelValue, { name: '', value: '', position: 0 }])
}

function addRaw() {
  emit('update:modelValue', [...props.modelValue, { name: RAW_PARAM, value: '', position: 0 }])
}

async function addTemplateAndClose(id: string) {
  moreOpen.value = false
  await addTemplate(id)
}

async function addTemplate(id: string) {
  if (!id) return
  const template = props.templates.find((item) => item.id === id)
  templateLoading.value = true
  try {
    const detail = await fetchTemplateDetail(id)
    const incoming = (detail.paramList ?? []).map((row) => ({
      name: String(row.name ?? ''),
      value: String(row.value ?? ''),
      position: row.position ?? 0
    }))
    if (!incoming.length) {
      ElMessage.warning('该参数模板暂无参数')
      return
    }
    const duplicated = incoming.every((row) =>
      props.modelValue.some((item) => item.name === row.name && item.value === row.value)
    )
    if (duplicated) {
      ElMessage.warning('该模板参数已经添加过了')
      return
    }
    emit('update:modelValue', [...props.modelValue, ...incoming])
  } catch (error) {
    ElMessage.error((error as Error).message || `读取模板「${template?.name ?? ''}」失败`)
  } finally {
    templateLoading.value = false
  }
}

function remove(index: number) {
  const next = [...props.modelValue]
  next.splice(index, 1)
  emit('update:modelValue', next)
}

/**
 * 兼容历史数据里保存的模板引用：打开弹窗时把引用展开成实际参数，
 * 避免只显示“由模板展开”但看不到参数值。
 */
const templateParamCache = new Map<string, ParamRow[]>()
let expandingTemplates = false

watch(
  () => props.modelValue,
  async (rows) => {
    const refs = rows.filter((row) => row.templateValue)
    if (!refs.length || expandingTemplates) return

    const ids = [...new Set(refs.map((row) => String(row.templateValue)))]
    const missing = ids.filter((id) => !templateParamCache.has(id))
    if (missing.length) {
      expandingTemplates = true
      try {
        await Promise.all(
          missing.map(async (id) => {
            try {
              const detail = await fetchTemplateDetail(id)
              templateParamCache.set(
                id,
                (detail.paramList ?? []).map((row) => ({
                  name: String(row.name ?? ''),
                  value: String(row.value ?? ''),
                  position: row.position ?? 0
                }))
              )
            } catch {
              // 读取失败时保留模板引用，下次打开可继续重试
            }
          })
        )
      } finally {
        expandingTemplates = false
      }
    }

    if (!ids.some((id) => templateParamCache.has(id))) return
    const existing = new Set(
      rows.filter((row) => !row.templateValue).map((row) => `${row.name}\u0000${row.value}`)
    )
    const next: ParamRow[] = []
    let changed = false
    for (const row of rows) {
      if (!row.templateValue) {
        next.push(row)
        continue
      }
      const params = templateParamCache.get(String(row.templateValue))
      if (!params?.length) {
        next.push(row)
        continue
      }
      changed = true
      for (const param of params) {
        const key = `${param.name}\u0000${param.value}`
        if (existing.has(key)) continue
        existing.add(key)
        next.push(param)
      }
    }
    if (changed) emit('update:modelValue', next)
  },
  { immediate: true }
)
</script>

<style scoped lang="scss">
.param-table {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.pt-hint {
  margin-right: auto;
  font-size: 11px;
  line-height: 1.5;
  color: #94a3b8;
}

.pt-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  padding: 4px 6px 0;

  :deep(.el-button) {
    margin-left: 0;
  }

  :slotted(.el-button) {
    margin-left: 0;
  }
}

.pt-empty {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 12px 14px;
  margin: 0 0 8px;
  background: #f8fafc;
  border: 1px dashed #e2e8f0;
  border-radius: 8px;
}

.pt-empty-icon {
  flex: none;
  font-size: 18px;
  color: #c7d2fe;
}

.pt-empty-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.pt-empty-title {
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
}

.pt-empty-hint {
  font-size: 11px;
  line-height: 1.5;
  color: #94a3b8;
}

.pt-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.pt-head,
.pt-row {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) minmax(0, 1.5fr) 26px;
  gap: 8px;
  align-items: center;
}

.has-position .pt-head,
.has-position .pt-row {
  grid-template-columns: 22px minmax(0, 1fr) minmax(0, 1.4fr) 104px 26px;
}

.pt-head {
  padding: 2px 8px 4px;
  font-size: 11px;
  font-weight: 500;
  color: #64748b;
}

.pt-row {
  position: relative;
  padding: 4px 8px;
  background: #fff;
  border: 1px solid #e8edf3;
  border-radius: 6px;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease,
    opacity 0.15s ease;

  &:hover {
    border-color: #cbd5e1;
  }

  &:focus-within {
    border-color: #a5b4fc;
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.08);
  }

  &.pt-row-raw {
    align-items: center;
    padding-top: 7px;
    background: #fffdf8;
    border-color: #f2e3c6;
  }

  &.is-dragging {
    opacity: 0.4;
    border-style: dashed;
  }

  &.is-drop-before::before {
    position: absolute;
    top: -3px;
    right: 6px;
    left: 6px;
    z-index: 1;
    height: 2px;
    content: '';
    background: #6366f1;
    border-radius: 2px;
  }
}

.pt-row.has-conflict {
  background: #fffcf4;
  border-color: #f0d8a6;

  &.is-info-conflict {
    background: #f8faff;
    border-color: #e1e8f8;
  }
}

.pt-conflict {
  display: flex;
  grid-column: 2 / -1;
  gap: 4px;
  align-items: flex-start;
  margin-top: 3px;
  font-size: 10.5px;
  line-height: 1.5;
  color: #b45309;
}

.pt-conflict.is-info {
  color: #6366f1;
}

.pt-conflict-icon {
  flex: none;
  margin-top: 1px;
  font-size: 12px;
}

.pt-drop-tail {
  height: 2px;
  margin: 1px 6px 0;
  background: #6366f1;
  border-radius: 2px;
}

.pt-drag-head {
  width: 22px;
}

.pt-drag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 24px;
  color: #cbd5e1;
  cursor: grab;
  border-radius: 4px;
  user-select: none;
  transition:
    color 0.15s ease,
    background 0.15s ease;

  &:hover {
    color: #6366f1;
    background: #eef2ff;
  }

  &:active {
    cursor: grabbing;
  }

  &:focus-visible {
    color: #6366f1;
    outline: none;
    box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.3);
  }

  &.is-disabled {
    cursor: default;
    opacity: 0.35;

    &:hover {
      color: #cbd5e1;
      background: transparent;
    }
  }

  :deep(.el-icon) {
    font-size: 14px;
  }
}

.pt-row :deep(.el-input__inner) {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}

.pt-name,
.pt-value {
  min-width: 0;
}

.pt-raw-block {
  display: flex;
  grid-column: 2 / 4;
  flex-direction: column;
  gap: 0;
  min-width: 0;
}

.pt-raw {
  :deep(.el-textarea__inner) {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    line-height: 1.6;
  }
}

.pt-template-hint {
  padding-left: 2px;
  font-size: 11px;
  color: #94a3b8;
}

.pt-pos {
  width: 100%;
}

.pt-op {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  color: #94a3b8;
  border-radius: 5px;

  &:hover {
    color: #e11d48;
    background: #fff1f2;
  }
}

:deep(.pt-op.el-button.is-link) {
  color: #94a3b8;
}

:deep(.pt-op.el-button.is-link:hover) {
  color: #e11d48;
}

@media (max-width: 560px) {
  .pt-footer {
    flex-wrap: wrap;
    gap: 6px;
  }

  .pt-template-select {
    width: 100%;
  }

  .pt-footer .grow {
    display: none;
  }

  .pt-head,
  .pt-row,
  .has-position .pt-head,
  .has-position .pt-row {
    grid-template-columns: 1fr;
  }

  .pt-drag {
    justify-self: start;
  }

  .pt-conflict {
    grid-column: 1 / -1;
  }

  .pt-head {
    display: none;
  }

  .pt-row {
    gap: 6px;
  }

  .pt-pos {
    width: 100%;
  }

  .pt-op {
    justify-self: end;
  }
}

/* --------------------------------------------------------------------------
   反向代理编辑弹窗：无表头、无外框的轻量列表
   -------------------------------------------------------------------------- */
.param-table.is-plain {
  gap: 0;
}

.param-table.is-plain .pt-list {
  gap: 10px;
  padding: 0;
  background: transparent;
  border: 0;
  border-radius: 0;
}

.param-table.is-plain .pt-head {
  display: none;
}

.param-table.is-plain .pt-row {
  grid-template-columns: 24px minmax(150px, 200px) minmax(0, 1fr) 32px;
  gap: 8px;
  padding: 9px 12px;
  background: #f9fafb;
  border: 1px solid #f3f4f6;
  border-radius: 6px;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.param-table.is-plain.has-position .pt-row {
  grid-template-columns: 24px minmax(150px, 200px) minmax(0, 1fr) 108px 32px;
}

.param-table.is-plain .pt-row:hover {
  background: #f5f7fa;
  border-color: #eef1f5;
}

.param-table.is-plain .pt-row:focus-within {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.18);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.06);
}

.param-table.is-plain .pt-row.pt-row-raw {
  padding-top: 9px;
  padding-bottom: 9px;
  background: #f9fafb;
  border-color: #e8d0a2;
}

.param-table.is-plain .pt-row.pt-row-raw:hover {
  background: #f8fafc;
  border-color: #dcbf85;
}

.param-table.is-plain .pt-row.pt-row-raw:focus-within {
  border-color: rgba(180, 131, 48, 0.55);
  box-shadow: 0 0 0 3px rgba(180, 131, 48, 0.1);
}

.param-table.is-plain .pt-row.pt-row-raw :deep(.el-textarea__inner:focus) {
  border-color: rgba(180, 131, 48, 0.55);
  box-shadow: 0 0 0 3px rgba(180, 131, 48, 0.1) !important;
}

.param-table.is-plain .pt-row :deep(.el-input__wrapper) {
  min-height: 30px;
  padding: 0 8px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  box-shadow: none !important;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.param-table.is-plain .pt-row :deep(.el-input__inner) {
  font-size: 12.5px;
  color: #344054;
}

.param-table.is-plain .pt-name :deep(.el-input__inner) {
  font-weight: 500;
  color: #1f2937;
}

.param-table.is-plain .pt-row:hover :deep(.el-input__wrapper) {
  background: #fff;
  border-color: #e8edf3;
}

.param-table.is-plain .pt-row :deep(.el-input__wrapper.is-focus) {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.45);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
}

.param-table.is-plain .pt-row :deep(.el-input__inner::placeholder) {
  color: #b6c0ce;
}

.param-table.is-plain .pt-row :deep(.el-textarea__inner) {
  padding: 6px 8px;
  font-size: 12px;
  color: #344054;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  box-shadow: none !important;
}

.param-table.is-plain .pt-row :deep(.el-textarea__inner:hover) {
  background: #fff;
  border-color: #e8edf3;
}

.param-table.is-plain .pt-row :deep(.el-textarea__inner:focus) {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.45);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
}

.param-table.is-plain .pt-drag {
  width: 24px;
  height: 28px;
  color: #cbd5e1;
}

.param-table.is-plain .pt-drag:hover {
  color: #4f46e5;
  background: transparent;
}

.param-table.is-plain .pt-pos :deep(.el-select__wrapper) {
  min-height: 24px;
  padding: 0 4px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  box-shadow: none !important;
}

.param-table.is-plain .pt-pos :deep(.el-select__wrapper:hover) {
  background: #fff;
}

.param-table.is-plain .pt-pos :deep(.el-select__wrapper.is-focused) {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.45);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
}

.param-table.is-plain .pt-pos :deep(.el-select__selected-item) {
  font-size: 12px;
  font-weight: 500;
  color: #475467;
}

.param-table.is-plain .pt-op {
  color: #b0b7c3;
}

.param-table.is-plain .pt-footer {
  gap: 10px;
  padding: 14px 4px 0;
}

.param-table.is-plain .pt-footer :deep(.el-button) {
  margin-left: 0;
}

.param-table.is-plain .pt-hint {
  margin-right: auto;
  font-size: 10.5px;
  color: #98a2b3;
}

.param-table.is-plain .pt-empty {
  padding: 10px 12px;
  margin-bottom: 2px;
  background: #fafbfd;
  border-color: #e5e7eb;
  border-radius: 6px;
}

.param-table.is-plain .pt-add.el-button.is-plain {
  min-width: 72px;
  height: 30px;
  padding: 0 10px;
  font-size: 11.5px;
  color: #4f46e5;
  background: transparent;
  border: 1px dashed #c7d2fe;
  border-radius: 6px;
}

.param-table.is-plain .pt-add.el-button.is-plain:hover {
  color: #4338ca;
  background: #eef2ff;
  border-color: #a5b4fc;
}

@media (max-width: 560px) {
  .param-table.is-plain .pt-row,
  .param-table.is-plain.has-position .pt-row {
    grid-template-columns: 1fr;
  }
}

.pt-more-btn.el-button {
  min-width: 72px;
  height: 30px;
  padding: 0 10px;
  font-size: 11.5px;
  color: #667085;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
}

.pt-more-icon.el-button {
  width: 30px;
  min-width: 30px;
  padding: 0;
  border-radius: 50%;
}

.pt-more-btn.el-button:hover,
.pt-more-btn.el-button:focus-visible {
  color: #344054;
  background: #f9fafb;
  border-color: #d1d5db;
}

.pt-more-btn :deep(.el-icon) {
  color: #98a2b3;
}

.pt-more {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 320px;
  overflow-y: auto;
}

.pt-more-label {
  padding: 4px 8px 5px;
  font-size: 10.5px;
  font-weight: 500;
  color: #98a2b3;
}

.pt-more-list {
  display: flex;
  flex-direction: column;
  gap: 1px;
  max-height: 160px;
  overflow-y: auto;
}

.pt-template-search {
  width: calc(100% - 8px);
  margin: 2px 4px 6px;
}

.pt-template-search :deep(.el-input__wrapper) {
  min-height: 28px;
  padding: 0 8px;
  background: #fff;
  border: 1px solid #eef1f5;
  border-radius: 5px;
  box-shadow: none !important;
}

.pt-template-search :deep(.el-input__wrapper.is-focus) {
  border-color: rgba(79, 70, 229, 0.45);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.08) !important;
}

.pt-template-search :deep(.el-input__inner) {
  font-size: 11.5px;
}

.pt-more-more {
  padding: 2px 8px 6px;
  font-size: 10px;
  line-height: 1.5;
  color: #b6c0ce;
}

.pt-more-item {
  display: flex;
  align-items: center;
  width: 100%;
  height: 30px;
  padding: 0 8px;
  font-family: inherit;
  font-size: 12px;
  color: #475467;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 5px;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.pt-more-item:hover {
  color: #101828;
  background: #f5f7fa;
}

.pt-more-empty {
  padding: 4px 8px 7px;
  font-size: 11px;
  color: #b6c0ce;
}

.pt-more-divider {
  height: 1px;
  margin: 5px 4px;
  background: #eef2f6;
}

.pt-more-slot :deep(.el-button) {
  justify-content: flex-start;
  width: 100%;
  height: 30px;
  padding: 0 8px;
  margin: 0;
  font-size: 12px;
  color: #475467;
  background: transparent;
  border: 0;
  border-radius: 5px;
  box-shadow: none !important;
}

.pt-more-slot :deep(.el-button:hover) {
  color: #101828;
  background: #f5f7fa;
}

:global(.pt-more-pop) {
  padding: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  box-shadow: 0 12px 32px -18px rgba(15, 23, 42, 0.28);
}
</style>
