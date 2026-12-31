<template>
  <div class="page monitor-page">
    <div
      v-if="!pageLoaded"
      v-loading="true"
      class="panel monitor-loading"
      element-loading-text="正在加载系统概览…"
    />

    <div v-show="pageLoaded" class="monitor-content">
    <section class="resource-strip" aria-label="实时资源">
      <div class="res-cell">
        <div class="res-head">
          <span class="res-label">CPU 使用率</span>
        </div>
        <div class="res-value">
          <span>{{ cpuText }}</span><span class="res-unit">%</span>
        </div>
        <div class="res-track">
          <span
            class="res-fill"
            :class="progressTone(cpuValue)"
            :style="{ width: `${cpuBarWidth}%` }"
          />
        </div>
      </div>
      <div class="res-cell">
        <div class="res-head">
          <span class="res-label">内存占用</span>
        </div>
        <div class="res-value">
          <span>{{ memoryText.value }}</span>
          <span v-if="memoryText.unit" class="res-unit">{{ memoryText.unit }}</span>
        </div>
        <div class="res-track">
          <span
            class="res-fill"
            :class="progressTone(memoryValue)"
            :style="{ width: `${memoryBarWidth}%` }"
          />
        </div>
      </div>
      <div class="res-cell">
        <div class="res-head">
          <span class="res-label">CPU 核心数</span>
        </div>
        <div class="res-value">
          <span>{{ load.cpuCount ?? '—' }}</span><span class="res-unit">核</span>
        </div>
        <div class="tick-row" aria-hidden="true">
          <span v-for="index in tickCount(load.cpuCount)" :key="`core-${index}`" class="tick is-on" />
        </div>
      </div>
      <div class="res-cell">
        <div class="res-head">
          <span class="res-label">线程数</span>
        </div>
        <div class="res-value">
          <span>{{ load.threadCount ?? '—' }}</span><span class="res-unit">线程</span>
        </div>
        <div class="tick-row" aria-hidden="true">
          <span v-for="index in tickCount(load.threadCount)" :key="`thread-${index}`" class="tick is-on" />
        </div>
      </div>
    </section>

    <section class="panel asset-panel" aria-labelledby="assetsTitle">
      <header class="panel-head asset-head">
        <h2 id="assetsTitle">资产统计</h2>
      </header>
      <div class="asset-grid">
        <RouterLink
          v-for="card in assetCards"
          :key="card.key"
          :to="card.link"
          class="asset-card"
          :class="`tone-${card.tone}`"
          :aria-label="`${card.name}：${card.count} ${card.unit}，${card.meta}，前往查看`"
        >
          <span class="asset-icon" aria-hidden="true">
            <MenuIcon :name="card.icon" />
          </span>
          <span class="asset-body">
            <span class="asset-title-row">
              <span class="asset-name">{{ card.name }}</span>
              <span class="asset-count">
                <b>{{ card.count }}</b><small>{{ card.unit }}</small>
              </span>
            </span>
            <span class="asset-meta">{{ card.meta }}</span>
          </span>
        </RouterLink>
      </div>
    </section>

    <section class="status-grid" aria-label="运行状态">
      <article class="status-card">
        <header class="card-head">
          <h2>Nginx 状态</h2>
          <span class="status" :class="nginxRunning ? 'ok' : 'danger'">
            <span class="dot" :class="nginxRunning ? 'ok' : 'danger'" aria-hidden="true" />
            {{ nginxRunning ? '运行中' : '未运行' }}
          </span>
        </header>
        <div class="card-main">
          <div class="big-value">{{ nginxUptimeText }}</div>
          <div class="big-label">{{ nginxRunning ? '运行时长' : '当前未运行' }}</div>
        </div>
        <dl class="kv-list">
          <div><dt>PID</dt><dd>{{ nginx.pid ?? '—' }}</dd></div>
          <div><dt>版本</dt><dd>{{ nginx.version || '—' }}</dd></div>
          <div><dt>Worker</dt><dd>{{ nginx.workers ?? '—' }}</dd></div>
        </dl>
      </article>

      <article class="status-card">
        <header class="card-head">
          <h2>磁盘空间</h2>
          <span class="status" :class="diskStatus.tone">
            <span class="dot" :class="diskStatus.tone" aria-hidden="true" />
            {{ diskStatus.label }}
          </span>
        </header>
        <div class="card-main">
          <div class="big-value">{{ diskAvailableText }}</div>
          <div class="big-label">已用 {{ diskUsedText }}</div>
        </div>
        <div class="disk-bar" aria-hidden="true">
          <span
            :class="diskStatus.tone"
            :style="{ width: `${Math.min(100, Math.max(0, diskUsedPercent))}%` }"
          />
        </div>
        <dl class="kv-list">
          <div><dt>数据目录</dt><dd>{{ formatBytes(disk.dataBytes) }}</dd></div>
          <div><dt>日志目录</dt><dd>{{ formatBytes(disk.logBytes) }}</dd></div>
        </dl>
      </article>

      <article class="status-card">
        <header class="card-head">
          <h2>证书到期</h2>
          <span class="status" :class="certStatus.tone">
            <span class="dot" :class="certStatus.tone" aria-hidden="true" />
            {{ certStatus.label }}
          </span>
        </header>
        <div class="card-main">
          <div class="big-value">{{ certs.total ?? 0 }} <small>张证书</small></div>
        </div>
        <div class="segment-bar" aria-hidden="true">
          <span class="seg-normal" :style="{ width: segmentWidth(certNormal) }" />
          <span class="seg-30" :style="{ width: segmentWidth(certs.expiring30) }" />
          <span class="seg-7" :style="{ width: segmentWidth(certs.expiring7) }" />
          <span class="seg-expired" :style="{ width: segmentWidth(certs.expired) }" />
        </div>
        <div class="cert-legend">
          <span><i class="dot" style="background: #6fa3b0" aria-hidden="true" />正常<b>{{ certNormal }}</b></span>
          <span><i class="dot" style="background: #c8a04a" aria-hidden="true" />30 天内<b>{{ certs.expiring30 ?? 0 }}</b></span>
          <span><i class="dot" style="background: #d97706" aria-hidden="true" />7 天内<b>{{ certs.expiring7 ?? 0 }}</b></span>
          <span><i class="dot" style="background: #c0392b" aria-hidden="true" />已过期<b>{{ certs.expired ?? 0 }}</b></span>
        </div>
      </article>

      <article class="status-card">
        <header class="card-head">
          <h2>备份状态</h2>
          <span class="status" :class="backupStatus.tone">
            <span class="dot" :class="backupStatus.tone" aria-hidden="true" />
            {{ backupStatus.label }}
          </span>
        </header>
        <div class="card-main">
          <div class="big-value" :class="{ 'is-warn': backupStatus.tone === 'warning' }">
            {{ backupAgeText }}
          </div>
          <div class="big-label">最近一次数据库备份</div>
        </div>
        <dl class="kv-list">
          <div><dt>线上配置</dt><dd>{{ backupLine(backups.nginxLastTime, backups.nginxCount) }}</dd></div>
          <div><dt>数据库</dt><dd>{{ backupLine(backups.dbLastTime, backups.dbCount) }}</dd></div>
        </dl>
      </article>
    </section>

    <div class="lower-grid">
      <section class="panel" aria-labelledby="trendTitle">
        <header class="panel-head">
          <div>
            <h2 id="trendTitle">CPU 与内存趋势</h2>
            <p id="trendDesc">最近 5 分钟</p>
          </div>
          <div class="chart-legend" aria-label="图例">
            <span class="legend-item">
              <span class="line-sample" aria-hidden="true" />CPU <b>{{ cpuText }}%</b>
            </span>
            <span class="legend-item">
              <span class="line-sample mem" aria-hidden="true" />内存 <b>{{ memoryRatioText }}%</b>
            </span>
          </div>
        </header>
        <div
          ref="chartWrap"
          class="chart-wrap"
          @pointermove="onChartMove"
          @pointerleave="hoverSlot = null"
        >
          <svg
            :viewBox="`0 0 ${chart.width} ${chart.height}`"
            :height="chart.height"
            role="img"
            aria-labelledby="trendTitle trendDesc"
          >
            <g v-for="line in chart.gridLines" :key="`grid-${line.value}`">
              <line
                :x1="chart.pad.left"
                :y1="line.y"
                :x2="chart.width - chart.pad.right"
                :y2="line.y"
                stroke="#e8eef4"
                stroke-width="1"
              />
              <text
                :x="chart.pad.left - 8"
                :y="line.y + 3.5"
                text-anchor="end"
                fill="#6b7d8f"
                font-size="10.5"
              >
                {{ line.value }}%
              </text>
            </g>
            <path v-if="chart.areaPath" :d="chart.areaPath" fill="rgba(14, 116, 144, 0.09)" />
            <path
              v-if="chart.cpuPath"
              :d="chart.cpuPath"
              fill="none"
              stroke="#0e7490"
              stroke-width="2.2"
              stroke-linejoin="round"
              stroke-linecap="round"
            />
            <path
              v-if="chart.memPath"
              :d="chart.memPath"
              fill="none"
              stroke="#64748b"
              stroke-width="1.7"
              stroke-dasharray="5 5"
              stroke-linejoin="round"
              stroke-linecap="round"
            />
            <template v-if="chart.lastPoint">
              <circle
                :cx="chart.lastPoint.x"
                :cy="chart.lastPoint.cpuY"
                r="3.2"
                fill="#fff"
                stroke="#0e7490"
                stroke-width="2"
              />
              <circle
                :cx="chart.lastPoint.x"
                :cy="chart.lastPoint.memY"
                r="2.8"
                fill="#fff"
                stroke="#64748b"
                stroke-width="1.7"
              />
            </template>
            <template v-if="hoverPoint">
              <line
                :x1="hoverPoint.x"
                :y1="chart.pad.top"
                :x2="hoverPoint.x"
                :y2="chart.pad.top + chart.plotHeight"
                stroke="#9fb2c3"
                stroke-width="1"
                stroke-dasharray="3 3"
              />
              <circle :cx="hoverPoint.x" :cy="hoverPoint.cpuY" r="3" fill="#0e7490" />
              <circle :cx="hoverPoint.x" :cy="hoverPoint.memY" r="2.6" fill="#64748b" />
            </template>
            <g>
              <text
                v-for="label in chart.xLabels"
                :key="`x-${label.slot}`"
                :x="label.x"
                :y="chart.height - 6"
                :text-anchor="label.anchor"
                fill="#6b7d8f"
                font-size="10.5"
              >
                {{ label.text }}
              </text>
            </g>
          </svg>
          <div v-if="hoverPoint" class="chart-tip" :style="chartTipStyle">
            <div>{{ formatClock(hoverPoint.at) }}</div>
            <div>CPU <b>{{ hoverPoint.cpu.toFixed(1) }}%</b></div>
            <div>内存 <b>{{ hoverPoint.mem.toFixed(1) }}%</b></div>
          </div>
        </div>
        <span id="trendSummary" class="sr-only">{{ trendSummary }}</span>
      </section>

      <aside class="panel" aria-labelledby="alertsTitle">
        <header class="panel-head">
          <div>
            <h2 id="alertsTitle">待处理事项</h2>
          </div>
          <span class="count-badge" :aria-label="`${alerts.length} 项待处理`">{{ alerts.length }}</span>
        </header>
        <ul v-if="alerts.length" class="alert-list">
          <li
            v-for="(alert, index) in alerts"
            :key="`${alert.title}-${index}`"
            class="alert-item"
            :class="`is-${alert.level}`"
          >
            <span class="alert-mark" aria-hidden="true" />
            <div class="alert-body">
              <div class="alert-title">{{ alert.title }}</div>
              <div v-if="alert.detail" class="alert-detail">{{ alert.detail }}</div>
            </div>
            <a
              v-if="alert.link"
              class="alert-link"
              href="#"
              @click.prevent="go(alert.link)"
            >
              前往处理
            </a>
          </li>
        </ul>
        <div v-else class="alerts-empty">当前没有需要处理的事项</div>
      </aside>
    </div>
    </div>

    <div v-if="hasError" class="monitor-error" role="alert">{{ errorText }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import MenuIcon from '@/components/MenuIcon.vue'
import {
  fetchMonitorLoad,
  fetchMonitorSummary,
  type MonitorLoad,
  type MonitorAssets,
  type MonitorSummary
} from '@/api/system'
import { useNginxStatusStore } from '@/stores/nginx'
import { formatClock, toNumber } from '@/utils/format'

interface TrendSample {
  cpu: number
  mem: number
  at: number
}

interface AssetCard {
  key: string
  name: string
  icon: string
  tone: string
  count: number
  unit: string
  meta: string
  link: string
}

const FAST_INTERVAL_MS = 3000
const SUMMARY_INTERVAL_MS = 15000
const MAX_POINTS = 100
const CHART_PAD = { top: 10, right: 12, bottom: 24, left: 34 }
const NUMBER_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']

const EMPTY_ASSETS: MonitorAssets = {
  reverseProxy: { total: 0, enabled: 0 },
  forwardProxy: { total: 0, enabled: 0 },
  layer4Proxy: { total: 0, enabled: 0 },
  upstream: { total: 0, enabled: 0, http: 0, stream: 0, nodes: 0 },
  www: { total: 0 },
  cert: { total: 0, autoRenew: 0 },
  template: { total: 0 },
  access: { total: 0, ipLists: 0, users: 0 }
}

const router = useRouter()
const nginxStore = useNginxStatusStore()

const load = ref<MonitorLoad>({})
const summary = ref<MonitorSummary>({})
const loadError = ref('')
const summaryError = ref('')
const loaded = ref(false)
const summaryLoaded = ref(false)
const updatedAt = ref(0)
const samples = ref<TrendSample[]>([])
const chartWrap = ref<HTMLElement>()
const chartWidth = ref(760)
const hoverSlot = ref<number | null>(null)

let loadTicking = false
let summaryTicking = false
let loadTimer: number | undefined
let summaryTimer: number | undefined
let activatedOnce = false
let chartObserver: ResizeObserver | undefined

const pageLoaded = computed(() => loaded.value && summaryLoaded.value)
const hasError = computed(() => Boolean(loadError.value || summaryError.value))
const errorText = computed(() => loadError.value || summaryError.value)
const nginx = computed(() => summary.value.nginx ?? {})
const disk = computed(() => summary.value.disk ?? {})
const certs = computed(() => summary.value.certs ?? {})
const backups = computed(() => summary.value.backups ?? {})
const assets = computed(() => summary.value.assets ?? EMPTY_ASSETS)
const alerts = computed(() => summary.value.alerts ?? [])

const assetCards = computed<AssetCard[]>(() => {
  const a = assets.value
  const pairMeta = (stat: { total: number; enabled: number }) =>
    stat.total ? `已启用 ${stat.enabled} / 共 ${stat.total}` : '尚未配置'
  return [
    {
      key: 'reverse-proxy',
      name: '反向代理',
      icon: 'route',
      tone: 'reverse',
      count: a.reverseProxy.total,
      unit: '个',
      meta: pairMeta(a.reverseProxy),
      link: '/proxy/server'
    },
    {
      key: 'forward-proxy',
      name: '正向代理',
      icon: 'forward',
      tone: 'forward',
      count: a.forwardProxy.total,
      unit: '个',
      meta: pairMeta(a.forwardProxy),
      link: '/proxy/forward'
    },
    {
      key: 'layer4-proxy',
      name: '四层代理',
      icon: 'layer4',
      tone: 'layer4',
      count: a.layer4Proxy.total,
      unit: '个',
      meta: pairMeta(a.layer4Proxy),
      link: '/proxy/tcp'
    },
    {
      key: 'upstream',
      name: '负载均衡',
      icon: 'balance',
      tone: 'upstream',
      count: a.upstream.total,
      unit: '组',
      meta: a.upstream.total
        ? `已启用 ${a.upstream.enabled} / 共 ${a.upstream.total} · HTTP ${a.upstream.http} · 四层 ${a.upstream.stream} · 节点 ${a.upstream.nodes}`
        : '尚未配置',
      link: '/upstream'
    },
    {
      key: 'www',
      name: '静态站点',
      icon: 'site',
      tone: 'www',
      count: a.www.total,
      unit: '个',
      meta: a.www.total ? '站点包与静态目录' : '尚未接入站点',
      link: '/www'
    },
    {
      key: 'cert',
      name: '证书',
      icon: 'certificate',
      tone: 'cert',
      count: a.cert.total,
      unit: '张',
      meta: a.cert.total ? `自动续签 ${a.cert.autoRenew} 张` : '尚未添加证书',
      link: '/cert'
    },
    {
      key: 'template',
      name: '参数模板',
      icon: 'template',
      tone: 'template',
      count: a.template.total,
      unit: '个',
      meta: a.template.total ? '可复用参数配置' : '尚未创建模板',
      link: '/template'
    },
    {
      key: 'access',
      name: '访问控制',
      icon: 'shield',
      tone: 'access',
      count: a.access.total,
      unit: '项',
      meta: a.access.total
        ? `IP 名单 ${a.access.ipLists} · 用户名单 ${a.access.users}`
        : '尚未添加名单',
      link: '/access'
    }
  ]
})

const nginxRunning = computed(() =>
  nginxStore.known ? nginxStore.running : Boolean(summary.value.nginx?.running)
)

const cpuValue = computed(() => toNumber(load.value.cpuRatio))
const memoryValue = computed(() => toNumber(load.value.memRatio))
const cpuText = computed(() => (load.value.cpuRatio ? cpuValue.value.toFixed(1) : '—'))
const memoryRatioText = computed(() => (load.value.memRatio ? memoryValue.value.toFixed(1) : '—'))
const cpuBarWidth = computed(() => Math.min(100, Math.max(0, cpuValue.value)))
const memoryBarWidth = computed(() => Math.min(100, Math.max(0, memoryValue.value)))
const memoryText = computed(() => {
  const used = splitByteText(load.value.usedMemory)
  const total = splitByteText(load.value.totalMemorySize)
  if (!used.value || used.value === '—') return { value: '—', unit: '' }
  if (used.unit && used.unit === total.unit) {
    return { value: used.value, unit: `/ ${total.value} ${total.unit}` }
  }
  return { value: `${used.value}${used.unit ? ` ${used.unit}` : ''}`, unit: `/ ${total.value} ${total.unit}` }
})

const nginxUptimeText = computed(() => {
  if (!nginxRunning.value) return '—'
  return formatUptime(nginx.value.uptimeSeconds)
})

const diskUsedPercent = computed(() => {
  if (!disk.value.totalBytes) return 0
  return Math.min(100, Math.max(0, Number(disk.value.usedPercent ?? 0)))
})
const diskUsedText = computed(() =>
  disk.value.totalBytes ? `${diskUsedPercent.value.toFixed(1)}%` : '—'
)
const diskAvailableText = computed(() => formatBytes(disk.value.freeBytes))
const diskStatus = computed(() => {
  if (!disk.value.totalBytes) return { tone: 'muted', label: '暂无数据' }
  const freePercent = 100 - diskUsedPercent.value
  if (freePercent < 5) return { tone: 'danger', label: '空间不足' }
  if (freePercent < 10) return { tone: 'warning', label: '空间偏低' }
  return { tone: 'ok', label: '空间充足' }
})

const certNormal = computed(() =>
  Math.max(
    0,
    Number(certs.value.total ?? 0) -
      Number(certs.value.expiring30 ?? 0) -
      Number(certs.value.expiring7 ?? 0) -
      Number(certs.value.expired ?? 0)
  )
)
const certStatus = computed(() => {
  const expired = Number(certs.value.expired ?? 0)
  const expiring7 = Number(certs.value.expiring7 ?? 0)
  const expiring30 = Number(certs.value.expiring30 ?? 0)
  if (expired > 0) return { tone: 'danger', label: `${expired} 张已过期` }
  if (expiring7 > 0) return { tone: 'warning', label: `${expiring7} 张 7 天内到期` }
  if (expiring30 > 0) return { tone: 'warning', label: `${expiring30} 张 30 天内到期` }
  if (!Number(certs.value.total ?? 0)) return { tone: 'muted', label: '暂无证书' }
  return { tone: 'ok', label: '全部正常' }
})

const backupAge = computed(() => {
  updatedAt.value
  const stamp = parseLocalTime(backups.value.dbLastTime)
  if (stamp === null) return null
  return Math.max(0, Math.floor((Date.now() - stamp) / 86400000))
})
const backupAgeText = computed(() => {
  if (backupAge.value === null) return '—'
  if (backupAge.value <= 0) return '今天'
  return `${backupAge.value} 天前`
})
const backupStatus = computed(() => {
  updatedAt.value
  const dbLast = parseLocalTime(backups.value.dbLastTime)
  const nginxLast = parseLocalTime(backups.value.nginxLastTime)
  if (dbLast === null || nginxLast === null) {
    return { tone: 'warning', label: '备份不完整' }
  }
  const maxAge = 7 * 86400000
  if (Date.now() - dbLast > maxAge || Date.now() - nginxLast > maxAge) {
    return { tone: 'warning', label: '备份偏旧' }
  }
  return { tone: 'ok', label: '备份正常' }
})

const chartHeight = computed(() => (chartWidth.value < 520 ? 190 : 230))
const chart = computed(() => {
  const width = chartWidth.value
  const height = chartHeight.value
  const pad = CHART_PAD
  const plotWidth = Math.max(1, width - pad.left - pad.right)
  const plotHeight = Math.max(1, height - pad.top - pad.bottom)
  const xForSlot = (slot: number) =>
    pad.left + (plotWidth * Math.min(MAX_POINTS - 1, Math.max(0, slot))) / (MAX_POINTS - 1)
  const yFor = (value: number) =>
    pad.top + plotHeight - (plotHeight * Math.min(100, Math.max(0, value))) / 100
  const gridLines = [0, 25, 50, 75, 100].map((value) => ({ value, y: yFor(value) }))
  const data = samples.value
  const startSlot = MAX_POINTS - data.length
  const points = data.map((sample, index) => {
    const slot = startSlot + index
    const x = xForSlot(slot)
    return {
      ...sample,
      slot,
      x,
      cpuY: yFor(sample.cpu),
      memY: yFor(sample.mem)
    }
  })
  const linePath = (key: 'cpuY' | 'memY') =>
    points
      .map((point, index) => `${index === 0 ? 'M' : 'L'}${point.x.toFixed(2)} ${point[key].toFixed(2)}`)
      .join(' ')
  const cpuPath = points.length > 1 ? linePath('cpuY') : ''
  const memPath = points.length > 1 ? linePath('memY') : ''
  const areaPath =
    points.length > 1
      ? `${linePath('cpuY')} L${points[points.length - 1].x.toFixed(2)} ${(pad.top + plotHeight).toFixed(2)} L${points[0].x.toFixed(2)} ${(pad.top + plotHeight).toFixed(2)} Z`
      : ''
  const lastPoint = points.length ? points[points.length - 1] : null
  const labelSlots = width < 520 ? [0, 50, MAX_POINTS - 1] : [0, 20, 40, 60, 80, MAX_POINTS - 1]
  const baseTime = updatedAt.value || Date.now()
  const xLabels = labelSlots.map((slot) => {
    const timestamp = baseTime - (MAX_POINTS - 1 - slot) * FAST_INTERVAL_MS
    return {
      slot,
      x: xForSlot(slot),
      anchor: slot === 0 ? 'start' : slot === MAX_POINTS - 1 ? 'end' : 'middle',
      text: slot === MAX_POINTS - 1 ? '现在' : formatMinute(timestamp)
    }
  })
  return { width, height, pad, plotWidth, plotHeight, gridLines, points, cpuPath, memPath, areaPath, lastPoint, xLabels }
})

const hoverPoint = computed(() =>
  hoverSlot.value === null
    ? null
    : chart.value.points.find((point) => point.slot === hoverSlot.value) ?? null
)
const chartTipStyle = computed(() => {
  const point = hoverPoint.value
  if (!point) return {}
  const c = chart.value
  const left = Math.min(c.width - 70, Math.max(70, point.x))
  const top = Math.min(c.height, Math.max(64, Math.min(point.cpuY, point.memY) - 10))
  return { left: `${left}px`, top: `${top}px` }
})
const trendSummary = computed(() => {
  if (!samples.value.length) return '正在采集趋势数据'
  const cpuAvg = samples.value.reduce((sum, item) => sum + item.cpu, 0) / samples.value.length
  const cpuPeak = Math.max(...samples.value.map((item) => item.cpu))
  const memAvg = samples.value.reduce((sum, item) => sum + item.mem, 0) / samples.value.length
  return `过去 5 分钟 CPU 平均 ${cpuAvg.toFixed(1)}%，峰值 ${cpuPeak.toFixed(1)}%；内存平均 ${memAvg.toFixed(1)}%`
})

function progressTone(value: number): string {
  if (value > 80) return 'is-danger'
  if (value > 60) return 'is-warn'
  return ''
}

function tickCount(value: unknown): number {
  const count = Number(value ?? 0)
  if (!Number.isFinite(count) || count <= 0) return 0
  return Math.min(32, Math.floor(count))
}

function segmentWidth(count: unknown): string {
  const total = Number(certs.value.total ?? 0)
  const value = Number(count ?? 0)
  if (!total || !value) return '0%'
  return `${((value / total) * 100).toFixed(2)}%`
}

function splitByteText(text: unknown): { value: string; unit: string } {
  const raw = String(text ?? '').trim()
  const match = raw.match(/^([\d.]+)\s*([A-Za-z]+)$/)
  if (!match) return { value: raw || '—', unit: '' }
  const number = Number(match[1])
  if (!Number.isFinite(number)) return { value: match[1], unit: match[2] }
  return { value: String(Number(number.toFixed(2))), unit: match[2] }
}

function formatBytes(value: unknown): string {
  const bytes = Number(value ?? 0)
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  let size = bytes
  let unitIndex = 0
  while (size >= 1024 && unitIndex < NUMBER_UNITS.length - 1) {
    size /= 1024
    unitIndex += 1
  }
  if (unitIndex === 0) return `${Math.round(size)} B`
  const precision = size >= 10 ? 1 : 2
  return `${size.toFixed(precision).replace(/\.?0+$/, '')} ${NUMBER_UNITS[unitIndex]}`
}

function formatUptime(seconds: unknown): string {
  const total = Number(seconds)
  if (!Number.isFinite(total) || total < 0) return '—'
  const value = Math.floor(total)
  const days = Math.floor(value / 86400)
  const hours = Math.floor((value % 86400) / 3600)
  const minutes = Math.floor((value % 3600) / 60)
  if (days > 0) return `${days} 天 ${hours} 小时`
  if (hours > 0) return `${hours} 小时 ${minutes} 分钟`
  if (minutes > 0) return `${minutes} 分钟`
  return '不足 1 分钟'
}

function formatMinute(timestamp: number): string {
  const date = new Date(timestamp)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function parseLocalTime(value: unknown): number | null {
  const text = String(value ?? '').trim()
  if (!text) return null
  const stamp = new Date(text.replace(' ', 'T')).getTime()
  return Number.isFinite(stamp) ? stamp : null
}

function backupLine(value: unknown, count: unknown): string {
  const text = String(value ?? '').trim()
  if (!text) return '—'
  const time = text.slice(0, 16)
  return `${time}，${Number(count ?? 0)} 份`
}

function onChartMove(event: PointerEvent): void {
  const wrap = chartWrap.value
  const current = chart.value
  if (!wrap || !current.points.length) return
  const rect = wrap.getBoundingClientRect()
  const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left - current.pad.left) / current.plotWidth))
  const slot = Math.round(ratio * (MAX_POINTS - 1))
  let nearest = current.points[0]
  let best = Number.POSITIVE_INFINITY
  for (const point of current.points) {
    const distance = Math.abs(point.slot - slot)
    if (distance < best) {
      best = distance
      nearest = point
    }
  }
  hoverSlot.value = nearest.slot
}

