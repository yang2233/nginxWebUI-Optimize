import type { ParamRow } from '@/components/ParamTable.vue'
import type { ParsedParamRow } from '@/api/conf'

/**
 * 允许同名多条的指令（小写白名单）。
 * 导入时这些指令不再按名称去重/覆盖，而是全部追加；未列出的指令仍按“同名覆盖第一条”处理。
 */
const REPEATABLE_PARAM_NAMES = new Set([
  // 监听 / 访问控制 / 日志
  'listen',
  'allow',
  'deny',
  'include',
  'access_log',
  'error_log',
  'error_page',
  // 请求头 / 响应头 / 代理参数
  'add_header',
  'add_trailer',
  'proxy_set_header',
  'proxy_hide_header',
  'proxy_pass_header',
  'proxy_cookie_domain',
  'proxy_cookie_path',
  'proxy_redirect',
  'fastcgi_param',
  'uwsgi_param',
  'scgi_param',
  'grpc_set_header',
  'more_set_headers',
  'more_clear_headers',
  // 重写 / 变量
  'set',
  'rewrite',
  'auth_request_set',
  // TLS
  'ssl_certificate',
  'ssl_certificate_key',
  'ssl_conf_command',
  'proxy_ssl_conf_command',
  'ssl_session_ticket_key',
  // 缓存 / 限流 / 日志格式
  'proxy_cache_valid',
  'proxy_cache_path',
  'fastcgi_cache_path',
  'uwsgi_cache_path',
  'scgi_cache_path',
  'limit_req_zone',
  'limit_conn_zone',
  'limit_req',
  'limit_conn',
  'log_format',
  // 块级行（http/stream 参数导入时）
  'server',
  'limit_except'
])

export function isRepeatableParam(name: string): boolean {
  return REPEATABLE_PARAM_NAMES.has(String(name ?? '').trim().toLowerCase())
}

/** 把配置解析结果合并进参数列表：同名同值跳过，可重复指令保留多行，其余同名覆盖，未出现过的追加 */
export function mergeParsedParams(target: ParamRow[], input: ParsedParamRow[]) {
  const seen = new Set<string>()
  const existingKeys = new Set(
    target
      .filter((item) => !item.templateValue)
      .map((item) => `${String(item.name ?? '').trim()}\u0000${String(item.value ?? '').trim()}`)
  )
  let added = 0
  let updated = 0
  let skipped = 0

  for (const row of input) {
    if (row.name === '__raw__') {
      target.push({ name: '__raw__', value: row.value, position: 0 })
      added += 1
      continue
    }
    const name = String(row.name ?? '').trim()
    const value = String(row.value ?? '').trim()
    const key = `${name}\u0000${value}`
    if (existingKeys.has(key)) {
      skipped += 1
      continue
    }
    if (isRepeatableParam(name)) {
      target.push({ name: row.name, value: row.value, position: 0 })
      existingKeys.add(key)
      added += 1
      continue
    }
    if (seen.has(name)) {
      skipped += 1
      continue
    }
    seen.add(name)
    const existing = target.find(
      (item) => String(item.name ?? '').trim() === name && !item.templateValue
    )
    if (existing) {
      existing.value = row.value
      updated += 1
    } else {
      target.push({ name: row.name, value: row.value, position: 0 })
      added += 1
    }
    existingKeys.add(key)
  }

  return { added, updated, skipped }
}
