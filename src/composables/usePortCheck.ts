import { ref } from 'vue'
import type { PortCheckResult } from '@/api/server'

/** 端口检测弹窗状态：执行检测、失败时也以“占用”形式展示错误信息。 */
export function usePortCheck(fetcher: () => Promise<PortCheckResult>) {
  const checking = ref(false)
  const visible = ref(false)
  const result = ref<PortCheckResult>({ checked: [], occupied: [], ignored: 0 })

  async function check() {
    checking.value = true
    try {
      result.value = await fetcher()
    } catch (error) {
      result.value = {
        checked: [],
        ignored: 0,
        occupied: [
          {
            listen: '',
            address: (error as Error).message || '检测失败，请稍后重试'
          }
        ]
      }
    } finally {
      checking.value = false
      visible.value = true
    }
  }

  return { checking, visible, result, check }
}
