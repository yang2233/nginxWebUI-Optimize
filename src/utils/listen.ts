import { joinListen, splitListen } from './proxy'

/** 一条监听绑定：独立 IP / 端口 / 是否 SSL */
export interface ListenBinding {
  ip: string
  port: string
  ssl: number
  /** 四层（stream）监听是否为 UDP；HTTP 绑定不使用 */
  udp?: number
}

function normalize(list: unknown): ListenBinding[] {
  if (!Array.isArray(list)) return []
  const out: ListenBinding[] = []
  for (const item of list) {
    if (!item || typeof item !== 'object') continue
    const row = item as Record<string, unknown>
    const port = String(row.port ?? '').trim()
    const entry: ListenBinding = { ip: String(row.ip ?? '').trim(), port, ssl: row.ssl ? 1 : 0 }
    if (row.udp !== undefined && row.udp !== null) entry.udp = row.udp ? 1 : 0
    out.push(entry)
  }
  return out
}

export function parseListenBindings(raw: unknown): ListenBinding[] {
  if (Array.isArray(raw)) return normalize(raw)
  const text = String(raw ?? '').trim()
  if (!text) return []
  try {
    return normalize(JSON.parse(text))
  } catch {
    return []
  }
}

export function serializeListenBindings(list: ListenBinding[]): string {
  return JSON.stringify(
    list.map((item) => {
      const entry: ListenBinding = { ip: item.ip.trim(), port: item.port.trim(), ssl: item.ssl ? 1 : 0 }
      if (item.udp !== undefined && item.udp !== null) entry.udp = item.udp ? 1 : 0
      return entry
    })
  )
}

export interface LegacyListenSource {
  listen: string
  ssl: number
  rewriteListen?: string
  httpShare?: number
  kind?: 'http' | 'forward'
}

function legacyPorts(value: string): string[] {
  return splitListen(value)
    .ports.split(',')
    .map((port) => port.trim())
    .filter(Boolean)
}

/** 旧列（listen + ssl + rewrite_listen）推导绑定，兼容未保存过 listenJson 的旧数据 */
export function bindingsFromLegacy(source: LegacyListenSource): ListenBinding[] {
  const host = splitListen(source.listen).ip
  const ports = legacyPorts(source.listen)
  if (source.kind === 'forward') {
    return ports.map((port) => ({ ip: host, port, ssl: 0 }))
  }
  const ssl = source.ssl === 1 ? 1 : 0
  const out = ports.map((port) => ({ ip: host, port, ssl }))
  if (source.httpShare === 1) {
    const plainHost = splitListen(source.rewriteListen ?? '').ip
    out.push(
      ...legacyPorts(source.rewriteListen ?? '').map((port) => ({ ip: plainHost, port, ssl: 0 }))
    )
  }
  return out
}

export interface BindingSummary {
  listen: string
  ssl: number
  rewriteListen: string
}

/** 绑定回写旧列摘要：listen 取主监听（HTTPS 优先），rewrite_listen 取 plain 绑定 */
export function summarizeBindings(list: ListenBinding[]): BindingSummary {
  const https = list.filter((item) => item.ssl)
  const plain = list.filter((item) => !item.ssl)
  const main = https.length ? https : list
  const ip = main[0]?.ip ?? ''
  const listen = joinListen(
    ip,
    main
      .map((item) => item.port)
      .filter(Boolean)
      .join(',')
  )
  const plainIp = plain[0]?.ip ?? ''
  const rewriteListen = joinListen(
    plainIp,
    plain
      .map((item) => item.port)
      .filter(Boolean)
      .join(',')
  )
  return { listen, ssl: https.length ? 1 : 0, rewriteListen }
}

/** 绑定级校验（反向代理）；返回错误文案与定位字段，合法返回 null */
export function checkHttpBindings(
  list: ListenBinding[],
  flags: { rewrite: number; httpShare: number },
  isPort: (port: string) => boolean,
  validateIp: (ip: string) => string
): { message: string; key: string } | null {
  if (!list.length) return { message: '请至少添加一条监听', key: 'listen' }
  const seen = new Set<string>()
  for (const item of list) {
    if (!isPort(item.port)) return { message: `端口「${item.port}」需为 1–65535 的数字`, key: 'listen' }
    const key = `${item.ip}:${item.port}`
    if (seen.has(key)) return { message: `监听重复：${item.ip || '*'}:${item.port}`, key: 'listen' }
    seen.add(key)
    if (item.ip) {
      const message = validateIp(item.ip)
      if (message) return { message, key: 'listenIp' }
    }
  }
  const httpsPorts = new Set(list.filter((item) => item.ssl).map((item) => item.port))
  const plainPorts = new Set(list.filter((item) => !item.ssl).map((item) => item.port))
  if (plainPorts.size && !flags.rewrite && !flags.httpShare) {
    return { message: '请选择 HTTP 监听的用途：共用 server 或强制跳转 HTTPS', key: 'rewriteListen' }
  }
  if ((flags.rewrite || flags.httpShare) && !plainPorts.size) {
    return { message: '开启共用 server / 强制跳转后请添加 HTTP 监听', key: 'rewriteListen' }
  }
  for (const port of plainPorts) {
    if (httpsPorts.has(port)) return { message: 'HTTP 端口不能与 HTTPS 监听端口相同', key: 'rewriteListen' }
  }
  return null
}
