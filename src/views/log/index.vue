<template>
<div class="log-page">
  <div
    v-if="!filesLoaded"
    v-loading="true"
    class="panel log-card log-loading"
    element-loading-text="正在读取日志文件…"
  />

  <div v-else-if="!logsDir" class="panel log-empty">
    <el-empty :image-size="64">
      <template #description>
        <div class="log-empty-title">还没有配置 nginx 安装目录</div>
        <div class="log-empty-desc">到「配置上线」页设置安装目录后，这里会自动读取该目录下 logs/ 下的日志文件。</div>
        <el-button size="small" type="primary" style="margin-top: 12px" @click="openDirDialog">
          设置日志目录
        </el-button>
      </template>
    </el-empty>
  </div>

  <div v-else-if="files.length === 0" class="panel log-empty">
    <el-empty :image-size="64">
      <template #description>
        <div class="log-empty-title">{{ logsDir }} 下没有找到日志文件</div>
        <div class="log-empty-desc">请确认 nginx 已产生日志，或日志目录被配置到了别处。</div>
        <el-button size="small" type="primary" style="margin-top: 12px" @click="openDirDialog">
          更改日志目录
        </el-button>
      </template>
    </el-empty>
  </div>

  <template v-else>
    <div class="workbench">
      <aside class="rail">
        <div class="rail-head">
          <span class="rail-title">日志文件</span>
          <div class="grow" />
          <span class="count-pill">{{ files.length }}</span>
          <button
            type="button"
            class="rail-refresh"
            :disabled="loadingFiles"
            title="刷新文件"
            aria-label="刷新文件"
            @click="refreshFiles"
          >
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M13 8a5 5 0 11-1.5-3.6" />
              <path d="M13 2v3h-3" />
            </svg>
            刷新
          </button>
          <PageHint
            title="日志追踪：实时跟踪 access / error 日志，或按文件查询历史；大文件只扫描尾部，避免整文件加载。"
            label=""
          />
        </div>
        <div class="rail-search">
          <input v-model="railSearch" placeholder="搜索文件名..." aria-label="搜索日志文件" />
        </div>
        <div class="rail-list">
          <template v-for="group in fileGroups" :key="group.key">
            <div class="rail-group">
              {{ group.title }} · {{ group.files.length }}
            </div>
            <button
              v-for="file in group.files"
              :key="file.name"
              type="button"
              class="rail-item"
              :class="{ active: file.name === liveName }"
              :title="`${file.name} · ${sourceOf(file)}`"
              @click="selectLog(file.name)"
            >
              <span class="dot" :class="file.kind" aria-hidden="true" />
              <span class="fname">{{ file.name }}</span>
              <span class="fsize">{{ formatSize(file.size) }}</span>
            </button>
          </template>
          <div v-if="fileGroups.length === 0" class="rail-none">没有匹配的日志文件</div>
        </div>
        <footer class="rail-dir">
          <button type="button" class="rail-dir-path" :title="logsDir" @click="openDirDialog">
            <span class="rail-dir-label">日志目录：</span>
            <span class="rail-dir-text">{{ logsDir }}</span>
          </button>
          <button
            type="button"
            class="rail-dir-edit"
            title="编辑日志目录"
            aria-label="编辑日志目录"
            @click="openDirDialog"
          >
            <el-icon><Edit /></el-icon>
          </button>
        </footer>
      </aside>

      <section class="space">
        <div class="space-head">
          <div class="file-title">
            <span class="file-name">{{ liveName }}</span>
            <span
              v-if="liveFile && liveFile.kind !== 'other'"
              class="chip"
              :class="liveFile.kind === 'error' ? 'amber' : 'indigo'"
            >
              {{ labelOf(liveFile) }}
            </span>
            <span v-if="sourceText" class="chip sky">{{ sourceText }}</span>
          </div>
          <div v-if="liveFile" class="file-meta">
            <span>{{ formatSize(liveFile.size) }}</span>
            <span>·</span>
            <span>最近修改 {{ formatTime(liveFile.mtime) }}</span>
            <template v-if="tab === 'live'">
              <span>·</span>
              <span class="live-state" :class="liveError ? 'is-bad' : paused ? 'is-warn' : 'is-ok'">
                <span class="dot" />
                {{ liveError ? '连接中断' : paused ? '已暂停' : '实时中' }}
              </span>
            </template>
          </div>
        </div>

        <div class="tabs" role="tablist" aria-label="日志视图">
          <button
            type="button"
            role="tab"
            class="tab"
            :class="{ active: tab === 'live' }"
            :aria-selected="tab === 'live'"
            @click="switchTab('live')"
          >
            实时日志
          </button>
          <button
            type="button"
            role="tab"
            class="tab"
            :class="{ active: tab === 'history' }"
            :aria-selected="tab === 'history'"
            @click="switchTab('history')"
          >
            历史查询
          </button>
        </div>

        <div v-if="tab === 'live'" class="space-body">
          <div class="toolbar">
            <div class="search-box">
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
                <circle cx="7" cy="7" r="4.3" />
                <path d="M10.3 10.3L14 14" />
              </svg>
              <input v-model="liveFilter" placeholder="筛选显示的行（关键词）" aria-label="筛选显示的行" />
              <button v-if="liveFilter" type="button" class="box-clear" aria-label="清空筛选" @click="liveFilter = ''">×</button>
            </div>
            <label class="ck">
              <input v-model="liveOnlyError" type="checkbox" class="sr-only" />
              <span class="box" :class="{ on: liveOnlyError }">
                <svg viewBox="0 0 10 10" fill="none"><path d="M2 5.2l2.1 2.1L8 3" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </span>
              仅看错误
            </label>
            <label class="ck">
              <input v-model="wrapLines" type="checkbox" class="sr-only" />
              <span class="box" :class="{ on: wrapLines }">
                <svg viewBox="0 0 10 10" fill="none"><path d="M2 5.2l2.1 2.1L8 3" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </span>
              自动换行
            </label>
            <div class="grow" />
            <button type="button" class="btn small" @click="togglePause">{{ paused ? '继续' : '暂停' }}</button>
            <button type="button" class="btn small" @click="clearLive">清空</button>
            <button type="button" class="btn primary small" :disabled="!liveName" @click="download(liveName)">下载</button>
          </div>

          <div class="terminal-wrap">
            <pre
              ref="liveBox"
              class="terminal"
              :class="{ empty: liveDisplayLines.length === 0, wrap: wrapLines }"
              @scroll="onLiveScroll"
              v-html="liveDisplayHtml"
            ></pre>
            <div v-if="liveDisplayLines.length === 0" class="terminal-empty" aria-live="polite">
              <template v-if="liveText">
                <div class="te-title">没有符合筛选条件的日志行</div>
                <p>调整关键词或取消「仅看错误」后再试。</p>
              </template>
              <template v-else>
                <div class="te-title">{{ paused ? '实时日志已暂停' : '等待日志输出…' }}</div>
                <p>{{ paused ? '点「继续」恢复读取。' : `正在实时推送 ${liveName || '日志文件'} 的新增内容` }}</p>
              </template>
            </div>
            <button v-if="!atBottom" type="button" class="to-bottom btn small" @click="scrollToBottom">
              回到最新
            </button>
          </div>

          <div class="log-footer">
            <span>
              {{ liveFooterText }}
              <span v-if="liveTrimmed" class="warn-tip"> · 已截断较早内容，仅保留最近约 300KB</span>
            </span>
            <span>{{ paused ? '已暂停' : liveError ? '连接中断' : '实时跟踪中' }}</span>
          </div>
        </div>

        <div v-else class="space-body">
          <div class="history-toolbar">
            <div class="qrow">
              <div class="search-box wide">
                <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
                  <circle cx="7" cy="7" r="4.3" />
                  <path d="M10.3 10.3L14 14" />
                </svg>
                <input v-model="keyword" placeholder="关键词（支持正则）" aria-label="关键词（支持正则）" @keyup.enter="openHistory" />
                <button v-if="keyword" type="button" class="box-clear" aria-label="清空关键词" @click="keyword = ''">×</button>
              </div>
              <button
                type="button"
                class="btn primary small"
                :disabled="!historyName || historyLoading"
                @click="openHistory"
              >
                {{ historyLoading ? '查询中…' : '查询' }}
              </button>
              <button
                type="button"
                class="btn small filter-toggle"
                :class="{ on: showFilters }"
                :aria-expanded="showFilters"
                aria-controls="log-history-filters"
                @click="showFilters = !showFilters"
              >
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
                  <path d="M2.5 4h11M4.5 8h7M6.5 12h3" />
                </svg>
                筛选
                <span v-if="activeFilterCount" class="filter-badge">{{ activeFilterCount }}</span>
                <svg class="chev" :class="{ open: showFilters }" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M2.5 4.5L6 8l3.5-3.5" />
                </svg>
              </button>
              <div class="grow" />
              <div v-if="historyLoaded && hasAccessFields" class="seg small">
                <button type="button" :class="{ on: historyView === 'table' }" @click="historyView = 'table'">结构化</button>
                <button type="button" :class="{ on: historyView === 'text' }" @click="historyView = 'text'">原文</button>
              </div>
            </div>
            <div v-if="showFilters" id="log-history-filters" class="qrow filters">
              <span class="lbl">状态</span>
              <select v-model="statusFilter" class="sel status" aria-label="状态筛选" @change="applyHistoryFilters">
                <option value="all">全部状态</option>
                <option value="error">仅错误（4xx / 5xx）</option>
                <option value="2xx">2xx 成功</option>
                <option value="3xx">3xx 跳转</option>
                <option value="4xx">4xx 客户端错误</option>
                <option value="5xx">5xx 服务端错误</option>
              </select>
              <span class="lbl">方法</span>
              <select v-model="methodFilter" class="sel method" aria-label="方法筛选" @change="applyHistoryFilters">
                <option value="all">全部方法</option>
                <option v-for="item in METHODS" :key="item" :value="item">{{ item }}</option>
              </select>
              <span class="lbl">时间</span>
              <input
                v-model="sinceLocal"
                class="timein"
                type="datetime-local"
                step="1"
                aria-label="开始时间"
                @change="applyHistoryFilters"
              />
              <span class="lbl">至</span>
              <input
                v-model="untilLocal"
                class="timein"
                type="datetime-local"
                step="1"
                aria-label="结束时间"
                @change="applyHistoryFilters"
              />
              <span class="lbl range-hint">按日期筛选会自动包含轮转归档</span>
              <span class="lbl">条数</span>
              <select v-model.number="limit" class="sel limit" aria-label="显示条数" @change="applyHistoryFilters">
                <option :value="100">最近 100 条</option>
                <option :value="200">最近 200 条</option>
                <option :value="500">最近 500 条</option>
                <option :value="1000">最近 1000 条</option>
              </select>
            </div>
          </div>

          <div v-loading="historyLoading" class="terminal-wrap history-wrap" element-loading-text="正在查询日志…">
            <pre
              v-if="historyLoaded && historyRecords.length && historyView === 'text'"
              ref="historyBox"
              class="terminal"
              :class="{ wrap: wrapLines }"
              v-html="historyHtml"
            ></pre>

            <div v-else-if="historyLoaded && historyRecords.length" class="table-wrap">
              <table class="logtbl">
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>状态</th>
                    <th>方法</th>
                    <th>路径</th>
                    <th>耗时</th>
                    <th>客户端 IP</th>
                    <th v-if="historySpanning" class="src-col">来源</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in historyTableRows" :key="row.key">
                    <td class="mono time-col">{{ row.time }}</td>
                    <td>
                      <span v-if="row.status !== null" class="st" :class="row.statusClass">{{ row.status }}</span>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="method">{{ row.method }}</td>
                    <td class="path" :title="row.path">{{ row.path }}</td>
                    <td class="mono" :class="{ slow: row.slow }">{{ row.timeTaken }}</td>
                    <td class="ip">{{ row.ip }}</td>
                    <td v-if="historySpanning" class="src" :title="row.file">{{ row.source }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-else class="terminal-empty history-empty" aria-live="polite">
              <template v-if="!historyName">
                <div class="te-title">还没有选择日志文件</div>
                <p>先在左侧选择要查询的日志文件。</p>
              </template>
              <template v-else-if="!historyLoaded">
                <div class="te-title">尚未查询</div>
                <p>点击「查询」加载 {{ historyName }} 最近的日志内容。</p>
              </template>
              <template v-else>
                <div class="te-title">没有符合条件的日志</div>
                <p>换个关键词，或放宽状态 / 方法 / 时间筛选后再试。</p>
              </template>
            </div>
          </div>

          <div v-if="historyLoaded && historyRecords.length" class="log-footer">
            <span class="meta">{{ historySummary }}</span>
            <button
              v-if="history?.hasMore"
              type="button"
              class="btn small"
              :disabled="historyLoadingMore"
              @click="loadEarlier"
            >
              {{ historyLoadingMore ? '加载中…' : '加载更早' }}
            </button>
            <span v-else class="meta">已加载全部匹配结果</span>
          </div>
        </div>
      </section>
    </div>
  </template>
  <el-dialog
    v-model="dirDialogVisible"
    title="日志目录设置"
    width="520px"
    align-center
    append-to-body
    :close-on-click-modal="true"
  >
    <div class="dir-dialog-body">
      <label class="dir-field-label" for="log-dir-input">日志目录</label>
      <el-input
        id="log-dir-input"
        v-model="dirDraft"
        placeholder="例如：D:/nginx-1.30.6/logs 或 /var/log/nginx"
        clearable
        :disabled="savingDir"
        @keyup.enter="saveLogDir"
      />
    </div>
    <template #footer>
      <div class="dir-dialog-footer">
        <el-button
          link
          type="primary"
          :icon="RefreshLeft"
          :disabled="savingDir"
          @click="resetLogDir"
        >
          恢复默认目录
        </el-button>
        <div class="grow" />
        <el-button :disabled="savingDir" @click="dirDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingDir" @click="saveLogDir">保存</el-button>
      </div>
    </template>
  </el-dialog>
</div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import PageHint from '@/components/PageHint.vue'
import { ElMessage } from 'element-plus'
import { Edit, RefreshLeft } from '@element-plus/icons-vue'
import { copyText } from '@/utils/clipboard'
import {
  downloadLogPath,
  fetchLogFiles,
  fetchLogTailPath,
  queryLogHistory,
  setLogDir,
  type LogFile,
  type LogHistory,
  type LogHistoryRecord,
  type LogTail
} from '@/api/system'

const files = ref<LogFile[]>([])
const logsDir = ref('')
const autoLogsDir = ref('')
const customLogDir = ref(false)
const dirDialogVisible = ref(false)
const dirDraft = ref('')
const savingDir = ref(false)
const loadingFiles = ref(true)
const filesLoaded = ref(false)
const tab = ref<'live' | 'history'>('live')
const wrapLines = ref(false)
const railSearch = ref('')

const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']

const liveName = ref('')
const liveText = ref('')
const liveBox = ref<HTMLElement>()
const liveError = ref(false)
const paused = ref(false)
const atBottom = ref(true)
const pageActive = ref(true)
const liveFilter = ref('')
const liveOnlyError = ref(false)
const liveTrimmed = ref(false)
let tailTimer: number | undefined
let eventSource: EventSource | null = null
let tailGuid = ''
let tailing = false
let activatedOnce = false
const MAX_TAIL = 300 * 1024

const historyName = ref('')
const keyword = ref('')
const limit = ref(200)
const historyLoading = ref(false)
const historyLoadingMore = ref(false)
const historyLoaded = ref(false)
const history = ref<LogHistory>()
const historyRecords = ref<LogHistoryRecord[]>([])
const historyBox = ref<HTMLElement>()
const historyView = ref<'text' | 'table'>('text')
const historyQueryKeyword = ref('')
const statusFilter = ref('all')
const methodFilter = ref('all')
const sinceLocal = ref('')
const untilLocal = ref('')
const showFilters = ref(false)

const activeFilterCount = computed(() => {
  let count = 0
  if (statusFilter.value !== 'all') count += 1
  if (methodFilter.value !== 'all') count += 1
  if (sinceLocal.value) count += 1
  if (untilLocal.value) count += 1
  if (limit.value !== 200) count += 1
  return count
})

const liveFiles = computed(() => {
  const current = files.value.filter((file) => !file.rotated)
  return current.length ? current : files.value
})

const liveFile = computed(() => files.value.find((file) => file.name === liveName.value))

const sourceText = computed(() => (liveFile.value?.sources ?? []).filter(Boolean).join('、'))

/** 左侧日志列表：只分两类 —— 标准日志（access.log / error.log）与其他日志（正向、四层代理等） */
const fileGroups = computed(() => {
  const word = railSearch.value.trim().toLowerCase()
  const standard: { key: string; title: string; files: LogFile[] } = {
    key: 'standard',
    title: '标准日志',
    files: []
  }
  const other: { key: string; title: string; files: LogFile[] } = {
    key: 'other',
    title: '其他日志',
    files: []
  }
  for (const file of files.value) {
    if (word && !file.name.toLowerCase().includes(word) && !sourceOf(file).toLowerCase().includes(word)) {
      continue
    }
    const lower = file.name.toLowerCase()
    if (lower === 'access.log' || lower === 'error.log') standard.files.push(file)
    else other.files.push(file)
  }
  const groups: { key: string; title: string; files: LogFile[] }[] = []
  if (standard.files.length) groups.push(standard)
  if (other.files.length) groups.push(other)
  return groups
})

function kindShort(file: LogFile): string {
  if (file.kind === 'access') return '访问'
  if (file.kind === 'error') return '错误'
  return '其他'
}

async function copyLogsDir() {
  if (!logsDir.value) return
  const ok = await copyText(logsDir.value)
  if (ok) ElMessage.success('日志目录已复制')
  else ElMessage.warning('复制失败，请手动选择')
}

function openDirDialog() {
  dirDraft.value = logsDir.value
  dirDialogVisible.value = true
}

/**
 * 保存日志目录。传空串恢复自动解析。
 * 目录变化后重置文件列表与当前选择，并重新开始实时推送。
 */
async function applyLogDir(value: string): Promise<boolean> {
  savingDir.value = true
  try {
    const data = await setLogDir(value)
    logsDir.value = data.dir ?? ''
    autoLogsDir.value = data.autoDir ?? ''
    customLogDir.value = Boolean(data.custom)
    files.value = data.files ?? []
    liveName.value = ''
    historyName.value = ''
    resetHistory()
    resetLive()
    paused.value = false
    await refreshFiles()
    if (tab.value === 'history' && historyName.value && !historyLoaded.value) void openHistory()
    ElMessage.success(value ? '日志目录已更新' : '已恢复自动解析的日志目录')
    return true
  } catch (error) {
    ElMessage.error((error as Error).message || '保存日志目录失败')
    return false
  } finally {
    savingDir.value = false
  }
}

async function saveLogDir() {
  if (await applyLogDir(dirDraft.value.trim())) dirDialogVisible.value = false
}

async function resetLogDir() {
  if (await applyLogDir('')) dirDialogVisible.value = false
}

const liveLines = computed(() => {
  const text = liveText.value
  if (!text) return []
  return text.replace(/\n+$/, '').split('\n')
})

/** access 行里的状态码（找不到按普通文本处理） */
function accessStatus(line: string): number | null {
  const match = /\[[^\]]*\]\s*"[^"]*"\s+(\d{3})\s/.exec(line)
  return match ? Number(match[1]) : null
}

