import { api } from './client'
import type { PageResult } from './types'
import type { ParamRow } from '@/components/ParamTable.vue'

/** com.cym.model.Upstream */
export interface UpstreamRow {
  id?: string
  name: string
  descr?: string
  tactics?: string
  monitor?: number
  proxyType?: number
  seq?: number
  /** 列表接口附加：该组下的节点 */
  nodeItems?: UpstreamServerRow[]
}

/** com.cym.model.UpstreamServer */
export interface UpstreamServerRow {
  id?: string
  upstreamId?: string
  server: string
  port?: number
  weight?: number
  failTimeout?: number
  maxFails?: number
  maxConns?: number
  status?: string
  param?: string
  enable?: number
}

export interface UpstreamDetail {
  upstream: UpstreamRow
  upstreamServerList: UpstreamServerRow[]
  /** 后端返回的是 JSON 字符串 */
  paramJson: string
}

export function fetchUpstreamPage(
  params: { current: number; limit: number; keywords?: string; proxyType?: string | number },
  signal?: AbortSignal
) {
  return api.post<PageResult<UpstreamRow>>(
    '/api/upstream/getPage',
    {
      current: params.current,
      limit: params.limit,
      keywords: params.keywords ?? '',
      proxyType: params.proxyType ?? ''
    },
    { signal }
  )
}

export function fetchUpstreamDetail(id: string) {
  return api.post<UpstreamDetail>('/adminPage/upstream/detail', { id })
}

/**
 * 保存负载均衡：节点与参数是"整体替换"语义
 * （后端 UpstreamService.addOver 会先删掉该 upstream 下所有 node/param 再插入），
 * 所以这里一次性把当前的完整状态提交上去。
 */
export function saveUpstream(payload: {
  upstream: UpstreamRow
  servers: UpstreamServerRow[]
  params: ParamRow[]
}) {
  return api.post('/adminPage/upstream/addOver', {
    upstreamJson: JSON.stringify(payload.upstream),
    upstreamServerJson: JSON.stringify(payload.servers),
    upstreamParamJson: JSON.stringify(payload.params)
  })
}

export function deleteUpstream(id: string) {
  return api.post('/api/upstream/delete', { id })
}

export interface UpstreamPreview {
  fileName: string
  conf: string
  files: { name: string; conf: string }[]
  include?: string | null
  main: string
  decompose: boolean
}

/** 未保存配置的实时预览（不写库、不落地） */
export function previewUpstream(payload: {
  upstream: UpstreamRow
  servers: UpstreamServerRow[]
  params: ParamRow[]
}) {
  return api.post<UpstreamPreview>('/adminPage/upstream/preview', {
    upstreamJson: JSON.stringify(payload.upstream),
    upstreamServerJson: JSON.stringify(payload.servers),
    upstreamParamJson: JSON.stringify(payload.params)
  })
}

export function setUpstreamEnable(id: string, enable: boolean) {
  return api.post('/api/upstream/setEnable', { id, enable })
}

/** 策略选项：值会原样作为指令写进 upstream 块 */
export const TACTICS = [
  { label: '轮询（默认）', value: '' },
  { label: 'ip_hash', value: 'ip_hash' },
  { label: 'least_conn', value: 'least_conn' },
  { label: 'hash $request_uri', value: 'hash $request_uri' },
  { label: 'hash $request_uri consistent', value: 'hash $request_uri consistent' }
]

export const SERVER_STATUS = [
  { label: '正常', value: 'none' },
  { label: '停用', value: 'down' },
  { label: '备用', value: 'backup' }
]