function go(link: unknown): void {
  const target = String(link ?? '').trim()
  if (target.startsWith('/')) void router.push(target)
}

function updateChartWidth(): void {
  if (chartWrap.value) chartWidth.value = Math.max(280, Math.floor(chartWrap.value.clientWidth))
}

async function refreshLoad(): Promise<void> {
  if (loadTicking) return
  loadTicking = true
  try {
    const data = (await fetchMonitorLoad()) ?? {}
    load.value = data
    const at = Date.now()
    const cpu = toNumber(data.cpuRatio)
    const mem = toNumber(data.memRatio)
    samples.value = [...samples.value, { cpu, mem, at }].slice(-MAX_POINTS)
    updatedAt.value = at
    loadError.value = ''
  } catch (error) {
    loadError.value = (error as Error).message || '无法读取概览数据'
  } finally {
    loadTicking = false
    loaded.value = true
  }
}

async function refreshSummary(): Promise<void> {
  if (summaryTicking) return
  summaryTicking = true
  try {
    summary.value = (await fetchMonitorSummary()) ?? {}
    summaryError.value = ''
  } catch (error) {
    summaryError.value = (error as Error).message || '无法读取运行状态'
  } finally {
    summaryTicking = false
    summaryLoaded.value = true
  }
}

function startTimers(): void {
  stopTimers()
  loadTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') void refreshLoad()
  }, FAST_INTERVAL_MS)
  summaryTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') void refreshSummary()
  }, SUMMARY_INTERVAL_MS)
}

