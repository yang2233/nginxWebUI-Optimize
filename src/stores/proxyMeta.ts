import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { Row } from '@/components/ProTable.vue'
import { denyAllowApi, passwordApi, wwwApi } from '@/api/crud'
import { fetchCertPage, type CertRow } from '@/api/cert'
import {
  fetchTemplateDefaults,
  listTemplates,
  type TemplateDefault,
  type TemplateRow
} from '@/api/template'
import { fetchUpstreamPage, type UpstreamRow } from '@/api/upstream'

export interface WwwOption {
  id?: string
  dir: string
  descr?: string
}

const TTL_MS = 15000

/**
 * 代理页共用的元数据缓存：模板、名单、站点、证书、上游组。
 * 多个页面共享同一份数据，页面激活或 TTL 过期后按需刷新，避免每次打开弹窗重复拉取。
 */
export const useProxyMetaStore = defineStore('proxy-meta', () => {
  const templates = ref<TemplateRow[]>([])
  const denyLists = ref<Row[]>([])
  const passwordLists = ref<Row[]>([])
  const wwwSites = ref<WwwOption[]>([])
  const certs = ref<CertRow[]>([])
  const serverDefaults = ref<TemplateDefault[]>([])
  const locationDefaults = ref<TemplateDefault[]>([])
  const httpUpstreams = ref<UpstreamRow[]>([])
  const streamUpstreams = ref<UpstreamRow[]>([])

  let listsLoadedAt = 0
  let listsLoading: Promise<void> | null = null
  let serverMetaLoadedAt = 0
  let serverMetaLoading: Promise<void> | null = null
  let httpUpstreamsLoadedAt = 0
  let httpUpstreamsLoading: Promise<void> | null = null
  let streamUpstreamsLoadedAt = 0
  let streamUpstreamsLoading: Promise<void> | null = null

  async function ensureLists(force = false): Promise<void> {
    if (!force && Date.now() - listsLoadedAt < TTL_MS) return
    if (listsLoading) return listsLoading
    listsLoading = (async () => {
      const [deny, password, templateList] = await Promise.all([
        denyAllowApi.list().catch(() => []),
        passwordApi.list().catch(() => []),
        listTemplates().catch(() => [])
      ])
      denyLists.value = deny ?? []
      passwordLists.value = password ?? []
      templates.value = templateList as unknown as TemplateRow[]
      listsLoadedAt = Date.now()
    })()
    try {
      await listsLoading
    } finally {
      listsLoading = null
    }
  }

  async function ensureServerMeta(force = false): Promise<void> {
    if (!force && Date.now() - serverMetaLoadedAt < TTL_MS) return
    if (serverMetaLoading) return serverMetaLoading
    serverMetaLoading = (async () => {
      const [sites, certPage, defaults] = await Promise.all([
        wwwApi.list().catch(() => []),
        fetchCertPage({ current: 1, limit: 1000 }).catch(() => null),
        fetchTemplateDefaults().catch(() => null)
      ])
      wwwSites.value = (sites ?? [])
        .map((item) => ({
          id: String(item.id ?? ''),
          dir: String(item.dir ?? ''),
          descr: String(item.descr ?? '')
        }))
        .filter((item) => item.dir)
      certs.value = (certPage?.records ?? []) as unknown as CertRow[]
      serverDefaults.value = defaults?.server ?? []
      locationDefaults.value = defaults?.location ?? []
      serverMetaLoadedAt = Date.now()
    })()
    try {
      await serverMetaLoading
    } finally {
      serverMetaLoading = null
    }
  }

  async function ensureUpstreams(kind: 'http' | 'stream', force = false): Promise<void> {
    const isStream = kind === 'stream'
    if (!force && Date.now() - (isStream ? streamUpstreamsLoadedAt : httpUpstreamsLoadedAt) < TTL_MS) {
      return
    }
    const inFlight = isStream ? streamUpstreamsLoading : httpUpstreamsLoading
    if (inFlight) return inFlight
    const task = (async () => {
      const result = await fetchUpstreamPage({
        current: 1,
        limit: 200,
        proxyType: isStream ? 1 : 0
      }).catch(() => null)
      const records = (result?.records ?? []) as unknown as UpstreamRow[]
      if (isStream) {
        streamUpstreams.value = records
        streamUpstreamsLoadedAt = Date.now()
      } else {
        httpUpstreams.value = records
        httpUpstreamsLoadedAt = Date.now()
      }
    })()
    if (isStream) streamUpstreamsLoading = task
    else httpUpstreamsLoading = task
    try {
      await task
    } finally {
      if (isStream) streamUpstreamsLoading = null
      else httpUpstreamsLoading = null
    }
  }

  return {
    templates,
    denyLists,
    passwordLists,
    wwwSites,
    certs,
    serverDefaults,
    locationDefaults,
    httpUpstreams,
    streamUpstreams,
    ensureLists,
    ensureServerMeta,
    ensureUpstreams
  }
})
