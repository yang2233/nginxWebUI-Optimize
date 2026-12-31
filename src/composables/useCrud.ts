import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { Row } from '@/components/ProTable.vue'
import { batchRemove, reportBatchResult } from './useBatchRemove'

/**
 * 列表页的通用样板：加载 / 打开弹窗 / 保存 / 单删 / 批删。
 *
 * 每个页面只需要提供：怎么列出、怎么保存、怎么删除，以及"这一行叫什么"。
 * 这样一类页面（黑白名单、用户名单、静态站点…）都能控制在 80 行以内。
 */
export interface CrudApi {
  list: (signal?: AbortSignal) => Promise<Row[]>
  save: (data: Row) => Promise<unknown>
  remove: (id: string) => Promise<unknown>
}

export interface UseCrudOptions {
  api: CrudApi
  /** 列表行的人话名称，用于删除确认文案 */
  label: (row: Row) => string
  /** 关键字匹配：返回 true 表示该行保留 */
  match?: (row: Row, keyword: string) => boolean
}

export function useCrud(options: UseCrudOptions) {
  const tableRef = ref<{ reload: () => void }>()
  const formRef = ref<{ open: (row?: Row) => void }>()
  const selection = ref<Row[]>([])
  const editing = ref<Row | undefined>()
  const loading = ref(false)

  async function loadRows(
    params: { curr: number; limit: number; keywords?: unknown; [key: string]: unknown },
    signal?: AbortSignal
  ) {
    loading.value = true
    try {
      const all = await options.api.list(signal)
      const keyword = String(params?.keywords ?? '').trim().toLowerCase()
      const rows = keyword && options.match
        ? all.filter((row) => options.match?.(row, keyword))
        : all
      // 接口一次返回全量；这里按 ProTable 的页码在前端切页
      const curr = Math.max(1, Number(params?.curr) || 1)
      const limit = Math.max(1, Number(params?.limit) || 10)
      const start = (curr - 1) * limit
      return {
        count: rows.length,
        curr,
        limit,
        records: rows.slice(start, start + limit)
      }
    } finally {
      loading.value = false
    }
  }

  function reload() {
    tableRef.value?.reload()
  }

  function openForm(row?: Row) {
    editing.value = row
    formRef.value?.open(row)
  }

  async function save(values: Row) {
    await options.api.save(values)
    ElMessage.success('已保存')
  }

  async function removeOne(row: Row) {
    const confirmed = await ElMessageBox.confirm(
      `确认删除「${options.label(row)}」？`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    ).catch(() => false)
    if (!confirmed) return

    try {
      await options.api.remove(String(row.id))
      ElMessage.success('已删除')
      reload()
    } catch (error) {
      ElMessage.error((error as Error).message || '删除失败')
    }
  }

  async function removeSelected() {
    if (selection.value.length === 0) return
    const rows = [...selection.value]
    const confirmed = await ElMessageBox.confirm(
      `确认删除选中的 ${rows.length} 项？`,
      '批量删除',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    ).catch(() => false)
    if (!confirmed) return

    const result = await batchRemove(rows, (row) => options.api.remove(String(row.id)), options.label)
    await reportBatchResult(result)
    selection.value = []
    reload()
  }

  function onSelectionChange(rows: Row[]) {
    selection.value = rows
  }

  return {
    tableRef,
    formRef,
    selection,
    editing,
    loading,
    loadRows,
    reload,
    openForm,
    save,
    removeOne,
    removeSelected,
    onSelectionChange
  }
}
