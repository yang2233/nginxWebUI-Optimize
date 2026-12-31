import { ApiError, UnauthorizedError, fetchWithTimeout } from '@/api/client'

/** 从 Content-Disposition 里取文件名，兼容 filename 与 filename* */
function filenameFrom(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  if (utf8?.[1]) {
    try {
      return decodeURIComponent(utf8[1].trim().replace(/^"|"$/g, ''))
    } catch {
      return fallback
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  return plain?.[1]?.trim() || fallback
}

/**
 * 用 fetch + blob 下载，而不是 `location.href`。
 *
 * 旧写法在会话过期/后端报错时会把整页导航到一段 HTML 或 JSON 错误，
 * 用户既拿不到文件，也丢了当前页面。这里把错误留在页面内提示。
 */
export async function downloadFile(url: string, fallbackName: string, timeout = 20000): Promise<string> {
  const res = await fetchWithTimeout(
    url,
    {
      credentials: 'include',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    },
    timeout
  )

  if (res.redirected) throw new UnauthorizedError()
  if (!res.ok) throw new ApiError(`下载失败（HTTP ${res.status}）`)

  const type = res.headers.get('content-type') || ''
  const disposition = res.headers.get('content-disposition') || ''
  if (type.includes('text/html')) throw new UnauthorizedError()
  // 导出的 JSON 本身就是文件：只有「不是 attachment」的 JSON 才是错误响应
  if (type.includes('application/json') && !/attachment/i.test(disposition)) {
    const text = await res.text()
    let message = '下载失败：后端返回的是 JSON 而不是文件'
    try {
      const json = JSON.parse(text) as { msg?: string }
      if (json.msg) message = json.msg
    } catch {
      // 保留通用提示
    }
    throw new ApiError(message)
  }

  const blob = await res.blob()
  const name = filenameFrom(disposition, fallbackName)
  const href = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = href
  link.download = name
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()
  // 给浏览器留出读取 blob 的时间
  window.setTimeout(() => URL.revokeObjectURL(href), 2000)
  return name
}
