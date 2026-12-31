export interface SuggestedParam {
  name: string
  value: string
}

/** 基础参数：一组通用推荐，避免把向导做成配置分类页。 */
export const recommendedBasic: SuggestedParam[] = [
  { name: 'worker_processes', value: 'auto' },
  { name: 'worker_rlimit_nofile', value: '65535' },
  { name: 'worker_shutdown_timeout', value: '30s' },
  {
    name: 'events',
    value: `{
  worker_connections 10240;
  multi_accept on;
}`
  }
]

/** HTTP 参数：取自当前 HTTP 参数表（排除 map 指令）的维护快照。 */
export const recommendedHttp: SuggestedParam[] = [
  { name: "default_type", value: "application/octet-stream" },
  { name: "log_format", value: "main '$host $remote_addr - $remote_user [$time_local] \"$request\" ' '$status $upstream_status $body_bytes_sent \"$http_referer\" ' '\"$http_user_agent\" \"$http_x_forwarded_for\" ' '$ssl_protocol $ssl_cipher $upstream_addr $request_time $upstream_response_time '" },
  { name: "access_log", value: "logs/access.log main" },
  { name: "sendfile", value: "on" },
  { name: "tcp_nopush", value: "on" },
  { name: "tcp_nodelay", value: "on" },
  { name: "keepalive_timeout", value: "120" },
  { name: "charset", value: "utf-8" },
  { name: "server_tokens", value: "off" },
  { name: "underscores_in_headers", value: "on" },
  { name: "client_max_body_size", value: "1000m" },
  { name: "client_header_timeout", value: "1m" },
  { name: "client_body_timeout", value: "1m" },
  { name: "client_body_buffer_size", value: "512k" },
  { name: "client_body_in_single_buffer", value: "on" },
  { name: "client_header_buffer_size", value: "16k" },
  { name: "large_client_header_buffers", value: "4 32k" },
  { name: "proxy_buffer_size", value: "128k" },
  { name: "proxy_buffering", value: "on" },
  { name: "proxy_buffers", value: "16 256k" },
  { name: "proxy_busy_buffers_size", value: "512k" },
  { name: "proxy_temp_file_write_size", value: "2048k" },
  { name: "proxy_max_temp_file_size", value: "1024m" },
  { name: "gzip", value: "on" },
  { name: "gzip_min_length", value: "1k" },
  { name: "gzip_buffers", value: "4 16k" },
  { name: "gzip_comp_level", value: "5" },
  { name: "gzip_types", value: "text/plain text/xml text/css text/javascript application/javascript application/json application/xml image/svg+xml application/x-font-ttf application/x-font-woff font/woff2" },
  { name: "gzip_disable", value: "\"MSIE [1-6]\\.\"" },
  { name: "gzip_vary", value: "on" },
  { name: "gzip_proxied", value: "any" },
]

/** Stream 参数：四层代理统一日志格式 log_format，以及连接超时、缓冲与日志文件缓存；不写全局 access_log。 */
export const recommendedStream: SuggestedParam[] = [
  {
    name: "log_format",
    value: "nginxwebui_stream '$remote_addr [$time_local] ' '$protocol $status $bytes_sent $bytes_received ' '$session_time \"$upstream_addr\" ' '\"$upstream_bytes_sent\" \"$upstream_bytes_received\" \"$upstream_connect_time\"'"
  },
  { name: "open_log_file_cache", value: "off" },
  { name: "proxy_connect_timeout", value: "30s" },
  { name: "proxy_timeout", value: "10m" },
  { name: "proxy_buffer_size", value: "32k" },
  { name: "tcp_nodelay", value: "on" }
]

export const recommendedByKind = {
  basic: recommendedBasic,
  http: recommendedHttp,
  stream: recommendedStream
} as const

export type SuggestionKind = keyof typeof recommendedByKind

/** add_header 等指令可以出现多次，应用时按「同名追加」处理。 */
export function isRepeatableDirective(name: string): boolean {
  return /^(add_header|add_trailer|proxy_set_header)$/.test(name.trim())
}
