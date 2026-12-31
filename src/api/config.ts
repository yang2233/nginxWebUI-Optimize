import { api } from './client'
import type { ConfigRow } from './types'

export type { ConfigRow }

/** /api/basic 下有一套完整的参数 CRUD，三组参数共用同一个控制器 */
export interface ConfigApi {
  list: (signal?: AbortSignal) => Promise<ConfigRow[]>
  save: (data: ConfigRow) => Promise<unknown>
  remove: (id: string) => Promise<unknown>
}

const factory = (prefix: string): ConfigApi => ({
  list: (signal) => api.post<ConfigRow[]>(`/api/basic/get${prefix}`, undefined, { signal }),
  save: (data) => api.post(`/api/basic/insertOrUpdate${prefix}`, { ...data }),
  remove: (id) => api.post(`/api/basic/del${prefix}`, { id })
})

export const basicApi = factory('Basic')
export const httpApi = factory('Http')
export const streamApi = factory('Stream')

/** 拖动排序后按完整顺序重写 seq */
export function reorderConfig(kind: string, ids: string[]) {
  return api.post('/api/basic/reorder', { kind, ids: ids.join(',') })
}

/** 应用建议配置：同名合并，add_header 等多值指令追加 */
export function applyConfigPreset(
  kind: 'basic' | 'http' | 'stream',
  rows: { name: string; value: string }[]
) {
  return api.post<{ created: number; updated: number; skipped: number }>(
    '/api/basic/applyPreset',
    { kind, rows: JSON.stringify(rows) },
    { timeout: 60000 }
  )
}

/** 预览某一组全局参数生成的 nginx 配置片段（只读） */
export function previewConfig(kind: 'basic' | 'http' | 'stream') {
  return api.post<{ kind: string; conf: string }>('/api/basic/preview', { kind })
}
