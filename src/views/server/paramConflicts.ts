import type { ParamConflict } from '@/components/ParamTable.vue'
import type { LocationModel, ServerModel } from '@/api/server'

function warning(message: string): ParamConflict {
  return { message, tone: 'warning' }
}

function info(message: string): ParamConflict {
  return { message, tone: 'info' }
}

/**
 * Server 级参数里，与上方开关/输入框自动生成的指令同名的项。
 *
 * 这里只做“提示”，不改生成逻辑；具体以 `app/nginx/builder.py` 为准：
 * - ssl_session_timeout / ssl_ciphers / ssl_prefer_server_ciphers：开启 SSL 后会被合并进
 *   SSL 配置段（参数值作为覆盖值），不会在原位置重复输出；
 * - ssl_certificate / ssl_certificate_key / ssl_protocols：开启 SSL 后由证书/协议设置生成，
 *   自定义参数会再输出一次，属于真正的重复；
 * - http2：HTTP/2 选“新版写法”时生成 `http2 on`，同名参数会重复；
 * - server_name：域名输入框会生成 `server_name`，同名参数会重复。
 */
export function buildServerParamConflicts(form: ServerModel): Record<string, ParamConflict> {
  const conflicts: Record<string, ParamConflict> = {}
  const sslOn = Number(form.ssl) === 1

  if (String(form.serverName ?? '').trim()) {
    conflicts.server_name = warning('与「域名」自动生成的 server_name 重复，保存后会出现两条同名指令')
  }

  if (!sslOn) return conflicts

  const hasCert = Boolean(String(form.pem ?? '').trim() && String(form.key ?? '').trim())
  if (hasCert) {
    conflicts.ssl_certificate = warning('与「证书」设置生成的 ssl_certificate 重复')
    conflicts.ssl_certificate_key = warning('与「证书」设置生成的 ssl_certificate_key 重复')
    if (String(form.protocols ?? '').trim()) {
      conflicts.ssl_protocols = warning('与「SSL 协议版本」生成的 ssl_protocols 重复')
    }
  }

  conflicts.ssl_session_timeout = info('已合并进 SSL 配置段（此值生效），不会在原位置重复输出')
  conflicts.ssl_prefer_server_ciphers = info('已合并进 SSL 配置段（此值生效），不会在原位置重复输出')
  conflicts.ssl_ciphers = String(form.sslCiphers ?? '').trim()
    ? warning('加密套件以「SSL 加密套件」输入框为准，此参数不会生效')
    : info('已合并进 SSL 配置段（此值生效），不会在原位置重复输出')

  if (Number(form.http2) === 2) {
    conflicts.http2 = warning('与「HTTP/2」新版写法生成的 http2 on 重复')
  }

  return conflicts
}

/**
 * location 参数里，与 location 类型对应控件自动生成的指令同名的项。
 * 只覆盖当前界面能配置的几种类型，未暴露的开关（websocket / CORS 等）不做猜测。
 */
export function buildLocationParamConflicts(loc: LocationModel): Record<string, ParamConflict> {
  const conflicts: Record<string, ParamConflict> = {}
  const type = Number(loc.type ?? 0)

  if (type === 0 && String(loc.value ?? '').trim()) {
    conflicts.proxy_pass = warning('与「转发地址」自动生成的 proxy_pass 重复')
  } else if (type === 2 && String(loc.upstreamId ?? '').trim()) {
    conflicts.proxy_pass = warning('与「负载均衡」自动生成的 proxy_pass 重复')
  } else if (type === 1) {
    if (String(loc.rootPath ?? '').trim()) {
      const directive = String(loc.rootType ?? 'root') === 'alias' ? 'alias' : 'root'
      conflicts[directive] = warning(`与「站点目录」自动生成的 ${directive} 重复`)
    }
    if (String(loc.rootPage ?? '').trim()) {
      conflicts.index = warning('与「首页」自动生成的 index 重复')
    }
  } else if (type === 4 && String(loc.returnUrl ?? '').trim()) {
    conflicts.return = warning('与「重定向地址」自动生成的 return 重复')
  }

  return conflicts
}
