import { api, fetchWithTimeout, MOCK } from './client'
import type { PageResult } from './types'
import type { Row } from '@/components/ProTable.vue'
import { downloadFile } from '@/utils/download'

export interface HealthInfo {
  version?: string
  testMode?: boolean
  /** nginx 当前平台是否支持 stream UDP（Windows 版 nginx 不支持） */
  streamUdp?: boolean
  /** 高权限容器直连宿主机模式：自动发现并管理宿主机 nginx 进程与配置 */
  hostMode?: boolean
}

/** 直接返回 {success, version, testMode, streamUdp, hostMode}，没有统一的 obj 包装 */
export async function fetchHealth(): Promise<HealthInfo> {
  if (MOCK) return { version: '1.0', testMode: false, streamUdp: true, hostMode: false }
  const res = await fetchWithTimeout('/adminPage/about/health', { credentials: 'include' })
  return (await res.json()) as HealthInfo
}

/** com.cym.ext.MonitorInfo */
export interface MonitorLoad {
  cpuRatio?: string
  memRatio?: string
  usedMemory?: string
  totalMemorySize?: string
  cpuCount?: number
  threadCount?: number
}

export function fetchMonitorLoad() {
  return api.post<MonitorLoad>('/adminPage/monitor/load')
}

export interface MonitorNginx {
  running?: boolean
  pid?: number | null
  uptimeSeconds?: number | null
  version?: string
  workers?: number
  configPath?: string
}

export interface MonitorDisk {
  dataBytes?: number
  logBytes?: number
  freeBytes?: number
  totalBytes?: number
  usedPercent?: number
}

export interface MonitorCerts {
  total?: number
  expiring7?: number
  expiring30?: number
  expired?: number
}

export interface MonitorBackups {
  nginxLastTime?: string
  dbLastTime?: string
  nginxCount?: number
  dbCount?: number
}

/** 代理 / 负载均衡等资产数量（total 为总数，enabled 为已启用数） */
export interface MonitorProxyAsset {
  total: number
  enabled: number
}

export interface MonitorUpstreamAsset extends MonitorProxyAsset {
  /** HTTP 型 / 四层（TCP·UDP）型负载均衡数量 */
  http: number
  stream: number
  /** 上游节点总数 */
  nodes: number
}

export interface MonitorCountAsset {
  total: number
}

export interface MonitorCertAsset extends MonitorCountAsset {
  autoRenew: number
}

export interface MonitorAccessAsset extends MonitorCountAsset {
  ipLists: number
  users: number
}

export interface MonitorAssets {
  reverseProxy: MonitorProxyAsset
  forwardProxy: MonitorProxyAsset
  layer4Proxy: MonitorProxyAsset
  upstream: MonitorUpstreamAsset
  www: MonitorCountAsset
  cert: MonitorCertAsset
  template: MonitorCountAsset
  access: MonitorAccessAsset
}

export interface MonitorAlert {
  level: 'info' | 'warning' | 'danger'
  title: string
  detail?: string
  link?: string
}

export interface MonitorSummary {
  load?: MonitorLoad
  nginx?: MonitorNginx
  disk?: MonitorDisk
  certs?: MonitorCerts
  backups?: MonitorBackups
  assets?: MonitorAssets
  alerts?: MonitorAlert[]
}

export function fetchMonitorSummary() {
  return api.post<MonitorSummary>('/adminPage/monitor/summary')
}

/* ---------------- 日志 ---------------- */

export interface LogFile {
  name: string
  size: number
  mtime: number
  kind: 'access' | 'error' | 'other'
  rotated: boolean
  /** 引用该日志的代理（如「正向代理 3128」「四层代理 TCP 9000」），用于区分多条访问日志 */
  sources?: string[]
}

export interface LogFiles {
  dir: string
  /** 自动解析出来的默认目录（nginxDir/logs） */
  autoDir?: string
  /** dir 是否来自用户自定义 */
  custom?: boolean
  files: LogFile[]
}

export interface LogHistoryRecord {
  line: number
  text: string
  /** 该行所属的日志文件（跨轮转查询时可能为归档文件） */
  file?: string
  /** 后端解析出的结构化字段（access：状态/方法/路径/耗时；error：时间/级别） */
  fields?: {
    timeText?: string
    timeMs?: number
    remoteAddr?: string
    method?: string
    path?: string
    protocol?: string
    status?: number
    bytes?: number
    referer?: string
    userAgent?: string
    requestTime?: number
    level?: string
    [key: string]: unknown
  }
}

export interface LogHistory {
  file: string
  size: number
  mtime: number
  /** 本次查询实际扫描的文件（含轮转归档），按从旧到新 */
  sources?: string[]
  truncated?: boolean
  scannedBytes?: number
  totalLines: number
  count: number
  /** 过滤后命中的总条数（不受分页 limit 影响） */
  matchedCount?: number
  offset?: number
  /** 是否还有更早的匹配记录 */
  hasMore?: boolean
  records: LogHistoryRecord[]
}

export interface LogTail {
  content: string
  offset: number
  size: number
  mtime?: number
  reset: boolean
}

/** nginx 安装目录下 logs/ 里的日志文件（按名称排序） */
export function fetchLogFiles() {
  return api.post<LogFiles>('/adminPage/log/files')
}

/** 设置自定义日志目录；dir 留空则恢复自动解析的默认目录 */
export function setLogDir(dir: string) {
  return api.post<LogFiles>('/adminPage/log/setDir', { dir })
}

export function fetchLogTailPath(path: string, guid: string) {
  return api.post<LogTail>('/adminPage/log/tailPath', { path, guid })
}

export interface LogHistoryQuery {
  path: string
  keyword?: string
  limit?: number
  offset?: number
  /** '' / 2xx / 3xx / 4xx / 5xx / error（access>=400 或 error 日志 error 及以上级别） */
  status?: string
  method?: string
  useRegex?: number
  since?: number
  until?: number
  [key: string]: unknown
}

export function queryLogHistory(params: LogHistoryQuery) {
  return api.post<LogHistory>('/adminPage/log/history', params)
}

export function downloadLogPath(path: string) {
  const name = path.split('/').pop() || 'nginx.log'
  return downloadFile(`/adminPage/log/downPath?path=${encodeURIComponent(path)}`, name)
}

export function fetchLogPage(params: { current: number; limit: number }) {
  return api.post<PageResult<Row>>('/adminPage/log/getPage', {
    curr: params.current,
    limit: params.limit
  })
}

export function saveLog(path: string) {
  return api.post('/adminPage/log/addOver', { path })
}

export function deleteLog(id: string) {
  return api.post('/adminPage/log/del', { id })
}

/** 增量读取日志：guid 相同的连续调用只返回新增内容 */
export function fetchLogTail(id: string, guid: string) {
  return api.post<string>('/adminPage/log/tailCmd', { id, guid })
}
