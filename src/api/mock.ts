import type { Admin, ConfigRow, PageResult, ServerRow } from './types'

/**
 * Mock 层：覆盖已实现页面的端点。
 * 作用有两个：
 *   1. npm run dev:mock 时前端可独立跑，不用起后端；
 *   2. 作为后端接口的"活文档"——字段名与真实返回保持一致。
 */

const now = Date.now()

const servers: ServerRow[] = [
  {
    id: '1',
    serverName: 'a.com www.a.com',
    descr: '生产主站',
    listen: '0.0.0.0:443',
    ssl: 1,
    http2: 2,
    rewrite: 1,
    rewriteListen: '80',
    enable: true,
    updateTime: now - 3600e3,
    targetItems: [
      { path: '/', target: 'http://10.0.0.11:8080', type: 0 },
      { path: '/api', target: 'app_upstream', type: 2 }
    ]
  },
  {
    id: '2',
    serverName: 'api.a.com',
    descr: 'API 网关',
    listen: '443',
    ssl: 1,
    http2: 2,
    enable: true,
    updateTime: now - 86400e3,
    targetItems: [{ path: '/v1', target: 'http://10.0.0.21:9000', type: 0 }]
  },
  {
    id: '3',
    serverName: 'static.a.com',
    descr: 'CDN 源站',
    listen: '80',
    ssl: 0,
    http2: 0,
    enable: true,
    updateTime: now - 3 * 86400e3,
    targetItems: [{ path: '/', target: '/www/static', type: 1 }]
  },
  {
    id: '4',
    serverName: 'old.a.com',
    descr: '待下线',
    listen: '8080',
    ssl: 0,
    http2: 0,
    enable: false,
    updateTime: now - 30 * 86400e3,
    targetItems: [{ path: '/', target: 'http://10.0.0.9:8080', type: 0 }]
  },
  {
    id: '5',
    serverName: 'b.com',
    descr: '官网',
    listen: '0.0.0.0:443',
    ssl: 1,
    http2: 0,
    enable: true,
    updateTime: now - 7200e3,
    targetItems: [{ path: '/', target: 'http://10.0.0.31:80', type: 0 }]
  }
]

/** 三组参数（/api/basic/*） */
const params: Record<'Basic' | 'Http' | 'Stream', ConfigRow[]> = {
  Basic: [
    { id: 'b1', name: 'worker_processes', value: 'auto' },
    { id: 'b2', name: 'events', value: '{\n    worker_connections  1024;\n    accept_mutex on;\n}' }
  ],
  Http: [
    { id: 'h1', name: 'include', value: 'mime.types', enable: true },
    { id: 'h2', name: 'default_type', value: 'application/octet-stream', enable: true },
    { id: 'h3', name: 'client_max_body_size', value: '100m', enable: true },
    { id: 'h4', name: 'sendfile', value: 'on', enable: false }
  ],
  Stream: [{ id: 's1', name: 'worker_connections', value: '1024' }]
}

/** 黑白名单 / 用户名单 / 静态站点 */
const stores: Record<string, Record<string, unknown>[]> = {
  denyAllow: [
    { id: 'd1', name: '办公网白名单', ip: '192.168.1.0/24\n10.0.0.8\n10.0.0.9' },
    { id: 'd2', name: '恶意 IP', ip: '1.2.3.4' }
  ],
  password: [
    { id: 'p1', name: 'admin', pass: 'admin123', descr: '内部后台' },
    { id: 'p2', name: 'guest', pass: 'guest', descr: '只读账号' }
  ],
  www: [
    { id: 'w1', dir: '/home/nginxWebUI/www/site', descr: '官网静态页', packageStatus: 'uploaded' },
    { id: 'w2', dir: '/home/nginxWebUI/www/docs', descr: '文档站', packageStatus: 'none' }
  ],
  forward: [
    {
      id: 'f1',
      name: '办公网出口代理',
      listen: '0.0.0.0:3128',
      resolver: '223.5.5.5 8.8.8.8',
      descr: '办公区上网代理',
      enable: true,
      denyAllow: 2,
      allowId: 'd1'
    },
    {
      id: 'f2',
      name: '临时代理',
      listen: '3129',
      resolver: '8.8.8.8',
      enable: false,
      denyAllow: 0
    }
  ]
}


/** 参数模板 / 负载均衡 */
const templates: Record<string, unknown>[] = [
  { id: 't1', name: '常用代理头', def: 'location' },
  { id: 't2', name: '安全响应头', def: 'server' }
]

const templateParams: Record<string, Record<string, unknown>[]> = {
  t1: [
    { name: 'proxy_set_header', value: 'X-Real-IP $remote_addr' },
    { name: 'proxy_set_header', value: 'X-Forwarded-For $proxy_add_x_forwarded_for' }
  ],
  t2: [
    { name: 'add_header', value: 'X-Frame-Options SAMEORIGIN' },
    { name: 'add_header', value: 'X-Content-Type-Options nosniff' }
  ]
}