function stopTimers(): void {
  if (loadTimer) window.clearInterval(loadTimer)
  if (summaryTimer) window.clearInterval(summaryTimer)
  loadTimer = undefined
  summaryTimer = undefined
}

watch(pageLoaded, (ready) => {
  if (ready) void nextTick(updateChartWidth)
})

onMounted(() => {
  updateChartWidth()
  if (typeof ResizeObserver !== 'undefined') {
    chartObserver = new ResizeObserver(updateChartWidth)
    if (chartWrap.value) chartObserver.observe(chartWrap.value)
  } else {
    window.addEventListener('resize', updateChartWidth)
  }
  void nginxStore.ensureHealth()
  void refreshLoad()
  void refreshSummary()
  startTimers()
})

onActivated(() => {
  if (!activatedOnce) {
    activatedOnce = true
    return
  }
  void refreshLoad()
  void refreshSummary()
  startTimers()
})

onDeactivated(stopTimers)

onBeforeUnmount(() => {
  stopTimers()
  chartObserver?.disconnect()
  window.removeEventListener('resize', updateChartWidth)
})
</script>

<style scoped lang="scss">
.monitor-page {
  height: auto;
  min-height: 100%;
}

.monitor-loading {
  min-height: 320px;
  overflow: hidden;
}

.monitor-content {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: #94a3b8;

  &.ok {
    background: #16a34a;
  }

  &.warning {
    background: #d97706;
  }

  &.danger {
    background: #dc2626;
  }

  &.warn {
    background: #d97706;
  }
}

