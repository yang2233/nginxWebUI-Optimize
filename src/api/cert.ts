import { api, fetchWithTimeout } from './client'
import { downloadFile } from '@/utils/download'
import type { PageResult } from './types'
import type { Row } from '@/components/ProTable.vue'

/** com.cym.model.Cert */
export interface CertRow {
  id?: string
  domain?: string
  descr?: string
  /** type=1 时：upload 上传 / local 指定路径 */
  source?: string
  /** 0 申请证书（DNS API） 1 指定本地路径 2 DNS 验证（acme-dns） */
  type?: number
  encryption?: string
  makeTime?: number
  endTime?: number
  pem?: string
  key?: string
  dnsType?: string
  /** 证书文件健康状态：待签发 / 正常 / 文件缺失 / 文件无效 */
  fileState?: 'ok' | 'pending' | 'missing' | 'invalid'
  fileError?: string
  [key: string]: unknown
}

export function fetchCertPage(
  params: { current: number; limit: number; keywords?: string },
  signal?: AbortSignal
) {
  return api.post<PageResult<CertRow>>(
    '/api/cert/getPage',
    {
      current: params.current,
      limit: params.limit,
      keywords: params.keywords ?? ''
    },
    { signal }
  )
}

export function saveCert(data: CertRow) {
  return api.post('/api/cert/addOver', data as unknown as Record<string, unknown>)
}

/** 编辑弹窗取全量字段（列表接口不返回 DNS 凭证） */
export function fetchCertDetail(id: string) {
  return api.post<CertRow>('/adminPage/cert/detail', { id })
}

export function deleteCert(id: string) {
  return api.post('/api/cert/del', { id })
}

/**
 * 申请 / 续签：后端同步执行 acme.sh，最长约 3 分钟，失败时返回终端输出。
 * type: issue 申请 / renew 续签
 */
export function applyCert(id: string, type: 'issue' | 'renew') {
  // 后端 _run_acme 超时 180s，这里必须放宽（默认 20s 会把正常签发判成超时失败）
  return api.post('/api/cert/apply', { id, type }, { timeout: 240000 })
}

/** acme-dns 模式：取需要手动添加的 CNAME 记录 */
export interface CertCode {
  domain: string
  type: string
  value: string
}

export function fetchCertCodes(id: string) {
  return api.post<CertCode[]>('/adminPage/cert/getTxtValue', { id })
}

/** 从证书文件/本地路径解析 SAN + CN 适用域名 */
export async function parseCertDomains(data: { file?: File; path?: string }): Promise<string[]> {
  const form = new FormData()
  if (data.file) form.append('file', data.file, data.file.name)
  if (data.path) form.append('path', data.path)
  const response = await fetchWithTimeout('/adminPage/cert/parseDomains', {
    method: 'POST',
    credentials: 'include',
    body: form
  }, 60000)
  const text = await response.text()
  let json: { success?: boolean; obj?: string[]; msg?: string }
  try {
    json = JSON.parse(text) as { success?: boolean; obj?: string[]; msg?: string }
  } catch {
    throw new Error('解析域名失败')
  }
  if (!json.success || !json.obj) throw new Error(json.msg || '未能解析出域名')
  return json.obj
}

export function downloadCert(id: string) {
  return downloadFile(`/adminPage/cert/download?id=${encodeURIComponent(id)}`, `cert-${id}.zip`)
}

/** DNS 服务商（值即后端 cert.dnsType） */
export const DNS_PROVIDERS = [
  { label: '阿里云', value: 'ali' },
  { label: '腾讯云', value: 'tencent' },
  { label: 'DNSPod', value: 'dp' },
  { label: 'Cloudflare（Global Key）', value: 'cf' },
  { label: 'Cloudflare（API Token）', value: 'cfToken' },
  { label: 'GoDaddy', value: 'gd' },
  { label: '华为云', value: 'hw' },
  { label: 'AWS Route53', value: 'aws' },
  { label: 'IPv64', value: 'ipv64' }
]

/** 各服务商需要的凭证字段 */
export const DNS_CRED_FIELDS: Record<string, { prop: string; label: string }[]> = {
  ali: [
    { prop: 'aliKey', label: 'AccessKey' },
    { prop: 'aliSecret', label: 'Secret' }
  ],
  tencent: [
    { prop: 'tencentSecretId', label: 'SecretId' },
    { prop: 'tencentSecretKey', label: 'SecretKey' }
  ],
  dp: [
    { prop: 'dpId', label: 'DNSPod ID' },
    { prop: 'dpKey', label: 'DNSPod Key' }
  ],
  cf: [
    { prop: 'cfEmail', label: 'CF 邮箱' },
    { prop: 'cfKey', label: 'CF Global Key' }
  ],
  cfToken: [
    { prop: 'cfToken', label: 'API Token' },
    { prop: 'cfAccountId', label: 'Account ID（可选）' },
    { prop: 'cfZoneId', label: 'Zone ID（可选）' }
  ],
  gd: [
    { prop: 'gdKey', label: 'GoDaddy Key' },
    { prop: 'gdSecret', label: 'GoDaddy Secret' }
  ],
  hw: [
    { prop: 'hwUsername', label: '用户名' },
    { prop: 'hwPassword', label: '密码' },
    { prop: 'hwDomainName', label: '账号名' }
  ],
  aws: [
    { prop: 'awsAccessKeyId', label: 'AccessKey ID' },
    { prop: 'awsSecretAccessKey', label: 'Secret AccessKey' }
  ],
  ipv64: [{ prop: 'ipv64Token', label: 'IPv64 Token' }]
}

/**
 * 证书信息（保留给证书页使用）。
 */
