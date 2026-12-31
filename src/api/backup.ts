import { api, fetchWithTimeout } from './client'

/** 大库备份 / 恢复可能超过默认 20s，给足够时间避免请求被提前中断 */
const BACKUP_TIMEOUT = 300000

export interface NginxBackupRow {
  id: string
  time: string
  descr: string
  fileCount: number
  hasData?: boolean
}

export interface DbBackupRow {
  id: string
  time: string
  descr: string
  rowCount: number
}

export interface BackupPage<T> {
  count: number
  curr: number
  limit: number
  records: T[]
}

export function fetchNginxBackups(params: { curr: number; limit: number }, signal?: AbortSignal) {
  return api.post<BackupPage<NginxBackupRow>>(
    '/adminPage/backup/nginx/getPage',
    { curr: params.curr, limit: params.limit },
    { signal }
  )
}

export function createNginxBackup(descr: string) {
  return api.post<{ id: string }>('/adminPage/backup/nginx/create', { descr }, { timeout: BACKUP_TIMEOUT })
}

export function restoreNginxBackup(id: string) {
  return api.post<{ id: string; safetyId?: string | null }>(
    '/adminPage/backup/nginx/replace',
    { id },
    { timeout: BACKUP_TIMEOUT }
  )
}

export function deleteNginxBackup(id: string) {
  return api.post('/adminPage/backup/nginx/del', { id })
}

export function deleteAllNginxBackups() {
  return api.post('/adminPage/backup/nginx/delAll')
}

export async function downloadNginxBackup(row: NginxBackupRow): Promise<void> {
  const form = new FormData()
  form.append('id', row.id)
  const response = await fetchWithTimeout(
    '/adminPage/backup/nginx/download',
    { method: 'POST', body: form, credentials: 'include' },
    120000
  )
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const blob = await response.blob()
  if ((response.headers.get('content-type') ?? '').includes('application/json')) {
    try {
      const parsed = JSON.parse(await blob.text()) as { success?: boolean; msg?: string }
      if (parsed.success === false) throw new Error(parsed.msg || '下载失败')
    } catch (error) {
      if (error instanceof SyntaxError) throw new Error('备份文件读取失败')
      throw error
    }
  }
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `nginxwebui-nginx-${row.time.replace(/[: ]/g, '-')}.zip`
  link.click()
  URL.revokeObjectURL(url)
}

export function fetchDbBackups(params: { curr: number; limit: number }, signal?: AbortSignal) {
  return api.post<BackupPage<DbBackupRow>>(
    '/adminPage/backup/db/getPage',
    { curr: params.curr, limit: params.limit },
    { signal }
  )
}

export function createDbBackup(descr: string) {
  return api.post<{ id: string }>('/adminPage/backup/db/create', { descr }, { timeout: BACKUP_TIMEOUT })
}

export function restoreDbBackup(id: string) {
  return api.post<{ id: string; safetyId?: string | null }>(
    '/adminPage/backup/db/replace',
    { id },
    { timeout: BACKUP_TIMEOUT }
  )
}

export function deleteDbBackup(id: string) {
  return api.post('/adminPage/backup/db/del', { id })
}

export function deleteAllDbBackups() {
  return api.post('/adminPage/backup/db/delAll')
}

export async function downloadDbBackup(row: DbBackupRow): Promise<void> {
  const form = new FormData()
  form.append('id', row.id)
  const response = await fetchWithTimeout(
    '/adminPage/backup/db/download',
    { method: 'POST', body: form, credentials: 'include' },
    120000
  )
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const blob = await response.blob()
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    try {
      const parsed = JSON.parse(await blob.text()) as { success?: boolean; msg?: string }
      if (parsed.success === false) throw new Error(parsed.msg || '下载失败')
    } catch (error) {
      if (error instanceof SyntaxError) throw new Error('备份文件读取失败')
      throw error
    }
  }
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `nginxwebui-db-${row.time.replace(/[: ]/g, '-')}.json`
  link.click()
  URL.revokeObjectURL(url)
}

export async function importDbBackup(file: File, descr = '导入备份'): Promise<void> {
  const form = new FormData()
  form.append('file', file)
  form.append('descr', descr)
  const response = await fetchWithTimeout(
    '/adminPage/backup/db/import',
    { method: 'POST', body: form, credentials: 'include' },
    300000
  )
  const text = await response.text()
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  let payload: { success?: boolean; msg?: string } | null = null
  try {
    payload = JSON.parse(text) as { success?: boolean; msg?: string }
  } catch {
    throw new Error('导入响应格式错误')
  }
  if (payload?.success === false) throw new Error(payload.msg || '导入失败')
}

export async function downloadRuntimeLog(): Promise<void> {
  const response = await fetchWithTimeout('/adminPage/export/logExport', { credentials: 'include' }, 120000)
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'nginxWebUI.log'
  link.click()
  URL.revokeObjectURL(url)
}