.resource-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  overflow: hidden;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-card);
}

.res-cell {
  min-width: 0;
  padding: 15px 18px 14px;
  border-left: 1px solid #eef2f6;

  &:first-child {
    border-left: 0;
  }
}

.res-label {
  font-size: 12px;
  color: var(--app-text-2);
}

.res-value {
  display: flex;
  gap: 4px;
  align-items: baseline;
  margin-top: 7px;
  font-size: 30px;
  font-weight: 600;
  line-height: 1.05;
  letter-spacing: -0.015em;
  color: var(--app-text);
}

.res-unit {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--app-text-3);
  letter-spacing: 0;
}

.res-track {
  height: 4px;
  margin: 11px 0 0;
  overflow: hidden;
  background: #e7edf3;
  border-radius: 2px;
}

.res-fill {
  display: block;
  width: 0;
  height: 100%;
  background: var(--primary);
  border-radius: inherit;
  transition: width 0.4s ease;

  &.is-warn {
    background: var(--warn);
  }

  &.is-danger {
    background: var(--err);
  }
}

.tick-row {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  align-items: center;
  height: 12px;
  margin: 11px 0 0;
}

.tick {
  display: block;
  width: 4px;
  height: 10px;
  background: #c8d7e3;
  border-radius: 1px;

  &.is-on {
    background: var(--primary);
  }
}

