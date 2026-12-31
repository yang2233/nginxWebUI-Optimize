import { api } from './client'

/** com.cym.ext.ConfFile */
export interface ConfFile {
  name: string
  conf: string
}

/** com.cym.ext.ConfExt */
export interface ConfExt {
  conf: string
  fileList: ConfFile[]
}

/** 读取「按数据库生成」的配置 */
export function loadConf() {
  return api.post<ConfExt>('/adminPage/conf/loadConf')
}

/** 读取磁盘上的线上配置（含 conf.d 下同名文件） */
export function loadOrg(nginxPath: string) {
  return api.post<ConfExt>('/adminPage/conf/loadOrg', { nginxPath })
}

export interface PathSetting {
  nginxPath?: string
  nginxExe?: string
  nginxDir?: string
}

export function getKey(key: string) {
  return api.post<string>('/adminPage/conf/getKey', { key })
}

export interface ScanResult {
  nginxDir?: string
  nginxExe?: string
  nginxPath?: string
  message?: string
  /** 安装目录下缺少的目录，例如 logs / temp */
  missingDirs?: string[]
}

/**
 * 根据安装目录探测 nginx 可执行文件与 nginx.conf。
 * 返回空字符串表示该位置没找到。
 */
export function scanNginxDir(nginxDir: string) {
  return api.post<ScanResult>('/adminPage/conf/scanDir', { nginxDir })
}

export function saveCmd(paths: PathSetting) {
  return api.post<PathSetting>('/adminPage/conf/saveCmd', {
    nginxPath: paths.nginxPath ?? '',
    nginxExe: paths.nginxExe ?? '',
    nginxDir: paths.nginxDir ?? ''
  })
}

/** nginx -t：把当前编辑内容写到临时目录后校验，返回终端输出 */
export function checkConf(paths: PathSetting, json: string) {
  return api.post<string>('/adminPage/conf/check', {
    nginxPath: paths.nginxPath ?? '',
    nginxExe: paths.nginxExe ?? '',
    nginxDir: paths.nginxDir ?? '',
    json
  })
}

/** 用编辑内容覆盖线上配置（会写 conf.d 并备份） */
export function replaceConf(json: string, descr = '') {
  return api.post('/adminPage/conf/replace', { json, descr })
}

/** nginx -s reload */
export function reloadNginx(paths: PathSetting) {
  return api.post<string>('/adminPage/conf/reload', {
    nginxPath: paths.nginxPath ?? '',
    nginxExe: paths.nginxExe ?? '',
    nginxDir: paths.nginxDir ?? ''
  })
}

/** 是否按域名拆分成 conf.d */
export function setDecompose(on: boolean) {
  return api.post('/adminPage/conf/decompose', { decompose: on ? 'true' : 'false' })
}

/** 启动 / 停止 nginx（走 conf/runCmd 的白名单命令） */
export function runNginxCmd(cmd: 'startNormal' | 'stopNormal') {
  return api.post<string>('/adminPage/conf/runCmd', { cmd, type: '' })
}

export function fetchNginxStatus() {
  return api.post<string>('/adminPage/conf/nginxStatus')
}

/** 用数据库里的配置做一次 nginx -t */
export function checkBaseConf() {
  return api.post<string>('/adminPage/conf/checkBase')
}

/* -------------------- Base64：后端 check/replace 收的是 base64 -------------------- */

export function b64encode(text: string): string {
  const bytes = new TextEncoder().encode(text ?? '')
  let binary = ''
  const chunk = 0x8000
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk))
  }
  return btoa(binary)
}

export function b64decode(text: string): string {
  const binary = atob(text ?? '')
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
  return new TextDecoder().decode(bytes)
}

/** 组装后端要的 json 参数 */
export function buildConfJson(nginxPath: string, main: string, files: ConfFile[]): string {
  return JSON.stringify({
    nginxPath,
    nginxContent: b64encode(main),
    subContent: files.map((file) => b64encode(file.conf)),
    subName: files.map((file) => file.name)
  })
}

export type ParamImportContext = 'basic' | 'http' | 'stream' | 'template'

export interface ParsedParamRow {
  name: string
  value: string
}

export interface ParseParamsResult {
  rows: ParsedParamRow[]
  warnings: string[]
}

/** 把粘贴/上传的 nginx 配置片段解析成参数行 */
export function parseParams(text: string, context: ParamImportContext) {
  return api.post<ParseParamsResult>('/adminPage/conf/parseParams', { text, context })
}
