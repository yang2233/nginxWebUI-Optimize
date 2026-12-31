import { api } from './client'
import type { PortCheckResult } from './server'
import type { ForwardRow, PageResult } from './types'

/** 正向代理配置预览：server 块 + 生成的 include 文件（黑白名单） */
export interface ForwardPreview {
  conf: string
  files: { name: string; conf: string }[]
  decompose: boolean
  /** 拆分模式下的主配置文件名（forward.<listen>.conf） */
  fileName?: string
}

export function fetchForwardList(signal?: AbortSignal) {
  return api.post<ForwardRow[]>('/api/forward/getList', undefined, { signal })
}

export function fetchForwardPage(
  params: { current: number; limit: number; keywords?: string },
  signal?: AbortSignal
) {
  return api.post<PageResult<ForwardRow>>(
    '/api/forward/getPage',
    {
      current: params.current,
      limit: params.limit,
      keywords: params.keywords ?? ''
    },
    { signal }
  )
}

export function fetchForwardDetail(id: string) {
  return api.post<ForwardRow>('/adminPage/forward/detail', { id })
}

export function saveForward(data: Record<string, unknown>) {
  return api.post('/adminPage/forward/addOver', data)
}

export function deleteForward(id: string) {
  return api.post('/api/forward/del', { id })
}

export function setForwardEnable(id: string, enable: boolean) {
  return api.post('/adminPage/forward/setEnable', { id, enable: enable ? 'true' : 'false' })
}

export function previewForward(forward: ForwardRow) {
  return api.post<ForwardPreview>('/adminPage/forward/preview', {
    forwardJson: JSON.stringify(forward)
  })
}

/** 正向代理端口检测 */
export function testForwardPorts() {
  return api.post<PortCheckResult>('/adminPage/forward/testPort')
}