.asset-panel {
  padding-bottom: 16px;
}

.asset-head {
  margin-bottom: 11px;
}

.asset-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.asset-card {
  --tone-fg: #0e7490;
  --tone-bg: #e6f4f8;

  display: flex;
  gap: 11px;
  align-items: center;
  min-width: 0;
  padding: 11px 13px;
  color: inherit;
  text-decoration: none;
  cursor: pointer;
  background: var(--app-subtle);
  border: 1px solid var(--app-line);
  border-radius: 10px;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.16s ease;

  &:hover {
    background: var(--app-card);
    border-color: var(--app-line-strong);
    box-shadow: 0 5px 16px rgba(18, 38, 59, 0.07);
    transform: translateY(-1px);

    .asset-count b {
      color: var(--tone-fg);
    }
  }

  &:active {
    transform: translateY(0);
  }
}

.asset-card.tone-reverse {
  --tone-fg: #0e7490;
  --tone-bg: #e6f4f8;
}

.asset-card.tone-forward {
  --tone-fg: #1d4ed8;
  --tone-bg: #eaf1ff;
}

.asset-card.tone-layer4 {
  --tone-fg: #6d28d9;
  --tone-bg: #f3efff;
}

.asset-card.tone-upstream {
  --tone-fg: #4338ca;
  --tone-bg: #eef0ff;
}

