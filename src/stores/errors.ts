import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface AppErrorItem {
  id: number
  time: number
  message: string
  /** vue / render / promise / api */
  source: string
  route: string
}

const STORAGE_KEY = 'nginxwebui:errors'
const MAX_ITEMS = 30

/**
 * 前端错误收集：Vue 渲染错误、错误边界、未处理的 Promise 都会进这里。
 * 目前只在本会话与 sessionStorage 内保留，关于页提供诊断列表；
 * 真正的远程上报需要后端一个接收端点，接上后只需在 capture() 里多发一次请求。
 */
export const useErrorsStore = defineStore('errors', () => {
  const items = ref<AppErrorItem[]>([])
  let seq = 0

  function persist() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items.value.slice(0, 10)))
    } catch {
      // sessionStorage 不可用时只保留在内存
    }
  }

  function restore() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY)
      if (!raw) return
      const parsed = JSON.parse(raw) as AppErrorItem[]
      if (!Array.isArray(parsed)) return
      items.value = parsed.filter((item) => typeof item?.message === 'string').slice(0, MAX_ITEMS)
      seq = items.value.reduce((max, item) => Math.max(max, Number(item.id) || 0), 0)
    } catch {
      items.value = []
    }
  }

  function capture(error: unknown, source = 'vue') {
    const message =
      error instanceof Error ? error.message : typeof error === 'string' ? error : '未知错误'
    const last = items.value[0]
    // 同一个异常可能同时触发 errorHandler 与 unhandledrejection，1.5s 内同源同文案只记一次
    if (last && last.message === message && last.source === source && Date.now() - last.time < 1500) {
      return
    }
    items.value = [
      {
        id: ++seq,
        time: Date.now(),
        message: message.slice(0, 300),
        source,
        route: window.location.hash.replace(/^#/, '') || '/'
      },
      ...items.value
    ].slice(0, MAX_ITEMS)
    persist()
  }

  function clear() {
    items.value = []
    try {
      sessionStorage.removeItem(STORAGE_KEY)
    } catch {
      // ignore
    }
  }

  restore()

  return { items, capture, clear }
})
