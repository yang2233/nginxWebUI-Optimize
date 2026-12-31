/** 毫秒时间戳 → yyyy-MM-dd HH:mm */
export function formatTime(value: unknown): string {
  if (typeof value !== 'number') return '—'
  const date = new Date(value)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 毫秒时间戳 → HH:mm:ss */
export function formatClock(value: unknown): string {
  if (typeof value !== 'number') return '—'
  const date = new Date(value)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

/**
 * 后端很多数值字段是带单位的字符串：cpuRatio="31.40%"、totalMemorySize="15.8 GiB"，
 * 所以先剔除非数字字符再转，避免 Number("31.40%") 得到 NaN。
 */
export function toNumber(value: unknown, fallback = 0): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : fallback
  const n = Number(String(value ?? "").replace(/[^0-9.+-]/g, ""))
  return Number.isFinite(n) ? n : fallback
}

/** 毫秒时间戳 → yyyy-MM-dd */
export function formatDate(value: unknown): string {
  const ts = Number(value)
  if (!Number.isFinite(ts) || ts <= 0) return '—'
  const date = new Date(ts)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}