.asset-card.tone-www {
  --tone-fg: #b45309;
  --tone-bg: #fdf4e3;
}

.asset-card.tone-cert {
  --tone-fg: #15803d;
  --tone-bg: #eaf8ee;
}

.asset-card.tone-template {
  --tone-fg: #be185d;
  --tone-bg: #fdf0f5;
}

.asset-card.tone-access {
  --tone-fg: #475467;
  --tone-bg: #eef2f6;
}

.asset-icon {
  display: grid;
  flex: none;
  width: 38px;
  height: 38px;
  color: var(--tone-fg);
  background: var(--tone-bg);
  border-radius: 10px;
  place-items: center;

  :deep(.menu-icon) {
    width: 19px;
    height: 19px;
  }
}

.asset-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.asset-title-row {
  display: flex;
  gap: 8px;
  align-items: baseline;
  justify-content: space-between;
  min-width: 0;
}

.asset-name {
  min-width: 0;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--app-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.asset-count {
  display: inline-flex;
  flex: none;
  gap: 2px;
  align-items: baseline;
  line-height: 1;
  color: var(--app-text);

  b {
    font-size: 24px;
    font-weight: 650;
    line-height: 1;
    letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
    transition: color 0.16s ease;
  }

  small {
    font-size: 10.5px;
    font-weight: 500;
    color: var(--app-text-3);
  }
}

.asset-meta {
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
  overflow-wrap: anywhere;
}

.status-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.status-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 16px 18px 14px;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-card);
}