function isErrorLine(line: string): boolean {
  const status = accessStatus(line)
  if (status !== null) return status >= 400
  return /\[(?:error|crit|alert|emerg)\]/i.test(line)
}

const liveNumberedLines = computed(() => liveLines.value.map((text, index) => ({ n: index + 1, text })))

const liveDisplayLines = computed(() => {
  let lines = liveNumberedLines.value
  const word = liveFilter.value.trim().toLowerCase()
  if (word) lines = lines.filter((line) => line.text.toLowerCase().includes(word))
  if (liveOnlyError.value) lines = lines.filter((line) => isErrorLine(line.text))
  return lines
})

const liveDisplayHtml = computed(() => {
  const raw = liveFilter.value.trim()
  let rx: RegExp | null = null
  if (raw) {
    try {
      rx = new RegExp(escapeRegExp(raw), 'gi')
    } catch {
      rx = null
    }
  }
  return liveDisplayLines.value
    .map((line) => {
      const number = `<span class="term-ln">${String(line.n).padStart(3, ' ')}</span>`
      return `${number}  ${colorizeStatus(highlightEscaped(line.text, rx))}`
    })
    .join('\n')
})

const liveShownCount = computed(() => liveDisplayLines.value.length)

const liveFooterText = computed(() => {
  if (liveFilter.value.trim() || liveOnlyError.value) {
    return `显示 ${liveShownCount.value} / ${liveLines.value.length} 行`
  }
  return `共 ${liveLines.value.length} 行`
})