const upstreams: Record<string, unknown>[] = [
  { id: 'u1', name: 'app_upstream', descr: '主应用集群', tactics: 'ip_hash', monitor: 1 },
  { id: 'u2', name: 'api_upstream', descr: 'API 集群', tactics: '', monitor: 0 }
]

const upstreamServers: Record<string, Record<string, unknown>[]> = {
  u1: [
    { id: 'us1', upstreamId: 'u1', server: '10.0.0.11', port: 8080, weight: 1, status: 'none', enable: 1 },
    { id: 'us2', upstreamId: 'u1', server: '10.0.0.12', port: 8080, weight: 1, status: 'none', enable: 1 },
    { id: 'us3', upstreamId: 'u1', server: '10.0.0.13', port: 8080, weight: 2, status: 'backup', enable: 1 }
  ],
  u2: [{ id: 'us4', upstreamId: 'u2', server: '10.0.1.21', port: 9090, weight: 1, status: 'none', enable: 1 }]
}

const upstreamParams: Record<string, Record<string, unknown>[]> = { u1: [], u2: [] }

const wwwBackups: Record<string, { name: string; time: number; size: number }[]> = {}


/** 概览 / 日志 */
const logs: Record<string, unknown>[] = [
  { id: 'l1', path: '/var/log/nginx/access.log' },
  { id: 'l2', path: '/var/log/nginx/error.log' }
]

let tailTick = 0


/** 管理员 */
const admins: Record<string, unknown>[] = [
  { id: 'a1', name: 'admin', descr: '超级管理员', type: 0 },
  { id: 'a2', name: 'ops', descr: '运维值班账号', type: 1 }
]


/** 证书 */
const certs: Record<string, unknown>[] = [
  {
    id: 'c1', domain: 'a.com', type: 0, dnsType: 'ali', encryption: 'RSA',
    makeTime: now - 10 * 86400e3, endTime: now + 80 * 86400e3,
    pem: '/home/nginxWebUI/cert/a.com.pem', key: '/home/nginxWebUI/cert/a.com.key'
  },
  { id: 'c2', domain: 'b.com', type: 0, dnsType: 'dp', encryption: 'ECC' },
  { id: 'c3', domain: 'old.com', type: 1, pem: '/home/nginxWebUI/cert/old.pem', key: '/home/nginxWebUI/cert/old.key' }
]


/** 配置上线（生成结果 / 线上文件） */
const mockMainConf = `# 由 nginxWebUI 生成
worker_processes auto;

events {
    worker_connections 1024;
}

http {
    include mime.types;
    default_type application/octet-stream;

    upstream app_upstream {
        server 10.0.0.11:8080 weight=1;
        server 10.0.0.12:8080 weight=1;
    }

    include conf.d/*.conf;
}
`

const mockSubConf = `server {
    listen 443 ssl http2;
    server_name a.com www.a.com;

    ssl_certificate     /home/nginxWebUI/cert/a.com.pem;
    ssl_certificate_key /home/nginxWebUI/cert/a.com.key;

    location / {
        proxy_pass http://127.0.0.1:8080;
    }
}
`


/** 配置备份 */
const bakRows: Record<string, unknown>[] = [
  {
    id: 'bak-3',
    time: '2026-10-22 21:40:12',
    content: 'worker_processes auto;\n\nevents {\n    worker_connections 1024;\n}\n\nhttp {\n    include mime.types;\n    server {\n        listen 443 ssl;\n        server_name a.com;\n    }\n    include conf.d/*.conf;\n}\n'
  },
  {
    id: 'bak-2',
    time: '2026-10-21 18:05:33',
    content: 'worker_processes auto;\n\nevents {\n    worker_connections 1024;\n}\n\nhttp {\n    include mime.types;\n    include conf.d/*.conf;\n}\n'
  },
  {
    id: 'bak-1',
    time: '2026-10-20 09:12:01',
    content: 'worker_processes 1;\n\nevents {\n    worker_connections 512;\n}\n\nhttp {\n    include mime.types;\n}\n'
  }
]

const dbBakRows: Record<string, unknown>[] = [
  { id: 'db-1', time: '2026-12-01 15:30:00', descr: '升级前备份', rowCount: 42 }
]

export const mockAdmin: Admin = { id: 'mock', name: 'admin', descr: 'Mock 管理员', type: 0 }

const sleep = (ms = 120) => new Promise((resolve) => setTimeout(resolve, ms))

let seq = 100
const nextId = () => `mock-${++seq}`

function kindOf(url: string): 'Basic' | 'Http' | 'Stream' {
  const match = url.match(/(?:get|insertOrUpdate|del)(Basic|Http|Stream)/)
  return (match?.[1] ?? 'Basic') as 'Basic' | 'Http' | 'Stream'
}

/** 通用增删改：/api/<store>/getList | insertOrUpdate | del */
function upsert(list: Record<string, unknown>[], data?: Record<string, unknown>): Record<string, unknown> {
  const row = { ...(data ?? {}) }
  if (!row.id) {
    row.id = nextId()
    list.push(row)
  } else {
    const index = list.findIndex((item) => item.id === row.id)
    if (index >= 0) list[index] = { ...list[index], ...row }
    else list.push(row)
  }
  return row
}