.card-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;

  h2 {
    margin: 0;
    font-size: 13px;
    font-weight: 650;
    color: var(--app-text);
  }
}

.status {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 7px;
  font-size: 11px;
  line-height: 17px;
  white-space: nowrap;
  border-radius: 4px;

  &.ok {
    color: var(--ok-ink);
    background: #edf8f1;
  }

  &.warning {
    color: var(--warn-ink);
    background: #fdf6e9;
  }

  &.danger {
    color: var(--err-ink);
    background: #fdf1f1;
  }

  &.muted {
    color: var(--app-text-2);
    background: #f1f5f9;
  }
}

.card-main {
  margin-bottom: 12px;
}

.big-value {
  display: flex;
  gap: 5px;
  align-items: baseline;
  font-size: 27px;
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.015em;
  color: var(--app-text);

  small {
    font-size: 11.5px;
    font-weight: 500;
    color: var(--app-text-3);
    letter-spacing: 0;
  }

  &.is-warn {
    color: var(--warn-ink);
  }
}

.big-label {
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.kv-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: auto 0 0;
  font-size: 12px;

  > div {
    display: flex;
    gap: 10px;
    align-items: baseline;
    justify-content: space-between;
  }

  dt {
    flex: none;
    color: var(--app-text-3);
  }

  dd {
    min-width: 0;
    margin: 0;
    overflow: hidden;
    color: var(--app-text-2);
    text-align: right;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.disk-bar {
  height: 5px;
  margin: 2px 0 12px;
  overflow: hidden;
  background: #e7edf3;
  border-radius: 2px;

  span {
    display: block;
    height: 100%;
    background: var(--primary);
    border-radius: inherit;

    &.warning {
      background: var(--warn);
    }

    &.danger {
      background: var(--err);
    }
  }
}

.segment-bar {
  display: flex;
  height: 6px;
  margin: 2px 0 10px;
  overflow: hidden;
  background: #e7edf3;
  border-radius: 2px;

  span {
    height: 100%;
  }
}

.seg-normal {
  background: #6fa3b0;
}

.seg-30 {
  background: #c8a04a;
}

.seg-7 {
  background: #d97706;
}

.seg-expired {
  background: #c0392b;
}

.cert-legend {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 5px 12px;
  font-size: 11.5px;
  color: var(--app-text-3);

  span {
    display: inline-flex;
    gap: 6px;
    align-items: center;
  }

  b {
    margin-left: auto;
    font-weight: 500;
    color: var(--app-text-2);
  }
}

.lower-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(300px, 1fr);
  gap: 14px;
  align-items: stretch;
}

.panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 16px 18px 14px;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-card);
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;

  h2 {
    margin: 0;
    font-size: 13px;
    font-weight: 650;
    color: var(--app-text);
  }

  p {
    margin: 3px 0 0;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  align-items: center;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.legend-item {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  white-space: nowrap;

  b {
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text);
  }
}

