import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { isUnauthorized } from '@/api/client'

export interface BatchFailure {
  name: string
  reason: string
}

export interface BatchResult {
  success: number
  failed: BatchFailure[]
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/**
 * 逐条删除并显示进度。
 *
 * 之前是 `for (const row of selection) await remove(row)`：
 * 没有进度、第一条失败就中断，却仍然提示「已删除」。
 * 这里收集每条的结果，最后给成功/失败明细。
 */
export async function batchRemove<T>(
  rows: T[],
  remove: (row: T) => Promise<unknown>,
  label: (row: T) => string,
  noun = '项'
): Promise<BatchResult> {
  if (!rows.length) return { success: 0, failed: [] }

  const loading = ElLoading.service({
    lock: true,
    text: `正在删除 0/${rows.length} ${noun}…`,
    background: 'rgba(10, 18, 32, 0.35)'
  })
  const failed: BatchFailure[] = []
  let success = 0
  let unauthorized = false

  try {
    for (let index = 0; index < rows.length; index++) {
      const row = rows[index]
      if (unauthorized) {
        failed.push({ name: label(row), reason: '未执行：登录已过期' })
        continue
      }
      try {
        await remove(row)
        success += 1
      } catch (error) {
        failed.push({ name: label(row), reason: (error as Error)?.message || '删除失败' })
        if (isUnauthorized(error)) unauthorized = true
      }
      loading.setText(`正在删除 ${index + 1}/${rows.length} ${noun}…`)
    }
  } finally {
    loading.close()
  }

  return { success, failed }
}

/** 成功只弹一条；部分失败用可滚动的明细框，而不是笼统的「已删除」 */
export async function reportBatchResult(result: BatchResult, noun = '项'): Promise<void> {
  if (!result.failed.length) {
    ElMessage.success(`已删除 ${result.success} ${noun}`)
    return
  }

  const items = result.failed
    .map((item) => `<li><b>${escapeHtml(item.name)}</b>：${escapeHtml(item.reason)}</li>`)
    .join('')

  await ElMessageBox.alert(
    `<p>成功 ${result.success} ${noun}，失败 ${result.failed.length} ${noun}。</p><ul class="batch-fail-list">${items}</ul>`,
    '部分删除失败',
    {
      dangerouslyUseHTMLString: true,
      confirmButtonText: '知道了',
      customClass: 'batch-fail-box'
    }
  ).catch(() => undefined)
}
