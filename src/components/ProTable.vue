<template>
  <div
    class="pro-list"
    :class="{ 'is-row-clickable': rowClickable, 'is-compact': density === 'compact' }"
  >
    <!-- 工具栏 / 筛选、表格、分页合并为一张大卡片 -->
    <div class="pro-card">
      <div class="pro-toolbar">
      <div class="pro-toolbar-main">
        <div class="pro-heading">
          <span class="pro-title">{{ title }}</span>
          <span v-if="loaded" class="pro-count">共 {{ total }} 条</span>
          <slot name="title-extra" />
          <span v-if="desc" class="pro-desc" :title="desc">{{ desc }}</span>
        </div>

        <el-form
          v-if="searchFields.length"
          :inline="true"
          class="pro-search"
          :aria-label="`${title}筛选条件`"
          @submit.prevent="search(1)"
        >
          <el-form-item
            v-for="field in searchFields"
            :key="field.prop"
            class="pro-field"
            :class="`is-${field.type ?? 'input'}`"
            :label="field.type === 'select' ? field.label : undefined"
          >
            <el-select
              v-if="field.type === 'select'"
              v-model="query[field.prop]"
              :aria-label="field.label"
              :style="{ width: (field.width ?? 140) + 'px' }"
            >
              <el-option v-for="opt in field.options ?? []" :key="opt.value" :label="opt.label" :value="opt.value" />
            </el-select>
            <el-input
              v-else
              v-model="query[field.prop]"
              clearable
              :aria-label="field.label"
              :placeholder="field.placeholder ?? field.label"
              :style="{ width: (field.width ?? 200) + 'px' }"
              @keyup.enter="search(1)"
            />
          </el-form-item>
          <el-form-item class="search-actions">
            <el-button class="pro-query" @click="search(1)">查询</el-button>
            <el-button class="pro-reset" @click="reset">重置</el-button>
          </el-form-item>
        </el-form>
      </div>

      <div class="pro-toolbar-side">
        <slot name="toolbar" />

        <el-popover placement="bottom-end" :width="230" trigger="click" popper-class="table-settings-pop">
          <template #reference>
            <button type="button" class="table-settings" aria-label="表格显示设置" title="表格显示设置">
              <el-icon><Setting /></el-icon>
            </button>
          </template>

          <div class="settings-body">
            <div class="settings-title">显示列</div>
            <el-checkbox
              v-for="col in configurableColumns"
              :key="col.key"
              :model-value="!hidden.includes(col.key)"
              @change="toggleColumn(col.key)"
            >
              {{ col.label }}
            </el-checkbox>

            <el-divider />

            <div class="settings-title">行密度</div>
            <el-radio-group v-model="density" size="small">
              <el-radio-button value="default">标准</el-radio-button>
              <el-radio-button value="compact">紧凑</el-radio-button>
            </el-radio-group>

            <div class="settings-reset">
              <el-button link size="small" @click="resetPrefs">恢复默认</el-button>
            </div>
          </div>
        </el-popover>
      </div>
      </div>

      <div class="pro-body">
        <el-table
          v-loading="loading"
          element-loading-text="正在加载…"
          :data="rows"
          :row-key="rowKey"
          :aria-label="`${title}列表`"
          max-height="calc(100vh - 300px)"
          :row-class-name="rowClassName"
          style="width: 100%"
          scrollbar-always-on
          @selection-change="onSelectionChange"
          @row-click="onRowClick"
        >
          <el-table-column v-if="selectable" type="selection" width="44" fixed="left" />
          <el-table-column
            v-for="col in displayColumns"
            :key="col.key"
            :label="col.label"
            :width="col.width"
            :min-width="col.minWidth"
            :fixed="col.fixed"
            :align="col.align ?? 'left'"
            :show-overflow-tooltip="col.tooltip"
          >
            <template #default="{ row, $index }">
              <slot v-if="col.slot" :name="col.slot" :row="row" :index="$index" />
              <span v-else>{{ col.prop ? (row as Row)[col.prop] : '' }}</span>
            </template>
          </el-table-column>

          <template #empty>
            <!-- 加载时留一个空占位，避免表格回退显示默认的“暂无数据” -->
            <div v-if="loading" class="table-empty" aria-hidden="true" />
            <div v-else-if="loadError" class="table-empty table-error" role="alert">
              <div class="empty-icon error">
                <el-icon><WarningFilled /></el-icon>
              </div>
              <div class="empty-title">加载失败</div>
              <div class="empty-desc">{{ loadError }}</div>
              <el-button size="small" @click="search(1)">重试</el-button>
            </div>
            <div v-else class="table-empty">
              <div class="empty-icon">
                <el-icon><Document /></el-icon>
              </div>
              <div class="empty-title">{{ emptyText }}</div>
              <slot name="empty-action" />
            </div>
          </template>
        </el-table>
      </div>

      <!-- 分页与表格同卡片 -->
      <div v-if="paginated && loaded" class="pro-footer">
        <span v-if="selectable && selection.length" class="pro-selected">已选 {{ selection.length }} 项</span>
        <div class="grow" />
        <span class="pro-total">共 <b>{{ total }}</b> 条</span>
        <el-pagination
          background
          layout="sizes, prev, pager, next"
          :total="total"
          :page-size="page.limit"
          :current-page="page.curr"
          :page-sizes="[10, 20, 50, 100]"
          @current-change="search"
          @size-change="onSizeChange"
        />
      </div>
    </div>
  </div>
