import { api } from './client'
import type { PageResult } from './types'

export interface OperationRow {
  id?: string
  time: string
  adminName?: string
  module?: string
  action?: string
  result?: string
  ip?: string
  status?: number | string
  durationMs?: number | string
  message?: string
  path?: string
}

export function fetchOperationPage(
  params: { current: number; limit: number; keywords?: string },
  signal?: AbortSignal
) {
  return api.post<PageResult<OperationRow>>(
    '/adminPage/operation/getPage',
    {
      curr: params.current,
      limit: params.limit,
      keywords: params.keywords ?? ''
    },
    { signal }
  )
}
