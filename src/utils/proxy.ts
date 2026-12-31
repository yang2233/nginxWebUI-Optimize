export interface ListenParts {
  ip: string
  ports: string
}

/** 把 listen 拆成「地址 + 端口列表」，兼容 [::]:443 与 0.0.0.0:443,8443。 */
export function splitListen(value: unknown): ListenParts {
  const text = String(value ?? '').trim()
  if (!text) return { ip: '', ports: '' }
  if (text.startsWith('[')) {
    const end = text.indexOf(']')
    if (end > 0) {
      return { ip: text.slice(0, end + 1), ports: text.slice(end + 1).replace(/^:/, '') }
    }
  }
  const index = text.indexOf(':')
  if (index > 0) return { ip: text.slice(0, index), ports: text.slice(index + 1) }
  return { ip: '', ports: text }
}

export function joinListen(ip: string, ports: string): string {
  const host = String(ip ?? '').trim()
  const list = String(ports ?? '').trim()
  if (!host) return list
  const wrapped = host.startsWith('[') || !host.includes(':') ? host : `[${host}]`
  return `${wrapped}:${list}`
}

export function parseListenPorts(value: unknown): string[] {
  return splitListen(value)
    .ports.split(',')
    .map((port) => port.trim())
    .filter(Boolean)
}

export interface ListenPortItem {
  port: string
  address: string
}

/** 监听地址拆成端口；IP / 协议信息保留在 chip 的 title 里（也兼容直接传入列表行） */
export function listenItems(value: unknown): ListenPortItem[] {
  const source =
    value && typeof value === 'object' && 'listen' in (value as Record<string, unknown>)
      ? (value as { listen?: unknown }).listen
      : value
  return String(source ?? '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
    .map((token) => {
      let port = token
      if (token.startsWith('[')) {
        const end = token.indexOf(']')
        port = end >= 0 ? token.slice(end + 1).replace(/^:/, '') : token
      } else if (token.includes(':')) {
        port = token.slice(token.lastIndexOf(':') + 1)
      }
      return { port, address: token }
    })
}

/** 端口去掉前导零，输入 0443 也按 443 处理 */
export function normalizePort(value: string): string {
  return value.trim().replace(/^0+(?=\d)/, '')
}

export function validatePort(value: string): string {
  if (!/^\d+$/.test(value) || Number(value) < 1 || Number(value) > 65535) {
    return `端口「${value}」需为 1–65535 的数字`
  }
  return ''
}

/** 兼容后端不同历史格式的布尔值：true / 1 / "true" / "1" / "yes" / "on"。 */
export function isEnabledValue(value: unknown): boolean {
  if (typeof value === 'boolean') return value
  if (typeof value === 'number') return value === 1
  const text = String(value ?? '').trim().toLowerCase()
  return text === '1' || text === 'true' || text === 'yes' || text === 'on'
}