.line-sample {
  display: inline-block;
  width: 18px;
  height: 0;
  border-top: 2px solid var(--primary);

  &.mem {
    border-top: 1.5px dashed #64748b;
  }
}

.chart-wrap {
  position: relative;
  flex: 1;
  min-height: 210px;
  touch-action: pan-y;

  svg {
    display: block;
    width: 100%;
    height: auto;
    overflow: visible;
  }
}

.chart-tip {
  position: absolute;
  z-index: 5;
  min-width: 125px;
  padding: 7px 9px;
  font-size: 11px;
  line-height: 1.55;
  color: #eaf2f8;
  pointer-events: none;
  background: #10263a;
  border-radius: 6px;
  box-shadow: 0 4px 14px rgba(16, 38, 58, 0.22);
  transform: translate(-50%, -100%);

  b {
    font-weight: 500;
  }
}

.count-badge {
  display: inline-grid;
  min-width: 23px;
  height: 23px;
  padding: 0 6px;
  place-items: center;
  font-size: 12px;
  font-weight: 600;
  color: var(--err-ink);
  background: #fdf1f1;
  border-radius: 5px;
}

.alert-list {
  display: flex;
  flex-direction: column;
  flex: 1;
  padding: 0;
  margin: 0;
  list-style: none;
}

.alert-item {
  display: grid;
  grid-template-columns: 3px minmax(0, 1fr) auto;
  gap: 11px;
  align-items: start;
  padding: 12px 0;
  border-top: 1px solid #eef2f6;

  &:first-child {
    padding-top: 3px;
    border-top: 0;
  }

  &.is-warning .alert-mark {
    background: #d97706;
  }

  &.is-danger .alert-mark {
    background: #c0392b;
  }
}

.alert-mark {
  width: 3px;
  min-height: 32px;
  background: var(--primary);
  border-radius: 2px;
}

.alert-body {
  min-width: 0;
}

.alert-title {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--app-text);
}

.alert-detail {
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.alert-link {
  align-self: center;
  padding: 4px 6px;
  font-size: 11.5px;
  color: var(--primary-hover);
  white-space: nowrap;
  border-radius: 4px;
  transition: background-color 0.15s ease;

  &:hover {
    background: var(--primary-soft);
  }
}

.alerts-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  min-height: 120px;
  font-size: 12px;
  color: var(--app-text-3);
}

.monitor-error {
  font-size: 12px;
  color: var(--err-ink);
}

@media (max-width: 1180px) {
  .resource-strip,
  .status-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .asset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .res-cell:nth-child(3) {
    border-left: 0;
  }

  .res-cell:nth-child(n + 3) {
    border-top: 1px solid #eef2f6;
  }

  .lower-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .res-cell {
    padding: 13px 14px;
  }

  .res-value {
    font-size: 26px;
  }

  .status-grid {
    grid-template-columns: 1fr;
  }

  .asset-card {
    padding: 10px 12px;
  }

  .asset-icon {
    width: 34px;
    height: 34px;
  }

  .asset-count b {
    font-size: 22px;
  }

  .panel {
    padding: 14px 14px 12px;
  }

  .chart-wrap {
    min-height: 190px;
  }
}

@media (max-width: 560px) {
  .asset-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 380px) {
  .resource-strip {
    grid-template-columns: 1fr;
  }

  .res-cell {
    border-top: 1px solid #eef2f6;
    border-left: 0;
  }

  .res-cell:first-child {
    border-top: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .res-fill {
    transition-duration: 0.01ms !important;
  }
}
</style>
