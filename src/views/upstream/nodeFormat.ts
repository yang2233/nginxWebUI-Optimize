import { SERVER_STATUS, type UpstreamServerRow } from '@/api/upstream'

/**
 * 节点展示 / 编辑的共享工具：列表页摘要 chips、行内编辑草稿、
 * 以及与后端 ConfBuilder.build_node_str 逐字对齐的 server 行拼装。
 */

/** 宽松节点结构：兼容提交行（数字字段）与行内编辑草稿（字符串字段） */
export interface NodeLike {
  server?: string
  port?: number | string
  weight?: number | string
  failTimeout?: number | string
  maxFails?: number | string
  maxConns?: number | string
  status?: string
  param?: string
  enable?: number | boolean | string
}

/** 行内编辑草稿：输入框统一按字符串持有，提交时再转数字 */
export interface NodeDraft {
  server: string
  port: string
  weight: string
  status: string
  enable: boolean
  maxFails: string
  failTimeout: string
  maxConns: string
  param: string
}

export type NodeParamKind = 'number' | 'duration' | 'status' | 'extra'

export interface NodeParam {
  key?: string
  value: string
  kind: NodeParamKind
}

export const MAX_MAX_CONNS = 2_147_483_647

export function isNodeEnabled(value: unknown): boolean {
  return value !== 0 && value !== false && value !== '0' && value !== 'false'
}

function notEmpty(value: unknown): boolean {
  return value !== undefined && value !== null && String(value).trim() !== ''
}

function text(value: unknown): string {
  return value === undefined || value === null ? '' : String(value)
}

export function statusLabel(status?: string): string {
  return SERVER_STATUS.find((item) => item.value === (status ?? 'none'))?.label ?? '正常'
}

export function nodeAddress(node: NodeLike): string {
  const host = text(node.server)
  const port = text(node.port)
  const target = host.includes(':') ? `[${host}]` : host
  return port ? `${target}:${port}` : target
}

/** 摘要 chips，顺序与生成行一致：weight / fail_timeout / max_fails / max_conns / 状态 / 自定义后缀 */
export function nodeParams(node: NodeLike): NodeParam[] {
  const params: NodeParam[] = []
  if (notEmpty(node.weight)) params.push({ key: 'weight', value: text(node.weight), kind: 'number' })
  if (notEmpty(node.failTimeout)) {
    const timeout = text(node.failTimeout)
    params.push({
      key: 'fail_timeout',
      value: timeout.endsWith('s') ? timeout : `${timeout}s`,
      kind: 'duration'
    })
  }
  if (notEmpty(node.maxFails)) params.push({ key: 'max_fails', value: text(node.maxFails), kind: 'number' })
  if (notEmpty(node.maxConns)) params.push({ key: 'max_conns', value: text(node.maxConns), kind: 'number' })
  if (node.status === 'backup') params.push({ value: 'backup', kind: 'status' })
  if (node.status === 'down') params.push({ value: 'down', kind: 'status' })
  if (notEmpty(node.param)) params.push({ value: text(node.param).trim(), kind: 'extra' })
  return params
}

/** 与后端 build_node_str 对齐；地址 / 端口不全时返回空串 */
export function buildNodeLine(node: NodeLike): string {
  const host = text(node.server).trim()
  const port = text(node.port).trim()
  if (!host || !port) return ''
  const target = host.includes(':') ? `[${host}]` : host
  let line = `server ${target}:${port}`
  if (notEmpty(node.weight)) line += ` weight=${text(node.weight).trim()}`
  if (notEmpty(node.failTimeout)) {
    const timeout = text(node.failTimeout).trim()
    line += ` fail_timeout=${timeout.endsWith('s') ? timeout : `${timeout}s`}`
  }
  if (notEmpty(node.maxFails)) line += ` max_fails=${text(node.maxFails).trim()}`
  if (notEmpty(node.maxConns)) line += ` max_conns=${text(node.maxConns).trim()}`
  if (node.status && node.status !== 'none') line += ` ${node.status}`
  if (notEmpty(node.param)) line += ` ${text(node.param).trim()}`
  return `${line};`
}

export function draftFromNode(node: UpstreamServerRow): NodeDraft {
  return {
    server: text(node.server),
    port: text(node.port),
    weight: text(node.weight),
    status: text(node.status) || 'none',
    enable: isNodeEnabled(node.enable),
    maxFails: text(node.maxFails),
    failTimeout: text(node.failTimeout),
    maxConns: text(node.maxConns),
    param: text(node.param)
  }
}

/** 草稿 → 提交行：空数字字段省略（与既有 applyNode 语义一致），保留主键 */
export function nodeFromDraft(draft: NodeDraft, origin?: UpstreamServerRow): UpstreamServerRow {
  const node: UpstreamServerRow = {
    server: draft.server.trim(),
    status: draft.status || 'none',
    enable: draft.enable ? 1 : 0
  }
  const numeric: ['port' | 'weight' | 'maxFails' | 'failTimeout' | 'maxConns', string][] = [
    ['port', draft.port],
    ['weight', draft.weight],
    ['maxFails', draft.maxFails],
    ['failTimeout', draft.failTimeout],
    ['maxConns', draft.maxConns]
  ]
  for (const [key, raw] of numeric) {
    const value = raw.trim()
    if (value) node[key] = Number(value)
  }
  const param = draft.param.trim()
  if (param) node.param = param
  if (origin?.id) node.id = origin.id
  if (origin?.upstreamId) node.upstreamId = origin.upstreamId
  return node
}

/** 行内编辑「完成」时的校验；返回 { 字段: 错误文案 } */
export function validateNodeDraft(draft: NodeDraft): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!draft.server.trim()) errors.server = '请填写地址'
  const port = draft.port.trim()
  if (!port) errors.port = '请填写端口'
  else if (!/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535) {
    errors.port = '端口必须是 1-65535 的整数'
  }
  const numeric: [keyof NodeDraft, string][] = [
    ['weight', '权重 weight'],
    ['maxFails', '最大失败 max_fails'],
    ['failTimeout', '失败等待 fail_timeout'],
    ['maxConns', '最大连接 max_conns']
  ]
  for (const [field, label] of numeric) {
    const raw = String(draft[field] ?? '').trim()
    if (!raw) continue
    if (!/^\d+$/.test(raw)) {
      errors[field] = `${label} 必须是非负整数`
      continue
    }
    if (field === 'maxConns' && Number(raw) > MAX_MAX_CONNS) {
      errors[field] = `最大连接 max_conns 不能超过 ${MAX_MAX_CONNS}`
    }
  }
  return errors
}