</template>


<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Document, Setting, WarningFilled } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import type { PageResult } from '@/api/types'
import { isAbortError, isUnauthorized } from '@/api/client'

export type Row = Record<string, unknown>

export interface ProColumn {
  /** 唯一键（slot 列也用这个） */
  key: string
  label: string
  prop?: string
  width?: number
  minWidth?: number
  /** 固定列：操作列固定右侧，选择列固定左侧 */
  fixed?: 'left' | 'right'
  align?: 'left' | 'center' | 'right'
  tooltip?: boolean
  /** 有值则使用同名具名插槽渲染单元格 */
  slot?: string
}

export interface SearchField {
  prop: string
  label: string
  type?: 'input' | 'select'
  options?: { label: string; value: string }[]
  placeholder?: string
  width?: number
}

const props = withDefaults(
  defineProps<{
    title: string
    /** 状态条上的补充说明，例如「最近：2026-10-22 21:40」 */
    desc?: string
    columns: ProColumn[]
    searchFields?: SearchField[]
    /** 由页面提供的数据加载函数，ProTable 只负责传分页参数与取消信号 */
    load: (
      params: { curr: number; limit: number; [key: string]: unknown },
      signal?: AbortSignal
    ) => Promise<PageResult<Row>>
    rowKey?: string
    selectable?: boolean
    emptyText?: string
    /** false 时不显示分页，一次性取全量（适用于参数类小列表） */
    paginated?: boolean
    /** 允许点行进入编辑；开关、勾选框、按钮等控件不会触发行点击 */
    rowClickable?: boolean
    /** 列显示/密度偏好的存储键，默认用标题 */
    storageKey?: string
  }>(),
  {
    desc: '',
    searchFields: () => [],
    rowKey: 'id',
    selectable: false,
    emptyText: '暂无数据',
    paginated: true,
    rowClickable: false
  }
)

const emit = defineEmits<{
  (e: 'selection-change', rows: Row[]): void
  (e: 'row-click', row: Row): void
}>()

/* ---------------- 列显示与行密度（本地持久化） ---------------- */

type Density = 'default' | 'compact'

const prefsKey = computed(() => `nginxwebui:table:${props.storageKey || props.title}`)
const hidden = ref<string[]>([])
const density = ref<Density>('default')

function loadPrefs() {
  try {
    const raw = localStorage.getItem(prefsKey.value)
    if (!raw) return
    const parsed = JSON.parse(raw) as { hidden?: unknown; density?: unknown }
    if (Array.isArray(parsed.hidden)) {
      hidden.value = parsed.hidden.filter((key): key is string => typeof key === 'string')
    }
    if (parsed.density === 'compact') density.value = 'compact'
  } catch {
    // 偏好损坏时回到默认，不影响列表
  }
}

loadPrefs()

watch(
  [hidden, density],
  () => {
    try {
      localStorage.setItem(
        prefsKey.value,
        JSON.stringify({ hidden: hidden.value, density: density.value })
      )
    } catch {
      // 隐私模式下 localStorage 可能不可用
    }
  },
  { deep: true }
)

const configurableColumns = computed(() =>
  props.columns.filter((col) => col.align !== 'right')
)

