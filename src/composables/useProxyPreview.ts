import { onBeforeUnmount, ref, watch } from 'vue'
import type { Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { copyText } from '@/utils/clipboard'

export type ProxyViewMode = 'config' | 'both' | 'preview'

export interface ProxyPreviewData {
  conf?: string
  decompose?: boolean
  fileName?: string
  files?: { name?: string; conf?: string }[]
  include?: string | null
}

export function useProxyPreview(options: {
  visible: Ref<boolean>
  viewMode: Ref<ProxyViewMode>
  fetch: () => Promise<ProxyPreviewData>
  debounce?: number
}) {
  const preview = ref<ProxyPreviewData>()
  const previewLoading = ref(false)
  const previewError = ref('')
  let timer: ReturnType<typeof setTimeout> | undefined
  let seq = 0
  const delay = options.debounce ?? 350

  function cancelPreview(): void {
    if (timer) {
      clearTimeout(timer)
      timer = undefined
    }
    seq += 1
    previewLoading.value = false
  }

  async function loadPreview(): Promise<void> {
    if (!options.visible.value || options.viewMode.value === 'config') return
    const current = ++seq
    previewLoading.value = true
    previewError.value = ''
    try {
      const result = await options.fetch()
      if (current !== seq || !options.visible.value) return
      preview.value = result
    } catch (error) {
      if (current !== seq) return
      preview.value = undefined
      previewError.value = (error as Error).message || '预览生成失败'
    } finally {
      if (current === seq) previewLoading.value = false
    }
  }

  function schedulePreview(): void {
    if (!options.visible.value || options.viewMode.value === 'config') return
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = undefined
      void loadPreview()
    }, delay)
  }

  async function copyPreview(): Promise<void> {
    if (!preview.value?.conf) return
    if (await copyText(preview.value.conf)) {
      ElMessage.success('已复制预览配置')
    } else {
      ElMessage.warning('复制失败，请手动选择文本')
    }
  }

  watch(options.visible, (value) => {
    if (value) schedulePreview()
    else cancelPreview()
  })

  onBeforeUnmount(cancelPreview)

  return {
    preview,
    previewLoading,
    previewError,
    schedulePreview,
    cancelPreview,
    loadPreview,
    copyPreview
  }
}
