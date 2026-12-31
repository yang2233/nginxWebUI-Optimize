import { api, MOCK, UnauthorizedError, fetchWithTimeout } from './client'
import type { Row } from '@/components/ProTable.vue'
import type { CrudApi } from '@/composables/useCrud'

/** 黑白名单：name + ip（多行，一行一个 IP/网段） */
export const denyAllowApi: CrudApi = {
  list: (signal) => api.post<Row[]>('/api/denyAllow/getList', undefined, { signal }),
  save: (data) => api.post('/api/denyAllow/insertOrUpdate', data),
  remove: (id) => api.post('/api/denyAllow/del', { id })
}

export type DenyKind = 'http' | 'stream'

export interface DenyAccessSetting {
  mode: number
  denyId: string
  allowId: string
}

export interface DenyAccess {
  http: DenyAccessSetting
  stream: DenyAccessSetting
}

export function fetchDenyAccess(signal?: AbortSignal) {
  return api.post<DenyAccess>('/api/denyAllow/getAccess', undefined, { signal })
}

export function saveDenyAccess(kind: DenyKind, setting: DenyAccessSetting) {
  return api.post<DenyAccessSetting>('/api/denyAllow/setAccess', {
    kind,
    mode: setting.mode,
    denyId: setting.denyId,
    allowId: setting.allowId
  })
}

/**
 * 用户名单：name=用户名，pass=密码，descr=备注。
 * 文件路径由后端拼（home/password/<name>），前端不传。
 */
export const passwordApi: CrudApi = {
  list: (signal) => api.post<Row[]>('/api/password/getList', undefined, { signal }),
  save: (data) => api.post('/api/password/insertOrUpdate', data),
  remove: (id) => api.post('/api/password/del', { id })
}

/** 静态站点允许的目标基础目录 */
export interface WwwBase {
  key: string
  label: string
  dir: string
}

/** 静态站点备份快照 */
export interface WwwBackup {
  name: string
  time: number
  size: number
}

/** 静态站点：dir + descr；新增必须带一个 zip 的临时路径（后端负责解压） */
export const wwwApi = {
  list: (signal?: AbortSignal) => api.post<Row[]>('/api/www/getList', undefined, { signal }),
  bases: (signal?: AbortSignal) => api.post<WwwBase[]>('/api/www/getBases', undefined, { signal }),
  addOver: (data: Row) => api.post('/api/www/addOver', data),
  remove: (id: string) => api.post('/api/www/del', { id }),
  backup: (id: string) => api.post<WwwBackup>('/api/www/backup', { id }),
  backups: (id: string) => api.post<WwwBackup[]>('/api/www/getBackups', { id }),
  restore: (id: string, name: string) => api.post('/api/www/restore', { id, name }),
  backupRemove: (id: string, name: string) => api.post('/api/www/backupDel', { id, name })
}

/** 下载站点备份 zip（POST 表单，与配置备份下载同模式） */
export async function downloadWwwBackup(id: string, name: string): Promise<void> {
  if (MOCK) return
  const form = new FormData()
  form.append('id', id)
  form.append('name', name)
  const response = await fetchWithTimeout(
    '/api/www/backupDownload',
    { method: 'POST', body: form, credentials: 'include' },
    120000
  )
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const blob = await response.blob()
  if ((response.headers.get('content-type') ?? '').includes('application/json')) {
    const parsed = JSON.parse(await blob.text()) as { success?: boolean; msg?: string }
    if (parsed.success === false) throw new Error(parsed.msg || '下载失败')
  }
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

/**
 * 上传文件到后端临时目录，返回临时路径。
 * 静态站点用 uploadZip 再把路径传给 /api/www/addOver；
 * 证书上传则把 pem/key 的临时路径交给 /api/cert/addOver。
 */
export async function uploadFile(file: File): Promise<string> {
  if (MOCK) return '/tmp/mock-upload.zip'

  const form = new FormData()
  form.append('file', file)

  const res = await fetchWithTimeout('/adminPage/main/upload', {
    method: 'POST',
    credentials: 'include',
    body: form
  }, 60000)
  const text = await res.text()
  let json: { success?: boolean; msg?: string; obj?: string }
  try {
    json = JSON.parse(text)
  } catch {
    if (res.redirected || text.includes('<html')) throw new UnauthorizedError()
    throw new Error('上传失败：响应不是 JSON')
  }
  if (!json.success || !json.obj) throw new Error(json.msg || '上传失败')
  return json.obj
}

/** @deprecated 用 uploadFile；保留旧名字兼容静态站点页面 */
export const uploadZip = uploadFile
