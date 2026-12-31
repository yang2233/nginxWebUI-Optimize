import type { JsonResult } from './types'
import { mockRequest } from './mock'

/** 开启 mock：npm run dev:mock / npm run build:mock */
export const MOCK = import.meta.env.VITE_MOCK === '1'

export class UnauthorizedError extends Error {
  constructor() {
    super('未登录')
    this.name = 'UnauthorizedError'
    // 统一让外层（main.ts）跳登录页，避免每个页面各写一遍
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('app:unauthorized'))
    }
  }
}

export class ApiError extends Error {
  status?: string
  constructor(message: string, status?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** 后端全部端点都吃表单参数（ctx.param），所以统一用 urlencoded 提交 */
function toFormBody(data?: Record<string, unknown>): URLSearchParams {
  const body = new URLSearchParams()
  if (!data) return body
  for (const [key, value] of Object.entries(data)) {
    if (value === undefined || value === null) continue
    if (Array.isArray(value)) {
      value.forEach((item) => body.append(key, String(item)))
    } else if (typeof value === 'boolean') {
      body.append(key, value ? 'true' : 'false')
    } else {
      body.append(key, String(value))
    }
  }
  return body
}

/**
 * 带超时的 fetch。后端卡住时不要让页面永远转圈；
 * 超时统一转成 ApiError，调用方的错误提示可以直接用。
 * 传入 init.signal 时支持外部取消（例如切换筛选时 abort 旧请求）。
 */
export async function fetchWithTimeout(
  input: RequestInfo | URL,
  init: RequestInit = {},
  timeout = 20000
): Promise<Response> {
  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeout)

  const external = init.signal
  const onExternalAbort = () => controller.abort()
  if (external) {
    if (external.aborted) controller.abort()
    else external.addEventListener('abort', onExternalAbort, { once: true })
  }

  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } catch (error) {
    if ((error as DOMException)?.name === 'AbortError') {
      // 外部取消（切筛选/离开页面）保持 AbortError，调用方据此静默处理
      if (external?.aborted) throw error
      if (timedOut) throw new ApiError('请求超时：后端无响应或网络中断，请稍后重试')
      throw error
    }
    if (error instanceof TypeError) {
      throw new ApiError('无法连接后端服务，请确认服务已启动后重试')
    }
    throw error
  } finally {
    clearTimeout(timer)
    external?.removeEventListener('abort', onExternalAbort)
  }
}

/** 调用方用来区分「用户切换筛选导致的取消」与真正的错误 */
export function isAbortError(error: unknown): boolean {
  return (error as DOMException)?.name === 'AbortError'
}

export interface RequestOptions {
  signal?: AbortSignal
  /** 覆盖默认的 20 秒超时；备份恢复等大请求可以单独放宽 */
  timeout?: number
}

async function request<T>(
  url: string,
  data?: Record<string, unknown>,
  options: RequestOptions = {}
): Promise<T> {
  if (MOCK) return mockRequest<T>(url, data)

  const res = await fetchWithTimeout(url, {
    method: 'POST',
    credentials: 'include',
    signal: options.signal,
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
      'X-Requested-With': 'XMLHttpRequest'
    },
    body: toFormBody(data)
  }, options.timeout)

  const text = await res.text()

  let json: JsonResult<T>
  try {
    json = JSON.parse(text) as JsonResult<T>
  } catch {
    // 当前后端未登录时 AppFilter 会 302 到登录页，fetch 跟随重定向后拿到的是 HTML
    if (res.redirected || text.includes('<!DOCTYPE') || text.includes('<html')) {
      throw new UnauthorizedError()
    }
    throw new ApiError(`响应不是 JSON：${text.slice(0, 120)}`)
  }

  if (!json.success) {
    if (json.status === '401') throw new UnauthorizedError()
    throw new ApiError(json.msg || '请求失败', json.status)
  }
  return json.obj
}

/**
 * 少数下载接口没有 {success,msg,obj} 包，
 * 用这个拿原始 JSON，不做成功/失败判定。
 */
async function requestRaw<T>(
  url: string,
  data?: Record<string, unknown>,
  options: RequestOptions = {}
): Promise<T> {
  if (MOCK) return mockRequest<T>(url, data)

  const res = await fetchWithTimeout(url, {
    method: 'POST',
    credentials: 'include',
    signal: options.signal,
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
      'X-Requested-With': 'XMLHttpRequest'
    },
    body: toFormBody(data)
  }, options.timeout)

  const text = await res.text()
  try {
    return JSON.parse(text) as T
  } catch {
    if (res.redirected || text.includes('<html')) throw new UnauthorizedError()
    throw new ApiError('响应不是 JSON：' + text.slice(0, 120))
  }
}

export const api = {
  post: request,
  postRaw: requestRaw
}

/** 触发浏览器跳转登录（由调用方决定是 router.push 还是 location.href） */
export const isUnauthorized = (err: unknown): boolean => err instanceof UnauthorizedError

/**
 * 旧后端的登录/多处参数做了两次 Base64（见 LoginController.submitLogin）。
 * btoa 只支持 latin1，中文用户名要先转 UTF-8 字节。
 */
export function base64Twice(raw: string): string {
  const bytes = new TextEncoder().encode(raw)
  let latin = ''
  bytes.forEach((b) => (latin += String.fromCharCode(b)))
  const once = btoa(latin)
  return btoa(once)
}