function labelOf(file: LogFile): string {
  if (file.kind === 'error') return '错误日志'
  if (file.kind === 'access') return '访问日志'
  return file.name
}

/** 来源优先用后端按配置匹配出的代理；匹配不到时退回日志类型 */
function sourceOf(file: LogFile): string {
  const list = file.sources?.filter(Boolean) ?? []
  return list.length ? list.join('、') : labelOf(file)
}

/** 下拉里同时显示文件名与来源，避免多条 access 日志都只显示「访问日志」而无法区分 */
function fileLabel(file: LogFile): string {
  return `${file.name} · ${sourceOf(file)}（${formatSize(file.size)}）`
}

function formatSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${size} B`
}

function formatTime(millis: number): string {
  const date = new Date(millis)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

async function download(name: string) {
  if (!name) return
  try {
    const file = await downloadLogPath(name)
    ElMessage.success(`已开始下载：${file}`)
  } catch (error) {
    ElMessage.error((error as Error).message || '下载失败')
  }
}

async function refreshFiles() {
  loadingFiles.value = true
  try {
    const data = await fetchLogFiles()
    logsDir.value = data.dir ?? ''
    autoLogsDir.value = data.autoDir ?? ''
    customLogDir.value = Boolean(data.custom)
    files.value = data.files ?? []

    const current = files.value.some((file) => file.name === liveName.value)
    let liveChanged = false
    if (!current) {
      const preferred = files.value.find((file) => !file.rotated && file.name.toLowerCase() === 'access.log')
        ?? files.value.find((file) => file.kind === 'access' && !file.rotated)
        ?? files.value.find((file) => file.kind === 'error' && !file.rotated)
        ?? files.value[0]
      liveName.value = preferred?.name ?? ''
      liveChanged = true
    }
    if (historyName.value !== liveName.value) {
      historyName.value = liveName.value
      resetHistory()
    }
    if (liveChanged) {
      resetLive()
      if (tab.value === 'live' && !paused.value) beginTail()
    } else if (tab.value === 'live' && !paused.value && !tailRunning()) {
      beginTail()
    }
  } catch (error) {
    ElMessage.error((error as Error).message || '读取日志目录失败')
    files.value = []
  } finally {
    loadingFiles.value = false
    filesLoaded.value = true
  }
}

function clearTailTimer() {
  if (tailTimer) {
    window.clearTimeout(tailTimer)
    tailTimer = undefined
  }
}

/** 浏览器支持 EventSource 时走 SSE，否则回退到 1 秒轮询 */
function streamSupported() {
  return typeof window !== 'undefined' && 'EventSource' in window
}

function tailRunning() {
  return eventSource !== null || tailTimer !== undefined
}

function closeStream() {
  if (eventSource) {
    eventSource.close()
    eventSource = null
  }
}

function scheduleTick() {
  clearTailTimer()
  if (streamSupported()) return
  if (!pageActive.value || !liveName.value || tab.value !== 'live' || paused.value) return
  tailTimer = window.setTimeout(tick, 1000)
}

function resetLive() {
  stopTail()
  tailGuid = Math.random().toString(36).slice(2)
  liveText.value = ''
  liveError.value = false
  liveTrimmed.value = false
  atBottom.value = true
}

function beginTail() {
  if (!pageActive.value || !liveName.value || tab.value !== 'live' || paused.value) return
  if (streamSupported()) openStream()
  else void tick()
}

function openStream() {
  closeStream()
  clearTailTimer()
  const guid = tailGuid
  const source = new EventSource(
    `/adminPage/log/streamPath?path=${encodeURIComponent(liveName.value)}&guid=${encodeURIComponent(guid)}`
  )
  eventSource = source
  source.onopen = () => {
    if (guid === tailGuid) liveError.value = false
  }
  source.onmessage = (event) => {
    if (guid !== tailGuid) return
    try {
      applyTailData(JSON.parse(event.data) as LogTail, guid)
    } catch {
      // 忽略格式异常的单条推送，下一帧会继续
    }
  }
  source.onerror = () => {
    // EventSource 会自动重连；重连后沿用同一 guid，服务端从上次 offset 继续
    if (guid === tailGuid) liveError.value = true
  }
}

/** 从左侧列表选择日志：实时与历史共用同一个当前文件 */
function selectLog(name: string) {
  if (!name || name === liveName.value) return
  liveName.value = name
  historyName.value = name
  resetHistory()
  resetLive()
  paused.value = false
  if (tab.value === 'live') beginTail()
  else if (historyName.value) void openHistory()
}

function switchTab(next: 'live' | 'history') {
  if (tab.value === next) return
  tab.value = next
  onTabChange()
  // 进入历史查询时自动查一次当前文件，避免页面空着等用户点「查询」
  if (next === 'history' && historyName.value && !historyLoaded.value && !historyLoading.value) {
    void openHistory()
  }
}

function startTail(skipIfReady = false) {
  if (skipIfReady && tailGuid) return
  resetLive()
  paused.value = false
  beginTail()
}

function stopTail() {
  clearTailTimer()
  closeStream()
}

function onTabChange() {
  if (tab.value === 'live') {
    if (!tailGuid) startTail(true)
    else if (!paused.value) beginTail()
  } else {
    stopTail()
  }
}

/** 后端 tail 返回的最新大小 / 修改时间写回文件列表项 */
function updateLiveMeta(data: LogTail) {
  const file = files.value.find((item) => item.name === liveName.value)
  if (!file) return
  if (typeof data.size === 'number') file.size = data.size
  if (typeof data.mtime === 'number' && data.mtime > 0) file.mtime = data.mtime
}

/** 把一次 tail 增量写进视图（SSE 与轮询共用） */
function applyTailData(data: LogTail, guid: string) {
  if (guid !== tailGuid) return
  if (data.reset) {
    liveText.value = data.content ?? ''
    atBottom.value = true
  } else if (data.content) {
    liveText.value += data.content
  }
  updateLiveMeta(data)
  if (liveText.value.length > MAX_TAIL) {
    // 按整行截断，避免从一行中间切开留下半条记录
    const kept = liveText.value.slice(liveText.value.length - MAX_TAIL)
    const firstNewline = kept.indexOf('\n')
    liveText.value = firstNewline >= 0 ? kept.slice(firstNewline + 1) : kept
    liveTrimmed.value = true
  }
  liveError.value = false
  void nextTick().then(() => {
    if (atBottom.value && liveBox.value) {
      liveBox.value.scrollTop = liveBox.value.scrollHeight
    }
  })
}

async function tick() {
  if (tailing || !pageActive.value || !liveName.value || tab.value !== 'live' || paused.value) return
  const guid = tailGuid
  tailing = true
  try {
    const data = await fetchLogTailPath(liveName.value, guid)
    applyTailData(data, guid)
  } catch {
    if (guid === tailGuid) liveError.value = true
  } finally {
    tailing = false
    scheduleTick()
  }
}

function togglePause() {
  paused.value = !paused.value
  if (paused.value) {
    stopTail()
  } else {
    liveError.value = false
    beginTail()
  }
}

function clearLive() {
  liveText.value = ''
  liveTrimmed.value = false
  scrollToBottom()
}

function onLiveScroll() {
  const box = liveBox.value
  if (!box) return
  atBottom.value = box.scrollTop + box.clientHeight >= box.scrollHeight - 24
}

function scrollToBottom() {
  const box = liveBox.value
  if (!box) return
  atBottom.value = true
  box.scrollTop = box.scrollHeight
}

watch([liveFilter, liveOnlyError], async () => {
  if (!atBottom.value) return
  await nextTick()
  scrollToBottom()
})

/* ---------------- 历史查询 ---------------- */

function resetHistory() {
  history.value = undefined
  historyRecords.value = []
  historyLoaded.value = false
  historyView.value = 'text'
  historyQueryKeyword.value = ''
}

function localMs(value: string): number {
  if (!value) return 0
  const parsed = new Date(value).getTime()
  return Number.isFinite(parsed) ? parsed : 0
}

function historyParams(offset: number) {
  return {
    path: historyName.value,
    keyword: keyword.value.trim(),
    limit: limit.value,
    offset,
    status: statusFilter.value === 'all' ? '' : statusFilter.value,
    method: methodFilter.value === 'all' ? '' : methodFilter.value,
    useRegex: 1,
    since: localMs(sinceLocal.value),
    until: localMs(untilLocal.value)
  }
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** 转义的同时把命中关键词包成 <mark> */
function highlightEscaped(text: string, rx: RegExp | null): string {
  if (!rx) return escapeHtml(text)
  rx.lastIndex = 0
  let result = ''
  let last = 0
  let match: RegExpExecArray | null
  while ((match = rx.exec(text)) !== null) {
    if (match[0].length === 0) {
      rx.lastIndex += 1
      continue
    }
    result += escapeHtml(text.slice(last, match.index))
    result += `<mark class="log-hit">${escapeHtml(match[0])}</mark>`
    last = match.index + match[0].length
    if (!rx.global) break
  }
  result += escapeHtml(text.slice(last))
  return result
}

/** 给 access 行里紧跟请求后的状态码上色（499 / 5xx 红、4xx 黄、3xx 蓝、2xx 绿） */
function colorizeStatus(html: string): string {
  return html.replace(
    /(&quot;\s+)(\d{3})(\s+)/g,
    (_match: string, pre: string, code: string, post: string) => {
      const cls =
        code === '499'
          ? 'status-499'
          : code.startsWith('2')
            ? 'status-2xx'
            : code.startsWith('3')
              ? 'status-3xx'
              : code.startsWith('4')
                ? 'status-4xx'
                : 'status-5xx'
      return `${pre}<span class="status-code ${cls}">${code}</span>${post}`
    }
  )
}

const historyHtml = computed(() => {
  const raw = historyQueryKeyword.value
  let rx: RegExp | null = null
  if (raw) {
    try {
      rx = new RegExp(raw, 'gi')
    } catch {
      rx = null
    }
  }
  return historyRecords.value
    .map((record) => {
      const suffix = sourceSuffix(record.file)
      const label = suffix ? `${suffix}:${record.line}` : String(record.line)
      const number = `<span class="term-ln">${escapeHtml(label.padStart(3, ' '))}</span>`
      return `${number}  ${colorizeStatus(highlightEscaped(record.text, rx))}`
    })
    .join('\n')
})

/** 归档文件相对当前日志的后缀（.1 / .2.gz / -20261201），当前文件返回空串 */
function sourceSuffix(file: string | undefined): string {
  const base = history.value?.file ?? ''
  if (!file || file === base) return ''
  return file.startsWith(base) ? file.slice(base.length) : file
}

const historySpanning = computed(() => (history.value?.sources?.length ?? 1) > 1)

const hasAccessFields = computed(() =>
  historyRecords.value.some((record) => record.fields?.status !== undefined)
)

function formatLogTime(ms: number | undefined): string {
  if (!ms) return ''
  const date = new Date(ms)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

const historyTableRows = computed(() =>
  historyRecords.value.map((record) => {
    const fields = record.fields
    const status = typeof fields?.status === 'number' ? fields.status : null
    const seconds = typeof fields?.requestTime === 'number' ? fields.requestTime : null
    const timeMs = typeof fields?.timeMs === 'number' ? fields.timeMs : undefined
    return {
      line: record.line,
      key: `${record.file ?? ''}:${record.line}`,
      file: record.file ?? history.value?.file ?? '',
      source: sourceSuffix(record.file) || (history.value?.file ?? ''),
      time: formatLogTime(timeMs) || String(fields?.timeText ?? '—'),
      status,
      statusClass: status === null ? '' : `s${Math.floor(status / 100)}`,
      method: String(fields?.method ?? '—'),
      path: String(fields?.path ?? fields?.level ?? '—'),
      timeTaken: seconds === null ? '—' : `${seconds.toFixed(3)} s`,
      slow: seconds !== null && seconds >= 1,
      ip: String(fields?.remoteAddr ?? '—')
    }
  })
)

const historySummary = computed(() => {
  const data = history.value
  if (!data) return ''
  const matched = data.matchedCount ?? historyRecords.value.length
  const scope = data.truncated ? `仅扫描最近 ${data.totalLines} 行` : `共 ${data.totalLines} 行`
  const cross = (data.sources?.length ?? 1) > 1 ? `跨 ${data.sources?.length} 个轮转文件 · ` : ''
  return `${cross}匹配 ${matched} 条 · 已显示 ${historyRecords.value.length} 条（${scope}）`
})

async function openHistory() {
  if (!historyName.value) {
    ElMessage.warning('请选择日志文件')
    return
  }
  historyLoading.value = true
  try {
    const data = await queryLogHistory(historyParams(0))
    history.value = data
    historyRecords.value = data.records ?? []
    historyQueryKeyword.value = keyword.value.trim()
    historyLoaded.value = true
    await nextTick()
    if (historyBox.value) historyBox.value.scrollTop = 0
  } catch (error) {
    ElMessage.error((error as Error).message || '查询失败')
    resetHistory()
  } finally {
    historyLoading.value = false
  }
}

/** 筛选条件变化时，如果已经查过就自动按新条件重查 */
function applyHistoryFilters() {
  if (historyName.value && historyLoaded.value && !historyLoading.value) void openHistory()
}

async function loadEarlier() {
  if (!historyName.value || historyLoading.value || historyLoadingMore.value) return
  historyLoadingMore.value = true
  try {
    const data = await queryLogHistory(historyParams(historyRecords.value.length))
    const earlier = data.records ?? []
    if (earlier.length) historyRecords.value = [...earlier, ...historyRecords.value]
    history.value = data
  } catch (error) {
    ElMessage.error((error as Error).message || '加载失败')
  } finally {
    historyLoadingMore.value = false
  }
}

onMounted(refreshFiles)

onActivated(() => {
  pageActive.value = true
  if (!activatedOnce) {
    activatedOnce = true
    return
  }
  // 每次切回本页刷新一次文件列表，避免日志文件增减后仍显示旧列表
  void refreshFiles()
  if (tab.value === 'live' && !paused.value && liveName.value) {
    if (!tailGuid) startTail(true)
    else if (!tailRunning()) beginTail()
  }
})

onDeactivated(() => {
  pageActive.value = false
  stopTail()
})
onBeforeUnmount(() => {
  pageActive.value = false
  stopTail()
})
</script>

<style scoped lang="scss">
.log-page {
  display: flex;
  flex: 1;
  gap: 16px;
  min-height: 0;
  height: 100%;
}

.panel {
  background: var(--app-card, #fff);
  border: 1px solid var(--app-line, #e5e9f0);
  border-radius: 14px;
}

.log-card {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.log-loading {
  position: relative;
  flex: 1;
  min-height: 220px;
}

.log-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  min-height: 240px;
  padding: 20px;
}

.log-empty-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text);
}

.log-empty-desc {
  max-width: 420px;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-2);
}

/* ---------------- 顶部目录信息条 ---------------- */
.catalog {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.catalog-label {
  font-size: 12.5px;
  color: var(--muted, #667085);
  white-space: nowrap;
}

.path-chip {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  height: 28px;
  padding: 0 4px 0 10px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  color: var(--sub, #475467);
  background: #fff;
  border: 1px solid #e4e9f0;
  border-radius: 7px;
}

.path-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.copy-btn {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  color: var(--faint, #98a2b3);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;

  &:hover {
    color: var(--indigo, #4f46e5);
    background: var(--indigo-weak, #eef2ff);
  }
}

.catalog-right {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

/* ---------------- 工作台 ---------------- */
.workbench {
  display: flex;
  flex: 1;
  gap: 16px;
  min-width: 0;
  min-height: 0;
}

/* 左侧文件列表 */
.rail {
  display: flex;
  flex: none;
  flex-direction: column;
  width: 230px;
  overflow: hidden;
  background: var(--app-card, #fff);
  border: 1px solid var(--app-line, #e5e9f0);
  border-radius: var(--radius, 12px);
}

.rail-head {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  border-bottom: 1px solid var(--app-line, #e5e9f0);
}

.rail-title {
  font-size: 13px;
  font-weight: 600;
  color: #1f2937;
}

.count-pill {
  padding: 0 6px;
  font-size: 11px;
  font-weight: 400;
  line-height: 18px;
  color: var(--el-text-color-secondary, #909399);
  background: var(--app-bg, #f5f7fa);
  border-radius: 9px;
}

.rail-refresh {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  height: 24px;
  padding: 0 4px;
  font: inherit;
  font-size: 11.5px;
  color: var(--indigo, #4f46e5);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;

  &:hover:not(:disabled) {
    background: var(--indigo-weak, #eef2ff);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.5;
  }

  svg {
    width: 12px;
    height: 12px;
  }
}

.rail-search {
  position: relative;
  flex: none;
  margin: 10px 12px 8px;

  svg {
    position: absolute;
    top: 9px;
    left: 10px;
    color: var(--faint, #98a2b3);
  }

  input {
    width: 100%;
    height: 32px;
    padding: 0 10px;
    font: inherit;
    font-size: 12px;
    color: var(--ink-2, #344054);
    outline: none;
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;

    &::placeholder {
      color: var(--faint, #98a2b3);
    }

    &:focus {
      border-color: rgba(79, 70, 229, 0.5);
      box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
    }
  }
}

.rail-list {
  flex: 1;
  min-height: 0;
  padding: 0 6px 6px;
  overflow: auto;
}

.rail-group {
  padding: 8px 10px 4px;
  font-size: 11px;
  font-weight: 400;
  color: var(--el-text-color-secondary, #909399);
  letter-spacing: 0.04em;
}

.rail-item {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 7px 10px;
  font: inherit;
  font-size: 12px;
  color: var(--app-text-2, #475467);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 7px;
  transition:
    background 0.15s,
    color 0.15s;

  &:hover {
    color: var(--app-text, #344054);
    background: var(--app-subtle, #f9fafb);
  }

  .dot {
    flex: none;
    width: 6px;
    height: 6px;
    background: #94a3b8;
    border-radius: 50%;

    &.access {
      background: #22c55e;
    }

    &.error {
      background: #f59e0b;
    }
  }

  .fname {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    font-size: 12px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .fsize {
    flex: none;
    font-size: 11px;
    color: var(--el-text-color-placeholder, #a8abb2);
  }

  &.active {
    font-weight: 600;
    color: var(--primary, #4f46e5);
    background: var(--primary-soft, #eef2ff);

    .fname {
      font-weight: 600;
      color: var(--primary, #4f46e5);
    }
  }
}

.rail-none {
  padding: 24px 8px;
  font-size: 12px;
  color: var(--faint, #98a2b3);
  text-align: center;
}

.rail-dir {
  display: flex;
  flex: none;
  gap: 4px;
  align-items: center;
  padding: 10px 14px 12px;
  border-top: 1px solid var(--app-line, #e5e9f0);
}

.rail-dir-path {
  display: flex;
  flex: 1;
  gap: 0;
  align-items: center;
  min-width: 0;
  padding: 2px 0;
  font: inherit;
  font-size: 11px;
  color: var(--app-text-2, #475467);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;

  &:hover {
    color: var(--primary, #4f46e5);
  }
}

.rail-dir-edit {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 20px;
  padding: 0;
  font-size: 14px;
  line-height: 1;
  color: var(--primary, #4f46e5);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;

  &:hover {
    background: var(--primary-soft, #eef2ff);
  }
}

.rail-dir-label {
  flex: none;
  font-size: 11px;
  color: var(--el-text-color-secondary, #909399);
  white-space: nowrap;
}

.rail-dir-text {
  flex: 1;
  min-width: 0;
  margin-left: 2px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dir-dialog-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.dir-field-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text, #344054);
}

.dir-dialog-footer {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.dir-dialog-footer .grow {
  flex: 1;
}

/* 右侧工作区 */
.space {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 12px;
}

.space-head {
  display: flex;
  flex: none;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px 10px;
}

.space-title {
  min-width: 0;
}

.file-title {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.file-name {
  font-size: 14px;
  font-weight: 600;
  color: #1f2937;
}

.chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
  border-radius: 999px;

  &.indigo {
    color: #4338ca;
    background: var(--indigo-weak, #eef2ff);
  }

  &.sky {
    color: #0369a1;
    background: #e0f2fe;
  }

  &.amber {
    color: #b45309;
    background: #fffbeb;
  }

  &.gray {
    color: var(--sub, #475467);
    background: #f2f4f7;
  }
}

.file-meta {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  font-size: 11px;
  color: #9ca3af;
  white-space: nowrap;
}

.live-state {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 11px;
  color: #9ca3af;

  .dot {
    width: 6px;
    height: 6px;
    background: #22c55e;
    border-radius: 50%;
  }

  &.is-warn {
    .dot {
      background: #f59e0b;
    }
  }

  &.is-bad {
    .dot {
      background: #ef4444;
    }
  }
}

.mono {
  font-family: ui-monospace, Consolas, monospace;
}

.tabs {
  display: flex;
  flex: none;
  gap: 16px;
  padding: 0 16px;
  font-size: 12px;
  border-bottom: 1px solid #eef1f6;
}

.tab {
  padding: 8px 2px;
  font: inherit;
  font-size: 12px;
  color: #6b7280;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;

  &:hover {
    color: #374151;
  }

  &.active {
    font-weight: 500;
    color: #4f46e5;
    border-bottom-color: #4f46e5;
  }
}

.space-tabs {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 0 22px 10px;
  border-bottom: 1px solid var(--line-soft, #eef1f5);
}

.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  background: #f1f3f8;
  border-radius: 9px;

  button {
    display: inline-flex;
    gap: 6px;
    align-items: center;
    height: 30px;
    padding: 0 16px;
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    color: var(--muted, #667085);
    white-space: nowrap;
    cursor: pointer;
    background: transparent;
    border: 0;
    border-radius: 7px;

    &:hover {
      color: var(--ink-2, #344054);
    }

    &.on {
      font-weight: 600;
      color: var(--indigo, #4f46e5);
      background: #fff;
      box-shadow: 0 1px 3px rgba(16, 24, 40, 0.1);
    }
  }

  &.small {
    padding: 2px;
    border-radius: 8px;

    button {
      height: 26px;
      padding: 0 11px;
      font-size: 12px;
      border-radius: 6px;
    }
  }
}

.actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.btn {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  justify-content: center;
  height: 32px;
  padding: 0 12px;
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-2, #344054);
  white-space: nowrap;
  cursor: pointer;
  background: #fff;
  border: 1px solid #d5dbe6;
  border-radius: 8px;

  &:hover:not(:disabled) {
    background: #f8fafc;
    border-color: #c5cedc;
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }

  svg {
    flex: none;
    width: 14px;
    height: 14px;
  }

  &.small {
    height: 30px;
    padding: 0 10px;
    font-size: 12.5px;
    border-radius: 7px;
  }

  &.primary {
    font-weight: 600;
    color: #fff;
    background: var(--indigo, #4f46e5);
    border-color: var(--indigo, #4f46e5);

    &:hover:not(:disabled) {
      background: #4338ca;
      border-color: #4338ca;
    }
  }
}

.space-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
}

.toolbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 14px 16px 12px;
}

.history-toolbar {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px 12px;
}

.filter-toggle {
  gap: 5px;
  color: var(--sub, #475467);

  .chev {
    width: 11px;
    height: 11px;
    color: var(--faint, #98a2b3);
    transition: transform 0.15s ease;

    &.open {
      transform: rotate(180deg);
    }
  }

  &.on {
    color: var(--indigo, #4f46e5);
    background: var(--indigo-weak, #eef2ff);
    border-color: rgba(79, 70, 229, 0.3);
  }
}

.filter-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  font-size: 10.5px;
  font-weight: 700;
  color: #fff;
  background: var(--indigo, #4f46e5);
  border-radius: 8px;
}

.qrow.filters {
  padding-top: 8px;
  border-top: 1px dashed #e3e9f1;
}

.grow {
  flex: 1;
}

.meta {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  color: var(--muted, #667085);
  white-space: nowrap;
}

.warn-tip {
  font-size: 12px;
  color: #b45309;
  white-space: nowrap;
}

/* 实时筛选条 */
.filterbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: center;
  padding: 8px 10px;
  background: #f8fafc;
  border: 1px solid var(--line-soft, #eef1f5);
  border-radius: 10px;
}

.search-box {
  position: relative;
  width: 240px;

  svg {
    position: absolute;
    top: 8px;
    left: 9px;
    color: var(--faint, #98a2b3);
  }

  input {
    width: 100%;
    height: 30px;
    padding: 0 28px 0 30px;
    font: inherit;
    font-size: 12.5px;
    color: var(--ink-2, #344054);
    outline: none;
    background: #fff;
    border: 1px solid #dfe5ee;
    border-radius: 7px;

    &::placeholder {
      color: var(--faint, #98a2b3);
    }

    &:focus {
      border-color: rgba(79, 70, 229, 0.55);
      box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
    }
  }

  &.wide {
    width: 280px;
  }
}

.box-clear {
  position: absolute;
  top: 4px;
  right: 5px;
  width: 22px;
  height: 22px;
  padding: 0;
  font-size: 15px;
  line-height: 1;
  color: var(--faint, #98a2b3);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;

  &:hover {
    color: var(--ink-2, #344054);
    background: #f1f4f8;
  }
}

.ck {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 12.5px;
  color: var(--sub, #475467);
  white-space: nowrap;
  cursor: pointer;
  user-select: none;

  .box {
    display: grid;
    flex: none;
    place-items: center;
    width: 15px;
    height: 15px;
    background: #fff;
    border: 1px solid #cfd5df;
    border-radius: 4px;

    svg {
      display: none;
      width: 10px;
      height: 10px;
    }

    &.on {
      background: var(--indigo, #4f46e5);
      border-color: var(--indigo, #4f46e5);

      svg {
        display: block;
      }
    }
  }
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* 终端 */
.terminal-wrap {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;
  margin: 0 12px;
}

.terminal {
  flex: 1;
  min-height: 0;
  padding: 12px 16px;
  overflow: auto;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
  color: #cbd5e1;
  white-space: pre;
  word-break: normal;
  background: #0f172a;
  border-radius: 10px;
}

.terminal.wrap {
  white-space: pre-wrap;
  word-break: break-all;
}

:deep(.term-ln) {
  display: inline-block;
  min-width: 32px;
  margin-right: 14px;
  color: #526175;
  text-align: right;
  user-select: none;
}

:deep(.log-ln) {
  color: #5f7189;
  user-select: none;
}

:deep(.log-hit) {
  padding: 0 1px;
  color: #fde68a;
  background: rgba(250, 204, 21, 0.26);
  border-radius: 2px;
}

:deep(.status-code.status-2xx) {
  color: #4ade80;
}

:deep(.status-code.status-3xx) {
  color: #60a5fa;
}

:deep(.status-code.status-4xx) {
  color: #fbbf24;
}

:deep(.status-code.status-5xx),
:deep(.status-code.status-499) {
  color: #f87171;
}

.terminal-empty {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: center;
  justify-content: center;
  color: #8b98ab;
  text-align: center;
  pointer-events: none;

  .te-title {
    font-size: 13px;
    font-weight: 600;
    color: #b6c2d4;
  }

  p {
    max-width: 360px;
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
  }
}

.history-wrap .terminal-empty {
  color: #98a2b3;

  .te-title {
    color: #475467;
  }
}

.to-bottom {
  position: absolute;
  right: 16px;
  bottom: 16px;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.28);
}

.log-footer {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px 12px;
  font-size: 11px;
  color: #9ca3af;
}

/* 历史查询条件面板 */
.qbar {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  background: #f8fafc;
  border: 1px solid var(--line-soft, #eef1f5);
  border-radius: 10px;
}

.qrow {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  align-items: center;
}

.lbl {
  font-size: 12px;
  color: var(--muted, #667085);
  white-space: nowrap;
}

.sel {
  height: 30px;
  padding: 0 26px 0 10px;
  font: inherit;
  font-size: 12.5px;
  color: var(--ink-2, #344054);
  white-space: nowrap;
  appearance: none;
  cursor: pointer;
  background-color: #fff;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath d='M2.5 4.5L6 8l3.5-3.5' fill='none' stroke='%2398a2b3' stroke-width='1.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 8px center;
  border: 1px solid #dfe5ee;
  border-radius: 7px;

  &:focus {
    border-color: rgba(79, 70, 229, 0.55);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
    outline: none;
  }

  &.status {
    width: 148px;
  }

  &.method {
    width: 108px;
  }

  &.limit {
    width: 128px;
  }
}

.timein {
  width: 172px;
  height: 30px;
  padding: 0 8px;
  font: inherit;
  font-size: 12px;
  color: var(--ink-2, #344054);
  background: #fff;
  border: 1px solid #dfe5ee;
  border-radius: 7px;

  &:focus {
    border-color: rgba(79, 70, 229, 0.55);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1);
    outline: none;
  }
}

/* 结构化表格（浅色） */
.table-wrap {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e8ecf2;
  border-radius: 10px;
}

.logtbl {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: 12.5px;

  th {
    padding: 9px 12px;
    font-size: 12px;
    font-weight: 600;
    color: var(--muted, #667085);
    text-align: left;
    white-space: nowrap;
    background: #f8fafc;
    border-bottom: 1px solid #e8ecf2;
  }

  td {
    padding: 8px 12px;
    color: var(--ink-2, #344054);
    vertical-align: middle;
    border-bottom: 1px solid #f1f4f8;
  }

  tbody tr:last-child td {
    border-bottom: 0;
  }

  tbody tr:hover td {
    background: #f8faff;
  }

  th:nth-child(1) {
    width: 162px;
  }

  th:nth-child(2) {
    width: 66px;
  }

  th:nth-child(3) {
    width: 70px;
  }

  th:nth-child(5) {
    width: 92px;
  }

  th:nth-child(6) {
    width: 132px;
  }
}

.time-col {
  font-size: 12px;
  color: var(--muted, #667085);
  white-space: nowrap;
}

.st {
  display: inline-block;
  min-width: 38px;
  padding: 1px 7px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11.5px;
  font-weight: 600;
  text-align: center;
  border-radius: 5px;

  &.s2 {
    color: #15803d;
    background: #ecfdf3;
  }

  &.s3 {
    color: #1d4ed8;
    background: #eff6ff;
  }

  &.s4 {
    color: #b45309;
    background: #fffbeb;
  }

  &.s5 {
    color: #b91c1c;
    background: #fef2f2;
  }
}

.slow {
  font-weight: 600;
  color: #b45309;
}

.method {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11.5px;
  font-weight: 600;
  color: #4338ca;
}

.path {
  overflow: hidden;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  color: #1f2937;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ip {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  color: var(--muted, #667085);
}

.logtbl .src-col {
  width: 110px;
}

.logtbl .src {
  overflow: hidden;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: var(--muted, #667085);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.range-hint {
  font-size: 11px;
  color: var(--faint, #98a2b3);
}

.tfoot {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding-top: 2px;
}

.muted {
  color: var(--faint, #98a2b3);
}
</style>
