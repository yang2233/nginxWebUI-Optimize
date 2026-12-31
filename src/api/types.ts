/** 后端统一响应包：com.cym.utils.JsonResult */
export interface JsonResult<T = unknown> {
  success: boolean
  status?: string
  msg?: string
  obj: T
}

/** 后端分页包：com.cym.sqlhelper.bean.Page */
export interface PageResult<T> {
  count: number
  curr: number
  limit: number
  records: T[]
}

/** com.cym.model.Server */
export interface ServerTargetItem {
  path: string
  target: string
  type: number
}

export interface ServerRow {  id: string
  serverName?: string
  listen?: string
  descr?: string
  proxyType?: number
  proxyUpstreamId?: string
  ssl?: number
  http2?: number
  enable?: boolean
  pem?: string
  key?: string
  rewrite?: number
  rewriteListen?: string
  httpShare?: number
  protocols?: string
  ipv6?: number
  def?: number
  proxyProtocol?: number
  reuseport?: boolean
  denyAllow?: number
  passwordId?: string
  pemStr?: string
  keyStr?: string
  /** 列表接口附加：location / TCP 代理路径的简略信息 */
  targetItems?: ServerTargetItem[]
  /** 列表接口附加：纯文本兜底摘要 */
  targetSummary?: string
  createTime?: number
  updateTime?: number
}

/** com.cym.model.Basic / Http / Stream 三者结构一致：name + value (+ seq / enable) */
export interface ConfigRow {
  id?: string
  name: string
  value: string
  seq?: number
  unit?: string
  enable?: boolean
  createTime?: number
  updateTime?: number
}

/** Python 版新增表 forward（正向代理） */
export interface ForwardRow {
  id?: string
  name?: string
  /** 监听地址：3128 / 0.0.0.0:3128 / [::]:3128 */
  listen?: string
  /** 监听绑定 JSON：[{ip, port, ssl}] */
  listenJson?: string
  /** DNS 解析服务器，空格分隔，可带 ipv6=off */
  resolver?: string
  descr?: string
  enable?: boolean
  /** 0 不限制 / 1 黑名单 / 2 白名单 / 3 黑白名单 */
  denyAllow?: number
  denyId?: string
  allowId?: string
  /** 引用「用户名单」表，启用 basic auth */
  passwordId?: string
  /** 正向代理附加参数（JSON 数组，追加/前置） */
  forwardParamJson?: string
  /** 正向代理的多条 location：[{ path, proxyPass, params }] */
  locationJson?: string
  /** 正向代理的 server 级自定义参数 */
  serverParamJson?: string
  resolverValid?: number
  resolverIpv6Off?: boolean
  resolverTimeout?: number
  reuseport?: boolean
  connectEnable?: boolean
  connectAllow?: string
  connectTimeout?: number
  dataTimeout?: number
  sslServerName?: boolean
  httpVersion?: string
  nextUpstream?: string
  nextTries?: number
  nextTimeout?: number
  accessLog?: string
  errorLog?: string
  seq?: number
  createTime?: number
  updateTime?: number
}

/** 当前登录管理员（只保留前端需要的字段，后端 Admin 还含 pass/token） */
export interface Admin {
  id?: string
  name: string
  descr?: string
  type?: number
}