const visibleColumns = computed(() =>
  props.columns.filter((col) => col.align === 'right' || !hidden.value.includes(col.key))
)

function toggleColumn(key: string) {
  if (hidden.value.includes(key)) {
    hidden.value = hidden.value.filter((item) => item !== key)
    return
  }
  const remaining = configurableColumns.value.filter(
    (col) => col.key !== key && !hidden.value.includes(col.key)
  )
  if (remaining.length === 0) {
    ElMessage.warning('至少保留一列')
    return
  }
  hidden.value = [...hidden.value, key]
}

function resetPrefs() {
  hidden.value = []
  density.value = 'default'
}

/**
 * 列宽策略：所有数据列统一用 min-width 铺满，操作列保持固定宽并固定在右侧。
 * 以前只要页面自己写了一列 minWidth，固定宽列就会原样参与布局，总量溢出后被
 * `overflow: hidden` 裁掉——反向代理的「操作」列因此整列不可见。
 */
const displayColumns = computed<ProColumn[]>(() =>
  visibleColumns.value.map((col) => {
    if (col.align === 'right') {
      return {
        ...col,
        width: col.width ?? 130,
        minWidth: undefined,
        fixed: col.fixed ?? 'right'
      }
    }
    if (col.width === undefined) return col
    return { ...col, minWidth: col.minWidth ?? col.width, width: undefined }
  })
)

const rows = ref<Row[]>([])
const total = ref(0)
/** 首次渲染就进入加载态，避免先闪一下“暂无数据”再显示列表 */
const loading = ref(true)
/** 是否已经完成过至少一次加载（避免加载中显示「共 0 条」和分页） */
const loaded = ref(false)
const loadError = ref('')
const selection = ref<Row[]>([])
const page = reactive({ curr: 1, limit: 10 })
const query = reactive<Record<string, any>>({})
const route = useRoute()
const router = useRouter()

function defaultOf(field: SearchField): string {
  return field.type === 'select' ? (field.options?.[0]?.value ?? '') : ''
}

// 搜索字段的初值：URL 里有就用 URL 的，否则用默认值
for (const field of props.searchFields) {
  const raw = route.query[field.prop]
  query[field.prop] = typeof raw === 'string' && raw !== '' ? raw : defaultOf(field)
}
page.curr = Math.max(1, Number(route.query.curr ?? 1) || 1)
page.limit = Number(route.query.limit ?? 10) || 10

/** 当前筛选/分页是否与 URL 一致（不一致才需要 replace，避免自触发循环） */
function queryMatchesState(params: Record<string, unknown>): boolean {
  if (Number(params.curr ?? 1) !== page.curr) return false
  const limit = Number(params.limit ?? 10)
  if (props.paginated && limit !== page.limit) return false
  return props.searchFields.every((field) => {
    const value = typeof params[field.prop] === 'string' ? (params[field.prop] as string) : defaultOf(field)
    return value === String(query[field.prop] ?? '')
  })
}

/** 把筛选与分页写进 URL，刷新/分享能复现（用 replace，避免每次筛选都堆历史记录） */
async function syncQuery() {
  const next: Record<string, string> = {}
  for (const [key, value] of Object.entries(route.query)) {
    if (typeof value === 'string') next[key] = value
  }
  for (const field of props.searchFields) {
    delete next[field.prop]
    const value = String(query[field.prop] ?? '')
    if (value && value !== defaultOf(field)) next[field.prop] = value
  }
  delete next.curr
  delete next.limit
  if (page.curr > 1) next.curr = String(page.curr)
  if (props.paginated && page.limit !== 10) next.limit = String(page.limit)

  const same =
    JSON.stringify(next) ===
    JSON.stringify(
      Object.fromEntries(
        Object.entries(route.query).filter(([, value]) => typeof value === 'string')
      )
    )
  if (same) return

  try {
    await router.replace({ query: next })
  } catch {
    // 路由被守卫取消时保持当前列表，不影响查询结果
  }
}

function applyQuery(params: Record<string, unknown>) {
  for (const field of props.searchFields) {
    const raw = params[field.prop]
    query[field.prop] = typeof raw === 'string' && raw !== '' ? raw : defaultOf(field)
  }
  page.curr = Math.max(1, Number(params.curr ?? 1) || 1)
  if (props.paginated) page.limit = Number(params.limit ?? 10) || 10
}