export async function mockRequest<T>(url: string, data?: Record<string, unknown>): Promise<T> {
  await sleep()

  // ---- 三组参数（/api/basic/*）----
  if (url.includes('/api/basic/get')) {
    return [...params[kindOf(url)]] as unknown as T
  }
  if (url.includes('/api/basic/insertOrUpdate')) {
    return upsert(params[kindOf(url)] as unknown as Record<string, unknown>[], data) as unknown as T
  }
  if (url.includes('/api/basic/del')) {
    const kind = kindOf(url)
    params[kind] = params[kind].filter((item) => item.id !== String(data?.id ?? ''))
    return null as unknown as T
  }

  // ---- 黑白名单 ----
  if (url.includes('/api/denyAllow/getList')) return [...stores.denyAllow] as unknown as T
  if (url.includes('/api/denyAllow/insertOrUpdate')) return upsert(stores.denyAllow, data) as unknown as T
  if (url.includes('/api/denyAllow/del')) {
    stores.denyAllow = stores.denyAllow.filter((r) => r.id !== String(data?.id ?? ''))
    return null as unknown as T
  }

  // ---- 用户名单 ----
  if (url.includes('/api/password/getList')) return [...stores.password] as unknown as T
  if (url.includes('/api/password/insertOrUpdate')) return upsert(stores.password, data) as unknown as T
  if (url.includes('/api/password/del')) {
    stores.password = stores.password.filter((r) => r.id !== String(data?.id ?? ''))
    return null as unknown as T
  }

  // ---- 静态站点 ----
  if (url.includes('/api/www/getBases')) {
    return [
      { key: 'data', label: '服务数据目录', dir: '/home/nginxWebUI/www' },
      { key: 'nginx', label: 'nginx html 目录', dir: '/usr/local/nginx/html' }
    ] as unknown as T
  }
  if (url.includes('/api/www/getList')) return [...stores.www] as unknown as T
  if (url.includes('/api/www/addOver')) return upsert(stores.www, data) as unknown as T
  if (url.includes('/api/www/getBackups')) {
    return [...(wwwBackups[String(data?.id ?? '')] ?? [])] as unknown as T
  }
  if (url.includes('/api/www/backup')) {
    const id = String(data?.id ?? '')
    const item = { name: `mock-${Date.now()}.zip`, time: Date.now(), size: 2048 }
    wwwBackups[id] = [item, ...(wwwBackups[id] ?? [])]
    return item as unknown as T
  }
  if (url.includes('/api/www/restore')) return null as unknown as T
  if (url.includes('/api/www/backupDel')) {
    const id = String(data?.id ?? '')
    wwwBackups[id] = (wwwBackups[id] ?? []).filter((item) => item.name !== String(data?.name ?? ''))
    return null as unknown as T
  }
  if (url.includes('/api/www/del')) {
    stores.www = stores.www.filter((r) => r.id !== String(data?.id ?? ''))
    return null as unknown as T
  }

  // ---- 正向代理 ----
  if (url.includes('/api/forward/getList')) return [...stores.forward] as unknown as T
  if (url.includes('/api/forward/getPage')) {
    const current = Number(data?.current ?? 1)
    const limit = Number(data?.limit ?? 10)
    const keywords = String(data?.keywords ?? '').trim().toLowerCase()
    const filtered = stores.forward.filter((row) => {
      if (!keywords) return true
      return [row.name, row.listen, row.resolver, row.descr].some((field) =>
        String(field ?? '').toLowerCase().includes(keywords)
      )
    })
    return {
      count: filtered.length,
      curr: current,
      limit,
      records: filtered.slice((current - 1) * limit, current * limit)
    } as unknown as T
  }
  if (url.includes('/adminPage/forward/detail')) {
    const row = stores.forward.find((item) => String(item.id) === String(data?.id ?? ''))
    return { ...(row ?? {}) } as unknown as T
  }
  if (url.includes('/api/forward/insertOrUpdate') || url.includes('/adminPage/forward/addOver')) {
    return upsert(stores.forward, data) as unknown as T
  }
  if (url.includes('/api/forward/del')) {
    stores.forward = stores.forward.filter((r) => r.id !== String(data?.id ?? ''))
    return null as unknown as T
  }
  if (url.includes('/adminPage/forward/setEnable')) {
    const row = stores.forward.find((item) => item.id === String(data?.id ?? ''))
    if (row) row.enable = String(data?.enable ?? '').toLowerCase() === 'true'
    return null as unknown as T
  }
  if (url.includes('/adminPage/forward/preview')) {
    const row = JSON.parse(String(data?.forwardJson ?? '{}')) as Record<string, unknown>
    const conf = [
      'server {',
      `  listen ${row.listen ?? '3128'};`,
      `  resolver ${row.resolver ?? '223.5.5.5 8.8.8.8'};`,
      '  resolver_timeout 10s;',
      '',
      '  location / {',
      '    proxy_pass http://$http_host$request_uri;',
      '    proxy_set_header Host $http_host;',
      '    proxy_http_version 1.1;',
      '    proxy_buffering off;',
      '  }',
      '}'
    ].join('\n')
    return { conf, files: [], decompose: false } as unknown as T
  }

  // ---- 上传（返回临时文件路径）----
  if (url.includes('/adminPage/main/upload')) {
    return `/tmp/nginxwebui-mock-${nextId()}.zip` as unknown as T
  }

  // ---- 备份恢复 ----
  if (url.includes('/adminPage/backup/nginx/getPage')) {
    const curr = Number(data?.curr ?? 1)
    const limit = Number(data?.limit ?? 10)
    const start = (curr - 1) * limit
    return {
      count: bakRows.length,
      curr,
      limit,
      records: bakRows.slice(start, start + limit).map((row) => ({
        id: row.id,
        time: row.time,
        descr: row.descr ?? '',
        fileCount: row.fileCount ?? 1
      }))
    } as unknown as T
  }
  if (url.includes('/adminPage/backup/nginx/create')) {
    bakRows.unshift({
      id: nextId(),
      time: '2026-12-01 16:00:00',
      descr: String(data?.descr ?? ''),
      fileCount: 1
    })
    return null as unknown as T
  }
  if (url.includes('/adminPage/backup/nginx/replace')) return null as unknown as T
  if (url.includes('/adminPage/backup/nginx/delAll')) {
    bakRows.length = 0
    return null as unknown as T
  }
  if (url.includes('/adminPage/backup/nginx/del')) {
    const index = bakRows.findIndex((row) => row.id === String(data?.id ?? ''))
    if (index >= 0) bakRows.splice(index, 1)
    return null as unknown as T
  }
  if (url.includes('/adminPage/backup/db/getPage')) {
    const curr = Number(data?.curr ?? 1)
    const limit = Number(data?.limit ?? 10)
    const start = (curr - 1) * limit
    return {
      count: dbBakRows.length,
      curr,
      limit,
      records: dbBakRows.slice(start, start + limit).map((row) => ({ ...row }))
    } as unknown as T
  }
  if (url.includes('/adminPage/backup/db/create')) {
    dbBakRows.unshift({
      id: nextId(),
      time: '2026-12-01 16:00:00',
      descr: String(data?.descr ?? ''),
      rowCount: 42
    })
    return null as unknown as T
  }
  if (url.includes('/adminPage/backup/db/replace')) return null as unknown as T
  if (url.includes('/adminPage/backup/db/delAll')) {
    dbBakRows.length = 0
    return null as unknown as T
  }
  if (url.includes('/adminPage/backup/db/del')) {
    const index = dbBakRows.findIndex((row) => row.id === String(data?.id ?? ''))
    if (index >= 0) dbBakRows.splice(index, 1)
    return null as unknown as T
  }

  // ---- 配置文件 ----
  if (url.includes('/adminPage/conf/getKey')) {
    const map: Record<string, string> = {
      nginxPath: '/home/nginxWebUI/nginx.conf',
      nginxExe: 'nginx',
      nginxDir: ''
    }
    return (map[String(data?.key ?? '')] ?? '') as unknown as T
  }
  if (url.includes('/adminPage/conf/scanDir')) {
    const dir = String(data?.nginxDir ?? '').replace(/\/+$/, '')
    return {
      nginxDir: dir,
      nginxExe: dir + '/nginx.exe',
      nginxPath: dir + '/conf/nginx.conf',
      message: ''
    } as unknown as T
  }
  if (url.includes('/adminPage/conf/loadConf') || url.includes('/adminPage/conf/loadOrg')) {
    return {
      conf: mockMainConf,
      fileList: [{ name: 'a.com.conf', conf: mockSubConf }]
    } as unknown as T
  }
  if (url.includes('/adminPage/conf/checkBase')) {
    return 'nginx: configuration file test is successful' as unknown as T
  }
  if (url.includes('/adminPage/conf/check')) {
    return '<span class="blue">$ nginx -t -c /home/nginxWebUI/temp/nginx.conf</span><br>nginx: configuration file test is successful' as unknown as T
  }
  if (url.includes('/adminPage/conf/replace')) return null as unknown as T
  if (url.includes('/adminPage/conf/runCmd')) {
    return "<span class='blue'>nginx</span><br>运行成功" as unknown as T
  }
  if (url.includes('/adminPage/conf/reload')) {
    return '<span class="blue">$ nginx -s reload</span><br>reload success' as unknown as T
  }
  if (url.includes('/adminPage/conf/saveCmd')) {
    return { nginxPath: data?.nginxPath, nginxExe: data?.nginxExe, nginxDir: data?.nginxDir } as unknown as T
  }
  if (url.includes('/adminPage/conf/decompose')) return null as unknown as T
  if (url.includes('/adminPage/conf/nginxStatus')) {
    return "nginx状态：<span class='green'>运行中</span>" as unknown as T
  }

  // ---- 证书 ----
  if (url.includes('/api/cert/getPage')) {
    const current = Number(data?.current ?? 1)
    const limit = Number(data?.limit ?? 10)
    const keywords = String(data?.keywords ?? '').trim().toLowerCase()
    const filtered = certs.filter((row) => !keywords || String(row.domain ?? '').toLowerCase().includes(keywords))
    return { count: filtered.length, curr: current, limit, records: filtered } as unknown as T
  }
  if (url.includes('/api/cert/addOver')) {
    const row: Record<string, unknown> = { ...(data ?? {}) }
    if (!row.id) row.id = nextId()
    const index = certs.findIndex((item) => item.id === row.id)
    if (index >= 0) certs[index] = { ...certs[index], ...row }
    else certs.push(row)
    return null as unknown as T
  }
  if (url.includes('/api/cert/del')) {
    const id = String(data?.id ?? '')
    const index = certs.findIndex((item) => item.id === id)
    if (index >= 0) certs.splice(index, 1)
    return null as unknown as T
  }
  if (url.includes('/api/cert/apply')) {
    await sleep(1500)
    const row = certs.find((item) => item.id === String(data?.id ?? ''))
    if (row) {
      row.makeTime = Date.now()
      row.endTime = Date.now() + 90 * 86400e3
      row.pem = `/home/nginxWebUI/cert/${String(row.domain)}.pem`
      row.key = `/home/nginxWebUI/cert/${String(row.domain)}.key`
    }
    return null as unknown as T
  }
  if (url.includes('/adminPage/cert/getTxtValue')) {
    return [{ domain: '_acme-challenge.a.com', type: 'CNAME', value: 'mock.acme-dns.io' }] as unknown as T
  }

  // ---- 管理员 ----
  if (url.includes('/adminPage/admin/getPage')) {
    const current = Number(data?.curr ?? 1)
    const limit = Number(data?.limit ?? 10)
    return { count: admins.length, curr: current, limit, records: admins } as unknown as T
  }
  if (url.includes('/adminPage/admin/addOver')) {
    const row: Record<string, unknown> = {
      id: (data?.id as string) || nextId(),
      name: String(data?.name ?? ''),
      descr: String(data?.descr ?? ''),
      type: Number(data?.type ?? 0)
    }
    const index = admins.findIndex((item) => item.id === row.id)
    if (index >= 0) admins[index] = { ...admins[index], ...row }
    else admins.push(row)
    return null as unknown as T
  }
  if (url.includes('/adminPage/admin/changePassword')) {
    // mock 不保存明文密码
    return null as unknown as T
  }
  if (url.includes('/adminPage/admin/detail')) {
    const admin = admins.find((item) => item.id === String(data?.id ?? '')) ?? {}
    return { admin: { ...admin }, groupIds: [] } as unknown as T
  }
  if (url.includes('/adminPage/admin/del')) {
    const id = String(data?.id ?? '')
    const index = admins.findIndex((item) => item.id === id)
    if (index >= 0) admins.splice(index, 1)
    return null as unknown as T
  }

  // ---- 概览 ----
  if (url.includes('/adminPage/monitor/load')) {
    return {
      cpuRatio: (18 + Math.random() * 20).toFixed(1),
      memRatio: (42 + Math.random() * 8).toFixed(1),
      usedMemory: '1.7',
      totalMemorySize: '4.0 GB',
      cpuCount: 8,
      threadCount: 26
    } as unknown as T
  }
  if (url.includes('/adminPage/monitor/summary')) {
    const now = Date.now()
    const day = 86400000
    const lastNginx = new Date(now - 2 * 3600e3)
    const lastDb = new Date(now - 10 * day)
    const stamp = (date: Date) => {
      const pad = (value: number) => String(value).padStart(2, '0')
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
    }
    return {
      load: {
        cpuRatio: (18 + Math.random() * 20).toFixed(1),
        memRatio: (42 + Math.random() * 8).toFixed(1),
        usedMemory: '1.7',
        totalMemorySize: '4.0 GB',
        cpuCount: 8,
        threadCount: 16
      },
      nginx: {
        running: true,
        pid: 14208,
        uptimeSeconds: 2 * 86400 + 6 * 3600,
        version: '1.24.0',
        workers: 4,
        configPath: 'D:/nginx-1.30.6/conf/nginx.conf'
      },
      disk: {
        dataBytes: 3435973836,
        logBytes: 195035136,
        freeBytes: 86000000000,
        totalBytes: 218000000000,
        usedPercent: 60.6
      },
      certs: { total: 6, expiring7: 1, expiring30: 1, expired: 1 },
      backups: {
        nginxLastTime: stamp(lastNginx),
        dbLastTime: stamp(lastDb),
        nginxCount: 12,
        dbCount: 4
      },
      assets: {
        reverseProxy: { total: 5, enabled: 4 },
        forwardProxy: { total: 2, enabled: 1 },
        layer4Proxy: { total: 0, enabled: 0 },
        upstream: { total: 2, enabled: 2, http: 2, stream: 0, nodes: 4 },
        www: { total: 2 },
        cert: { total: 6, autoRenew: 1 },
        template: { total: 2 },
        access: { total: 4, ipLists: 2, users: 2 }
      },
      alerts: [
        { level: 'danger', title: '1 张证书已过期', detail: '请前往证书管理处理', link: '/cert' },
        { level: 'warning', title: '1 张证书将在 7 天内到期', detail: '建议尽快续签', link: '/cert' },
        { level: 'warning', title: '数据库备份已超过 7 天', detail: `最近一次：${stamp(lastDb)}`, link: '/backup' }
      ]
    } as unknown as T
  }
  // ---- 日志 ----
  if (url.includes('/adminPage/log/getPage')) {
    const current = Number(data?.curr ?? 1)
    const limit = Number(data?.limit ?? 10)
    return { count: logs.length, curr: current, limit, records: logs } as unknown as T
  }
  if (url.includes('/adminPage/log/addOver')) {
    logs.push({ id: nextId(), path: String(data?.path ?? '') })
    return null as unknown as T
  }
  if (url.includes('/adminPage/log/del')) {
    const id = String(data?.id ?? '')
    const index = logs.findIndex((item) => item.id === id)
    if (index >= 0) logs.splice(index, 1)
    return null as unknown as T
  }
  if (url.includes('/adminPage/log/files')) {
    return {
      dir: '/usr/local/nginx/logs',
      files: [
        { name: 'access.log', size: 128 * 1024, mtime: Date.now(), kind: 'access', rotated: false },
        { name: 'error.log', size: 24 * 1024, mtime: Date.now(), kind: 'error', rotated: false },
        { name: 'access.log.1', size: 512 * 1024, mtime: Date.now() - 86400e3, kind: 'access', rotated: true }
      ]
    } as unknown as T
  }
  if (url.includes('/adminPage/log/tailPath')) {
    tailTick += 1
    const stamp = new Date().toTimeString().slice(0, 8)
    return `192.168.1.10 - - [${stamp}] "GET /api/health HTTP/1.1" 200 12 "-" "curl/8.0"${tailTick}\n` as unknown as T
  }
  if (url.includes('/adminPage/log/history')) {
    const lines = Array.from({ length: 20 }, (_, index) =>
      `${String(index + 1).padStart(7, ' ')}  192.168.1.10 - - [26/Oct/2026:12:${String(index).padStart(2, '0')}:00 +0800] "GET /api/test HTTP/1.1" 200 12`
    )
    return {
      file: String(data?.path ?? 'access.log'),
      size: 128 * 1024,
      mtime: Date.now(),
      totalLines: 20,
      count: 20,
      records: lines.map((text, index) => ({ line: index + 1, text: text.replace(/^\s*\d+\s+/, '') }))
    } as unknown as T
  }
  if (url.includes('/adminPage/log/tailCmd')) {
    tailTick += 1
    const stamp = new Date().toTimeString().slice(0, 8)
    return `192.168.1.10 - - [${stamp}] "GET /api/health HTTP/1.1" 200 12 "-" "curl/8.0"${tailTick}\n` as unknown as T
  }

  // ---- 参数模板 ----
  if (url.includes('/adminPage/template/getTemplate')) return [...templates] as unknown as T
  if (url.includes('/adminPage/template/detail')) {
    const id = String(data?.id ?? '')
    const template = templates.find((item) => item.id === id)
    const paramList = templateParams[id] ?? []
    return { template: { ...template }, count: paramList.length, paramList: [...paramList] } as unknown as T
  }
  if (url.includes('/adminPage/template/addOver')) {
    const row: Record<string, unknown> = {
      id: (data?.id as string) || nextId(),
      name: String(data?.name ?? ''),
      def: String(data?.def ?? '')
    }
    const index = templates.findIndex((item) => item.id === row.id)
    if (index >= 0) templates[index] = row
    else templates.push(row)
    templateParams[String(row.id)] = JSON.parse(String(data?.paramJson ?? '[]'))
    return null as unknown as T
  }
  if (url.includes('/adminPage/template/del')) {
    const id = String(data?.id ?? '')
    const index = templates.findIndex((item) => item.id === id)
    if (index >= 0) templates.splice(index, 1)
    delete templateParams[id]
    return null as unknown as T
  }

  // ---- 负载均衡 ----
  if (url.includes('/api/upstream/getPage')) {
    const current = Number(data?.current ?? 1)
    const limit = Number(data?.limit ?? 10)
    const keywords = String(data?.keywords ?? '').trim().toLowerCase()
    const proxyTypes = String(data?.proxyType ?? '')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    const filtered = upstreams.filter((row) => {
      if (proxyTypes.length && !proxyTypes.includes(String(row.proxyType ?? 0))) return false
      if (!keywords) return true
      return [row.name, row.descr].some((field) => String(field ?? '').toLowerCase().includes(keywords))
    })
    return {
      count: filtered.length,
      curr: current,
      limit,
      records: filtered.slice((current - 1) * limit, current * limit)
    } as unknown as T
  }
  if (url.includes('/adminPage/upstream/detail')) {
    const id = String(data?.id ?? '')
    const upstream = upstreams.find((item) => item.id === id)
    return {
      upstream,
      upstreamServerList: upstreamServers[id] ?? [],
      paramJson: JSON.stringify(upstreamParams[id] ?? [])
    } as unknown as T
  }
  if (url.includes('/adminPage/upstream/preview')) {
    const upstream = JSON.parse(String(data?.upstreamJson ?? '{}')) as Record<string, unknown>
    const servers = JSON.parse(String(data?.upstreamServerJson ?? '[]')) as Record<string, unknown>[]
    const params = JSON.parse(String(data?.upstreamParamJson ?? '[]')) as Record<string, unknown>[]
    const tcp = Number(upstream.proxyType ?? 0) === 1
    const name = String(upstream.name ?? '').trim() || 'upstream_name'
    const lines = [`upstream ${name} {`]
    if (String(upstream.descr ?? '').trim()) lines.push(`    # ${String(upstream.descr).trim()}`)
    const tactics = tcp ? '' : String(upstream.tactics ?? '').trim()
    if (tactics) lines.push(`    ${tactics};`)
    const valid = params.filter((p) => String(p.name ?? '').trim())
    const paramLine = (p: Record<string, unknown>) =>
      `    ${String(p.name ?? '').trim()} ${String(p.value ?? '').trim()};`
    if (!tcp) valid.filter((p) => Number(p.position) === 1).forEach((p) => lines.push(paramLine(p)))
    for (const node of servers) {
      const enabled = node.enable !== 0 && node.enable !== false && String(node.enable) !== '0' && String(node.enable) !== 'false'
      const server = String(node.server ?? '').trim()
      const port = String(node.port ?? '').trim()
      if (!enabled || !server || !port) continue
      const host = server.includes(':') ? `[${server}]` : server
      let line = `    server ${host}:${port}`
      if (String(node.weight ?? '').trim()) line += ` weight=${String(node.weight).trim()}`
      if (String(node.failTimeout ?? '').trim()) line += ` fail_timeout=${String(node.failTimeout).trim()}s`
      if (String(node.maxFails ?? '').trim()) line += ` max_fails=${String(node.maxFails).trim()}`
      if (String(node.maxConns ?? '').trim()) line += ` max_conns=${String(node.maxConns).trim()}`
      if (node.status && node.status !== 'none') line += ` ${node.status}`
      if (String(node.param ?? '').trim()) line += ` ${String(node.param).trim()}`
      lines.push(`${line};`)
    }
    if (!tcp) valid.filter((p) => Number(p.position) !== 1).forEach((p) => lines.push(paramLine(p)))
    else valid.forEach((p) => lines.push(paramLine(p)))
    lines.push('}')
    const conf = lines.join('\n')
    return { conf, fileName: 'nginx.conf', files: [], include: null, main: conf, decompose: false } as unknown as T
  }
  if (url.includes('/adminPage/upstream/addOver')) {
    const upstream = JSON.parse(String(data?.upstreamJson ?? '{}')) as Record<string, unknown>
    const servers = JSON.parse(String(data?.upstreamServerJson ?? '[]')) as Record<string, unknown>[]
    const params = JSON.parse(String(data?.upstreamParamJson ?? '[]')) as Record<string, unknown>[]
    if (!upstream.id) upstream.id = nextId()
    if (upstream.proxyType === undefined) upstream.proxyType = 0
    const index = upstreams.findIndex((item) => item.id === upstream.id)
    if (index >= 0) upstreams[index] = { ...upstreams[index], ...upstream }
    else upstreams.push(upstream)
    upstreamServers[String(upstream.id)] = servers
    upstreamParams[String(upstream.id)] = params
    return null as unknown as T
  }
  if (url.includes('/api/upstream/delete')) {
    const id = String(data?.id ?? '')
    const index = upstreams.findIndex((item) => item.id === id)
    if (index >= 0) upstreams.splice(index, 1)
    delete upstreamServers[id]
    delete upstreamParams[id]
    return null as unknown as T
  }

  // ---- 反向代理分页 ----
  if (url.includes('/api/server/getPage')) {
    const current = Number(data?.current ?? 1)
    const limit = Number(data?.limit ?? 10)
    const keywords = String(data?.keywords ?? '').trim().toLowerCase()
    const enable = String(data?.enable ?? 'all')
    const proxyTypes = String(data?.proxyType ?? '')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)

    const filtered = servers.filter((row) => {
      if (proxyTypes.length && !proxyTypes.includes(String(row.proxyType ?? 0))) return false
      if (enable === '1' && !row.enable) return false
      if (enable === '0' && row.enable) return false
      if (!keywords) return true
      return [row.serverName, row.descr, row.listen]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(keywords))
    })

    const records = filtered.slice((current - 1) * limit, current * limit).map((row) => {
      if (Number(row.proxyType ?? 0) === 0) return row
      const target = upstreams.find(
        (item) =>
          String(item.id) ===
          String((row as unknown as Record<string, unknown>).proxyUpstreamId ?? '')
      )
      return {
        ...row,
        targetItems: [
          {
            path: 'TCP/UDP',
            target: String(target?.name ?? '未选择'),
            type: Number(row.proxyType ?? 0)
          }
        ]
      }
    })
    const page: PageResult<ServerRow> = {
      count: filtered.length,
      curr: current,
      limit,
      records
    }
    return page as unknown as T
  }

  // ---- 反向代理增删改 ----
  if (url.includes('/adminPage/server/preview')) {
    const server = JSON.parse(String(data?.serverJson ?? '{}')) as {
      serverName?: string
      listen?: string
      proxyType?: number
      proxyUpstreamId?: string
      proxyProtocol?: number
    }
    if (Number(server.proxyType ?? 0) !== 0) {
      const upstream = upstreams.find(
        (item) => String(item.id) === String(server.proxyUpstreamId ?? '')
      )
      const listen = `${server.listen || '9000'}${Number(server.proxyType) === 2 ? ' udp' : ''}${Number(server.proxyProtocol ?? 0) === 1 ? ' proxy_protocol' : ''}`
      const conf = [
        'server {',
        `  listen ${listen};`,
        `  proxy_pass ${String(upstream?.name ?? 'tcp_backend')};`,
        '}'
      ].join('\n')
      return {
        fileName: 'nginx.conf',
        conf,
        files: [],
        include: null,
        main: conf,
        decompose: false
      } as unknown as T
    }
    const locations = JSON.parse(String(data?.locationJson ?? '[]')) as { path?: string; value?: string }[]
    const lines = [
      'server {',
      `  server_name ${server.serverName || 'example.com'};`,
      `  listen ${server.listen || '80'};`,
      ...locations.map((loc) => `  location ${loc.path || '/'} {\n    proxy_pass ${loc.value || 'http://127.0.0.1:8080/'};\n  }`),
      '}'
    ]
    return {
      fileName: 'nginx.conf',
      conf: lines.join('\n'),
      files: [],
      include: null,
      main: lines.join('\n'),
      decompose: false
    } as unknown as T
  }
  if (url.includes('/adminPage/server/detail')) {
    const row = servers.find((item) => String(item.id) === String(data?.id ?? '')) ?? servers[0]
    return {
      server: { ...row },
      locationList: [
        {
          id: 'loc-1',
          serverId: String(row?.id ?? ''),
          path: '/',
          type: 0,
          value: 'http://127.0.0.1:8080/'
        }
      ],
      paramJson: '[]'
    } as unknown as T
  }
  if (url.includes('/adminPage/server/addOver')) {
    const server = JSON.parse(String(data?.serverJson ?? '{}')) as ServerRow
    const index = servers.findIndex((item) => String(item.id) === String(server.id))
    if (index >= 0) {
      servers[index] = { ...servers[index], ...server }
    } else {
      servers.unshift({
        ...server,
        id: nextId(),
        updateTime: Date.now()
      } as ServerRow)
    }
    return null as unknown as T
  }
  if (url.includes('/adminPage/server/testPort')) {
    return { checked: ['443', '80'], occupied: [], ignored: 0 } as unknown as T
  }
  if (url.includes('/adminPage/server/importServer')) {
    return '导入成功' as unknown as T
  }
  if (url.includes('/adminPage/server/setEnable')) {
    const row = servers.find((item) => String(item.id) === String(data?.id ?? ''))
    if (row) row.enable = String(data?.enable) === 'true'
    return null as unknown as T
  }
  if (url.includes('/adminPage/server/batchCert')) {
    const ids = String(data?.ids ?? '')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    const cert = certs.find((item) => String(item.id) === String(data?.certId ?? ''))
    const pem = String(cert?.pem ?? '')
    const key = String(cert?.key ?? '')
    let updated = 0
    let skipped = 0
    for (const id of ids) {
      const row = servers.find((item) => String(item.id) === id)
      if (row && Number(row.proxyType ?? 0) === 0 && Number(row.ssl ?? 0) === 1 && pem && key) {
        row.pem = pem
        row.key = key
        row.updateTime = Date.now()
        updated += 1
      } else {
        skipped += 1
      }
    }
    return { updated, skipped } as unknown as T
  }
  if (url.includes('/adminPage/server/del')) {
    const index = servers.findIndex((item) => String(item.id) === String(data?.id ?? ''))
    if (index >= 0) servers.splice(index, 1)
    return null as unknown as T
  }

  // ---- 登录相关 ----
  if (url.includes('/adminPage/login/whoAmI')) return mockAdmin as unknown as T
  if (url.includes('/adminPage/login/getAdminCount')) return 1 as unknown as T
  if (url.includes('/adminPage/login/addAdmin')) return mockAdmin as unknown as T
  if (url.includes('/adminPage/login/login')) return mockAdmin as unknown as T
  if (url.includes('/adminPage/login/loginOut')) return null as unknown as T

  // 其余端点：返回成功空对象，避免页面报错
  return {} as T
}
