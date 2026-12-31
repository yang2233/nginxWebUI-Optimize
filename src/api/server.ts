import { ApiError, UnauthorizedError, api, fetchWithTimeout } from './client'
import type { JsonResult, PageResult, ServerRow } from './types'

/**
 * 反向代理列表。
 *
 * 列表用 /api/server/getPage（走会话鉴权）；
 * 增删改走 /adminPage/server/*（旧页面的接口，签名是 serverJson / paramJson / locationJson）。
 */
export function fetchServerPage(
  params: { current: number; limit: number; keywords?: string; enable?: string; proxyType?: string | number },
  signal?: AbortSignal
) {
  return api.post<PageResult<ServerRow>>(
    '/api/server/getPage',
    {
      current: params.current,
      limit: params.limit,
      keywords: params.keywords ?? '',
      enable: params.enable ?? 'all',
      proxyType: params.proxyType ?? ''
    },
    { signal }
  )
}

/** com.cym.model.Server */
export interface ServerModel {
  id?: string
  serverName?: string
  listen?: string
  /** 监听绑定 JSON：[{ip, port, ssl}] */
  listenJson?: string
  /** 0 否 / 1 是 */
  def?: number
  ipv6?: number
  /** 是否 http 跳转 https */
  rewrite?: number
  rewriteListen?: string
  /** 1 = HTTP 跳转端口与 HTTPS 写在同一个 server */
  httpShare?: number
  ssl?: number
  /** 0 关闭 / 1 旧版写法 / 2 新版写法 */
  http2?: number
  proxyProtocol?: number
  /** 是否在 listen 后追加 reuseport（Windows 等不支持平台由后端自动忽略） */
  reuseport?: boolean
  /** TCP/UDP 独立访问日志；留空时后端按监听端口与协议生成默认值 */
  accessLog?: string
  /** TCP/UDP 独立错误日志；留空时后端按监听端口与协议生成默认值 */
  errorLog?: string
  pem?: string
  key?: string
  /** 0 http / 1 tcp / 2 udp */
  proxyType?: number
  proxyUpstreamId?: string
  enable?: boolean
  descr?: string
  protocols?: string
  /** ssl_ciphers；留空时后端使用默认套件 */
  sslCiphers?: string
  passwordId?: string
  denyAllow?: number
  denyId?: string
  allowId?: string
}

/** com.cym.model.Location */
export interface LocationModel {
  id?: string
  serverId?: string
  path: string
  /** 0 动态代理 / 1 静态代理 / 2 负载均衡 / 3 空白 / 4 重定向 */
  type: number
  value?: string
  upstreamId?: string
  upstreamType?: string
  upstreamPath?: string
  rootPath?: string
  rootPage?: string
  rootType?: string
  returnUrl?: string
  returnPath?: number
  header?: number
  /** 该 location 的自定义参数（JSON 字符串） */
  locationParamJson?: string
}

export interface ServerDetail {
  server: ServerModel
  locationList: LocationModel[]
  paramJson?: string
}

export interface ServerPreview {
  fileName: string
  conf: string
  files: { name: string; conf: string }[]
  include?: string | null
  main: string
  decompose: boolean
}

/** 未保存配置的实时预览（不写库、不落地） */
export function previewServer(payload: {
  server: ServerModel
  paramJson?: string
  locations: LocationModel[]
}) {
  return api.post<ServerPreview>('/adminPage/server/preview', {
    serverJson: JSON.stringify(payload.server),
    serverParamJson: payload.paramJson ?? '[]',
    locationJson: JSON.stringify(payload.locations)
  })
}

export function fetchServerDetail(id: string) {
  return api.post<ServerDetail>('/adminPage/server/detail', { id })
}

/**
 * 保存反向代理。
 *
 * 后端是"整体替换"语义——locationJson 里没有的 location 会被删掉，
 * 所以编辑时必须把 detail 里的 locationList 一并带回。
 */
export function saveServer(payload: {
  server: ServerModel
  paramJson?: string
  locations: LocationModel[]
}) {
  return api.post('/adminPage/server/addOver', {
    serverJson: JSON.stringify(payload.server),
    serverParamJson: payload.paramJson ?? '[]',
    locationJson: JSON.stringify(payload.locations)
  })
}

export function deleteServer(id: string) {
  return api.post('/adminPage/server/del', { id })
}

export function setServerEnable(id: string, enable: boolean) {
  return api.post('/adminPage/server/setEnable', { id, enable: enable ? 'true' : 'false' })
}

export interface BatchCertResult {
  updated: number
  skipped: number
}

/** 为选中且已开启 HTTPS 的反向代理批量替换证书引用 */
export function batchSetServerCert(ids: string[], certId: string) {
  return api.post<BatchCertResult>('/adminPage/server/batchCert', {
    ids: ids.join(','),
    certId
  })
}

/**
 * 从 nginx 配置文件导入反向代理。
 *
 * 注意：后端是**追加**语义（不会清空已有记录），且只解析该文件本身，
 * `include` 进来的文件（如 conf.d/*.conf）不会被导入。
 */
export function importServerConf(nginxPath: string) {
  return api.post<string>('/adminPage/server/importServer', { nginxPath })
}

export interface ImportSkipped {
  name: string
  listen: string
  reason: string
}

export interface ImportServerResult {
  count: number
  files: number
  skipped: ImportSkipped[]
}

async function uploadImportFiles(path: string, files: File[]): Promise<ImportServerResult> {
  const form = new FormData()
  files.forEach((file) => form.append('files', file, file.name))

  const res = await fetchWithTimeout(path, {
    method: 'POST',
    credentials: 'include',
    body: form
  }, 60000)
  const text = await res.text()
  if (res.redirected || text.includes('<html')) throw new UnauthorizedError()

  let json: JsonResult<ImportServerResult>
  try {
    json = JSON.parse(text) as JsonResult<ImportServerResult>
  } catch {
    throw new ApiError('导入失败：响应不是 JSON')
  }
  if (json.status === '401') throw new UnauthorizedError()
  if (!json.success || !json.obj) throw new ApiError(json.msg || '导入失败', json.status)
  return json.obj
}

/** 上传一份或多份 nginx 配置，解析其中的 server 块并追加。 */
export function importServerFiles(files: File[]): Promise<ImportServerResult> {
  return uploadImportFiles('/adminPage/server/importFiles', files)
}

/**
 * 端口检测：检查各反向代理监听的端口在本机是否已被占用。
 *
 * 后端一次性读取监听表，返回 checked / occupied / ignored 结构化结果，
 * nginx 自身监听的端口会被忽略。
 */
export interface PortConflict {
  listen: string
  address: string
  pid?: number | null
  process?: string
}

export interface PortCheckResult {
  checked: string[]
  occupied: PortConflict[]
  ignored: number
}

export function testServerPorts(proxyType = '') {
  return api.post<PortCheckResult>('/adminPage/server/testPort', proxyType ? { proxyType } : {})
}