/** 只渲染最后一次请求的结果；同时 abort 上一笔请求，省掉废弃响应 */
let requestId = 0
let controller: AbortController | undefined

async function search(curr = page.curr, sync = true) {
  page.curr = curr
  controller?.abort()
  const local = new AbortController()
  controller = local

  if (sync) await syncQuery()
  const current = ++requestId
  loading.value = true
  loadError.value = ''
  try {
    const result = await props.load(
      { ...query, curr: page.curr, limit: props.paginated ? page.limit : 9999 },
      local.signal
    )
    if (current !== requestId) return
    rows.value = result.records ?? []
    total.value = Number(result.count ?? 0)
  } catch (error) {
    if (current !== requestId || local.signal.aborted || isAbortError(error)) return
    rows.value = []
    total.value = 0
    if (isUnauthorized(error)) {
      loadError.value = '登录已过期，请重新登录后重试'
      ElMessage.warning('登录已过期，请重新登录')
    } else {
      loadError.value = (error as Error).message || '加载失败'
      ElMessage.error(loadError.value)
    }
  } finally {
    if (current === requestId) {
      loading.value = false
      loaded.value = true
    }
  }
}

// 浏览器前进/后退或直接改 URL 时，把列表恢复到 URL 描述的状态
watch(
  () => route.query,
  (params) => {
    if (queryMatchesState(params)) return
    applyQuery(params)
    void search(page.curr, false)
  },
  { deep: true }
)

function reset() {
  for (const field of props.searchFields) {
    query[field.prop] = field.type === 'select' ? (field.options?.[0]?.value ?? '') : ''
  }
  search(1)
}

function onSizeChange(size: number) {
  page.limit = size
  search(1)
}

function onSelectionChange(value: Row[]) {
  selection.value = value
  emit('selection-change', value)
}

/** 已勾选行保持与悬停一致的底纹，鼠标移开后仍能看清选了哪些数据 */
function rowClassName({ row }: { row: Row }): string {
  if (!props.selectable) return ''
  const selected = selection.value.some((item) =>
    props.rowKey ? String(item[props.rowKey] ?? '') === String(row[props.rowKey] ?? '') : item === row
  )
  return selected ? 'is-row-selected' : ''
}

/**
 * 行点击进入编辑。必须绕开行内的交互控件，
 * 否则勾选、切换开关、点删除都会顺带打开弹窗。
 */
function onRowClick(row: Row, _column: unknown, event: Event) {
  if (!props.rowClickable) return
  const target = event.target as HTMLElement | null
  if (
    target?.closest(
      'button, a, input, textarea, select, label, .el-checkbox, .el-switch, .el-table__expand-icon, .el-tooltip__trigger, .el-dropdown'
    )
  ) {
    return
  }
  emit('row-click', row)
}

onMounted(() => search(page.curr, false))

// keep-alive 页面每次切回来都刷新一次，避免一直显示旧数据；
// 首次激活由 onMounted 加载，不重复请求
let activatedOnce = false
onActivated(() => {
  if (!activatedOnce) {
    activatedOnce = true
    return
  }
  void search(page.curr, false)
})

onBeforeUnmount(() => controller?.abort())

defineExpose({ reload: () => search(page.curr, false), search, selection })
</script>

<style scoped lang="scss">
.pro-list {
  display: flex;
  flex-direction: column;
  height: auto;
  min-height: 0;

  &.is-row-clickable :deep(.el-table__body tr) {
    cursor: pointer;
  }
}

/*
 * 行悬停瞬时生效：去掉表格单元格的背景过渡。
 * 固定操作列是 sticky 图层，与普通列的 background-color 过渡可能不同步，
 * 过渡途中会出现一块可见的“区域边界”；直接切换背景色最一致。
 */
.pro-list .pro-card :deep(.el-table td.el-table__cell) {
  transition: none;
}

/* ---------------- 工具栏 ---------------- */
.pro-toolbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  margin-bottom: 0;
  background: #fff;
  border-bottom: 1px solid #f0f2f5;
}

.pro-toolbar-main {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.pro-heading {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 7px;
  align-items: center;
  min-width: 0;
}

.pro-title {
  font-size: 15px;
  font-weight: 650;
  line-height: 1.4;
  color: #101828;
  letter-spacing: -0.01em;
  white-space: nowrap;
}

.pro-count {
  padding: 1px 6px;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 17px;
  color: #667085;
  white-space: nowrap;
  background: #f2f4f7;
  border-radius: 5px;
}

.pro-desc {
  max-width: 260px;
  overflow: hidden;
  font-size: 10.5px;
  color: #98a2b3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pro-search {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
  padding: 0;
  margin: 0;
  background: transparent;
  border: 0;

  :deep(.el-form-item) {
    margin: 0;
  }

  :deep(.el-form-item__label) {
    padding-right: 6px;
    font-size: 11.5px;
    font-weight: 500;
    line-height: 34px;
    color: #667085;
  }
}

.pro-search :deep(.search-actions) {
  margin-right: 0;
}

.pro-toolbar-side {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 5px;
  align-items: center;
  margin-left: auto;
}

/* ---------------- 表格卡片 ---------------- */
.pro-card {
  display: flex;
  flex: none;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  background: var(--app-card);
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
}

.pro-body {
  display: flex;
  min-height: 0;
}

.is-compact :deep(.el-table) {
  th.el-table__cell {
    height: 36px;
  }

  td.el-table__cell {
    padding: 8px 0;
  }

  .cell {
    line-height: 1.35;
  }
}

/* ---------------- 分页 ---------------- */
.pro-footer {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 12px 16px;
  margin-top: 0;
  background: #fff;
  border-top: 1px solid #f0f2f5;

  .grow {
    flex: 1;
  }
}

.pro-selected {
  font-size: 11px;
  color: var(--app-text-2);
}

.pro-total {
  font-size: 11px;
  color: #667085;

  b {
    font-weight: 550;
    color: #475467;
  }
}

/* ---------------- 表格设置 ---------------- */
.table-settings {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  font-size: 14px;
  color: #98a2b3;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 5px;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;

  &:hover {
    color: #475467;
    background: #f3f5f8;
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.55);
    outline-offset: 2px;
  }
}

.settings-body {
  display: flex;
  flex-direction: column;
  gap: 4px;

  .settings-title {
    margin-bottom: 2px;
    font-size: 11px;
    color: var(--app-text-3);
  }

  :deep(.el-checkbox) {
    height: 24px;
    margin-right: 0;
  }

  :deep(.el-divider--horizontal) {
    margin: 8px 0;
  }
}

.settings-reset {
  margin-top: 8px;
  text-align: right;
}

/* ---------------- 空状态 ---------------- */
.table-empty {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  justify-content: center;
  padding: 28px 0;

  .empty-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 52px;
    height: 52px;
    font-size: 24px;
    color: var(--primary);
    background: var(--primary-soft);
    border: 1px solid rgba(14, 116, 144, 0.14);
    border-radius: 50%;

    &.error {
      color: var(--err);
      background: rgba(220, 38, 38, 0.08);
      border-color: rgba(220, 38, 38, 0.18);
    }
  }

  .empty-title {
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }

  .empty-desc {
    max-width: 380px;
    padding: 0 16px;
    font-size: 12px;
    line-height: 1.6;
    color: var(--app-text-2);
    text-align: center;
  }
}

@media (max-width: 1180px) {
  .pro-toolbar {
    align-items: flex-start;
  }

  .pro-toolbar-side {
    margin-left: 0;
  }
}

@media (max-width: 760px) {
  .pro-toolbar {
    gap: 10px;
    padding: 12px;
  }

  .pro-heading {
    width: 100%;
  }

  .pro-desc {
    max-width: 100%;
  }

  .pro-search {
    flex: 1 0 100%;
    gap: 8px;

    :deep(.el-form-item) {
      display: flex;
      flex: 1 0 100%;
      width: 100%;
      margin: 0;
    }

    :deep(.el-form-item__content) {
      flex: 1;
      min-width: 0;
    }

    :deep(.el-input),
    :deep(.el-select) {
      width: 100% !important;
    }

    :deep(.search-actions) {
      gap: 8px;

      :deep(.el-button) {
        flex: 1;
        margin-left: 0;
      }
    }
  }

  .pro-toolbar-side {
    width: 100%;
    margin-left: 0;
  }

  .pro-footer {
    padding: 10px 12px;
    justify-content: flex-start;

    .grow {
      display: none;
    }

    :deep(.el-pagination) {
      margin-left: auto;
    }
  }
}
</style>
