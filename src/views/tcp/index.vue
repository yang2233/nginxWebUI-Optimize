<template>
  <div class="page tcp-page">
    <ProTable
      ref="tableRef"
      title="四层代理"
      desc="TCP/UDP 四层转发（nginx stream）"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无四层代理"
      @selection-change="onSelectionChange"
      @row-click="openEdit"
    >
      <template #toolbar>
        <el-button size="small" :loading="checkingPorts" @click="checkPorts">端口检测</el-button>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">
          删除所选
        </el-button>
        <el-button size="small" type="primary" @click="openCreate">新增代理</el-button>
      </template>

      <template #name="{ row }">
        <div class="name-cell">
          <div class="name-main">
            <span class="cell-strong" :title="row.descr || '未命名代理'">{{ row.descr || '未命名代理' }}</span>
          </div>
        </div>
      </template>

      <template #listen="{ row }">
        <span v-if="listenItems(row).length" class="port-chips">
          <span
            v-for="item in listenItems(row)"
            :key="item.address"
            class="port-chip"
            :class="Number(row.proxyType) === 2 ? 'is-udp' : 'is-tcp'"
            :title="`监听地址 ${item.address}`"
          >
            <span class="port-number">{{ item.port }}</span>
            <span class="port-sep">/</span>
            <span class="port-protocol">{{ protocolLabel(row.proxyType) }}</span>
          </span>
        </span>
        <span v-else class="muted">—</span>
      </template>

      <template #target="{ row }">
        <span v-if="targetName(row)" class="target-pill" :title="targetName(row)">
          <span class="target-arrow" aria-hidden="true">→</span>
          {{ targetName(row) }}
        </span>
        <span v-else class="muted">未选择</span>
      </template>

      <template #enable="{ row }">
        <el-switch
          :model-value="isEnabled(row.enable)"
          :aria-label="`${row.descr || row.listen || '四层代理'} 启用状态`"
          size="small"
          @change="(value: string | number | boolean) => toggleEnable(row, Boolean(value))"
        />
      </template>

      <template #updated="{ row }">
        <span class="muted">{{ formatTime(row.updateTime) }}</span>
      </template>

      <template #actions="{ row }">
        <div class="row-actions">
          <button class="row-action" type="button" title="编辑" aria-label="编辑" @click.stop="openEdit(row)">
            <el-icon><Edit /></el-icon>
          </button>
          <button class="row-action danger" type="button" title="删除" aria-label="删除" @click.stop="removeOne(row)">
            <el-icon><Delete /></el-icon>
          </button>
        </div>
      </template>

      <template #empty-action>
        <el-button size="small" type="primary" @click="openCreate">新增四层代理</el-button>
      </template>
    </ProTable>

    <PortCheckDialog v-model="portVisible" :result="portResult" />

    <el-dialog
      v-model="visible"
      :title="editingId ? '编辑四层代理' : '新增四层代理'"
      width="min(1200px, 96vw)"
      top="4vh"
      class="tcp-dialog"
      :close-on-click-modal="false"
      :before-close="beforeDialogClose"
    >
      <ViewModeTabs v-model="viewMode" :tabs="VIEW_MODE_TABS" aria-label="界面布局" />

      <div
        v-loading="loadingDetail"
        element-loading-text="正在加载配置详情…"
        class="edit-layout"
        :class="`view-${viewMode}`"
      >
        <div class="edit-main">
          <el-form label-position="top" class="edit-form">
            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">基础信息</span>
              </div>
              <div class="sec-body">
                <el-form-item label="名称 / 备注" :error="errors.descr">
                  <el-input
                    v-model="form.descr"
                    maxlength="100"
                    placeholder="例如：MySQL 3306 转发"
                    @input="clearError('descr')"
                  />
                </el-form-item>
                <el-form-item label="监听绑定" :error="errors.proxyType || errors.listen || errors.listenIp">
                  <ListenBindingsEditor
                    v-model="bindings"
                    mode="tcp"
                    :udp-allowed="udpSupported"
                  />
                  <div v-if="!udpSupported" class="field-hint">
                    Windows 版 nginx 不支持 UDP 代理，请改用 TCP 或部署到 Linux 环境。
                  </div>
                  <div class="listen-option">
                    <el-switch v-model="form.reuseport" size="small" aria-label="端口复用 reuseport" />
                    <span class="listen-option-label">端口复用 reuseport</span>
                    <HintTip title="端口复用 reuseport" :width="380">
                      每个 listen 追加 reuseport；多 worker 时建议开启，UDP 尤其需要；Windows 等不支持平台自动忽略。
                    </HintTip>
                  </div>
                </el-form-item>
                <el-form-item label="目标负载均衡" :error="errors.proxyUpstreamId">
                  <el-select
                    v-model="form.proxyUpstreamId"
                    filterable
                    clearable
                    placeholder="选择 TCP/UDP 类型的负载均衡"
                    style="width: 100%"
                    @change="clearError('proxyUpstreamId')"
                  >
                    <el-option
                      v-for="up in streamUpstreams"
                      :key="String(up.id)"
                      :label="up.descr || up.name || String(up.id)"
                      :value="String(up.id)"
                    />
                  </el-select>
                  <div v-if="!streamUpstreams.length" class="field-hint">
                    还没有 TCP/UDP 类型的负载均衡，请先到「负载均衡」页创建。
                  </div>
                </el-form-item>
                <el-form-item label="PROXY protocol">
                  <el-switch v-model="proxyProtocolOn" :disabled="form.proxyType === 2" />
                  <div v-if="form.proxyType === 2" class="field-hint">
                    UDP 不支持 PROXY protocol。
                  </div>
                </el-form-item>
                <el-form-item v-if="form.proxyType === 2" :error="errors.proxyResponses">
                  <template #label>
                    响应报文数
                    <HintTip title="proxy_responses" :width="380">
                      proxy_responses：每个客户端报文期望收到的响应数，达到后结束 UDP 会话；会同步到下方参数表。
                    </HintTip>
                  </template>
                  <el-input
                    v-model="udpResponses"
                    inputmode="numeric"
                    placeholder="留空不限制，例如 DNS 可填 1"
                    @input="clearError('proxyResponses')"
                  />
                </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">IP 访问控制</span>
                <div class="sec-switch">
                  <el-switch v-model="accessEnabled" aria-label="启用 IP 访问控制" />
                </div>
              </div>
              <div v-if="accessEnabled" class="sec-body">
                <el-form-item label="访问模式">
                  <el-select v-model="form.denyAllow" style="width: 100%" @change="normalizeAccess">
                    <el-option label="黑名单（拒绝名单内 IP）" :value="1" />
                    <el-option label="白名单（只允许名单内 IP）" :value="2" />
                    <el-option label="黑白名单（先允许白名单，再拒绝黑名单）" :value="3" />
                  </el-select>
                </el-form-item>
                <el-form-item v-if="showDeny" label="黑名单" :error="errors.denyId">
                  <el-select
                    v-model="form.denyId"
                    clearable
                    filterable
                    placeholder="选择黑名单"
                    style="width: 100%"
                    @change="clearError('denyId')"
                  >
                    <el-option
                      v-for="row in denyLists"
                      :key="String(row.id)"
                      :label="String(row.name ?? '')"
                      :value="String(row.id)"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item v-if="showAllow" label="白名单" :error="errors.allowId">
                  <el-select
                    v-model="form.allowId"
                    clearable
                    filterable
                    placeholder="选择白名单"
                    style="width: 100%"
                    @change="clearError('allowId')"
                  >
                    <el-option
                      v-for="row in denyLists"
                      :key="String(row.id)"
                      :label="String(row.name ?? '')"
                      :value="String(row.id)"
                    />
                  </el-select>
                </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">日志</span>
                <HintTip title="日志" :width="460">
                  每个 TCP/UDP 代理单独记录日志，不写全局 Stream 日志；文件名会按监听端口加前缀，TCP / UDP 分别使用 _tcp / _udp。
                  清空后保存会恢复默认；访问日志填 off 可关闭访问日志。
                </HintTip>
              </div>
              <div class="sec-body">
                <el-form-item label="访问日志" :error="errors.accessLog">
                  <el-input
                    v-model="form.accessLog"
                    :placeholder="defaultAccessLog"
                    @input="clearError('accessLog')"
                    @blur="normalizeLogField('access')"
                  />
                </el-form-item>
                <el-form-item label="错误日志" :error="errors.errorLog">
                  <el-input
                    v-model="form.errorLog"
                    :placeholder="defaultErrorLog"
                    @input="clearError('errorLog')"
                    @blur="normalizeLogField('error')"
                  />
                </el-form-item>
                <div v-if="logParamOverrides.length" class="field-hint log-override-hint">
                  Server 级参数中已有 {{ logParamOverrides.join(' / ') }}，对应日志以参数表为准。
                </div>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">Server 级参数</span>
                <span class="sec-count">{{ serverParams.length }}</span>
                <HintTip title="Server 级参数" :width="480">
                  Server 级参数只用于当前代理的覆盖配置；未填写的超时、缓冲等参数继承「全局参数 → Stream」中的设置，未设置时使用 nginx 默认值。
                  <template v-if="form.proxyType === 2">
                    UDP 可按需添加 proxy_timeout（会话空闲超时）或 proxy_buffer_size（单报文缓冲）；
                    proxy_connect_timeout、tcp_nodelay 对 UDP 无效。
                  </template>
                </HintTip>
              </div>
              <div class="sec-body">
                <ParamTable
                  v-model="serverParams"
                  plain
                  show-position
                  :templates="serverTemplates"
                >
                  <template #footer-actions>
                    <el-button size="small" type="primary" plain @click="openParamImport">
                      导入配置
                    </el-button>
                  </template>
                </ParamTable>
              </div>
            </section>
          </el-form>
        </div>

        <ProxyPreviewPanel
          :preview="preview"
          :loading="previewLoading"
          :error="previewError"
          @refresh="loadPreview"
          @copy="copyPreview"
        />
      </div>

      <template #footer>
        <el-button @click="requestClose">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>

    <ConfigImportDialog
      v-model="paramImportVisible"
      title="导入参数"
      context="template"
      :existing-names="paramExisting"
      :existing-rows="serverParams"
      @import="importParams"
    />
  </div>
</template>

<script setup lang="ts">
import {
  computed,
  nextTick,
  onActivated,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  reactive,
  ref,
  watch
} from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Edit } from '@element-plus/icons-vue'
import { storeToRefs } from 'pinia'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import HintTip from '@/components/HintTip.vue'
import ParamTable, { type ParamRow } from '@/components/ParamTable.vue'
import TagInput from '@/components/TagInput.vue'
import ListenBindingsEditor from '@/components/ListenBindingsEditor.vue'
import ConfigImportDialog from '@/components/ConfigImportDialog.vue'
import PortCheckDialog from '@/components/PortCheckDialog.vue'
import ViewModeTabs from '@/components/ViewModeTabs.vue'
import ProxyPreviewPanel from '@/components/ProxyPreviewPanel.vue'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { mergeParsedParams } from '@/composables/useParamImport'
import { useProxyPreview } from '@/composables/useProxyPreview'
import { usePortCheck } from '@/composables/usePortCheck'
import { useProxyMetaStore } from '@/stores/proxyMeta'
import type { ParsedParamRow } from '@/api/conf'
import {
  deleteServer,
  fetchServerDetail,
  fetchServerPage,
  previewServer,
  saveServer,
  setServerEnable,
  testServerPorts,
  type ServerModel,
  type ServerPreview
} from '@/api/server'
import { fetchHealth } from '@/api/system'
import { copyText } from '@/utils/clipboard'
import {
  bindingsFromLegacy,
  parseListenBindings,
  serializeListenBindings,
  summarizeBindings,
  type ListenBinding
} from '@/utils/listen'
import { formatTime } from '@/utils/format'
import {
  isEnabledValue as isEnabled,
  joinListen,
  listenItems,
  normalizePort,
  parseListenPorts,
  splitListen,
  validatePort
} from '@/utils/proxy'

const VIEW_MODE_TABS = [
  { label: '配置视图', value: 'config' },
  { label: '分屏视图', value: 'both' },
  { label: '预览视图', value: 'preview' }
]

const tableRef = ref<{ reload: () => void }>()
const selection = ref<Row[]>([])
const {
  checking: checkingPorts,
  visible: portVisible,
  result: portResult,
  check: checkPorts
} = usePortCheck(() => testServerPorts('1,2'))
const visible = ref(false)
const loadingDetail = ref(false)
const saving = ref(false)
const editingId = ref<string>()
const viewMode = ref<'config' | 'both' | 'preview'>('config')
const errors = reactive<Record<string, string>>({})
const serverParams = ref<ParamRow[]>([])
const paramImportVisible = ref(false)
const paramExisting = ref<string[]>([])
const meta = useProxyMetaStore()
const { templates, denyLists, streamUpstreams } = storeToRefs(meta)
const formDirty = ref(false)
const dirtyReady = ref(false)
const udpSupported = ref(true)
let activatedOnce = false

const form = reactive({
  id: undefined as string | undefined,
  proxyType: 1,
  listen: '9000',
  listenJson: '',
  descr: '',
  proxyUpstreamId: '',
  proxyProtocol: 0,
  reuseport: true,
  accessLog: '',
  errorLog: '',
  denyAllow: 0,
  denyId: '',
  allowId: '',
  enable: true
})

const columns: ProColumn[] = [
  { key: 'name', label: '名称 / 备注', slot: 'name', minWidth: 240 },
  { key: 'listen', label: '监听端口 / 协议', slot: 'listen', width: 170 },
  { key: 'target', label: '目标负载均衡', slot: 'target', minWidth: 240 },
  { key: 'updated', label: '更新时间', slot: 'updated', minWidth: 150 },
  { key: 'enable', label: '状态', slot: 'enable', width: 80, align: 'center' },
  { key: 'actions', label: '操作', slot: 'actions', width: 100, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '备注 / 监听 / 上游', width: 240 }
]

const PROXY_RESPONSES = 'proxy_responses'

function stripUdpOnlyParams(rows: ParamRow[]): ParamRow[] {
  return rows.filter((row) => String(row.name ?? '').trim() !== PROXY_RESPONSES)
}

const serverTemplates = computed(() => {
  const wanted = form.proxyType === 2 ? 'server2' : 'server1'
  return templates.value.filter((item) => !item.def || item.def === wanted)
})

const bindings = computed<ListenBinding[]>({
  get: () => {
    const parsed = parseListenBindings(form.listenJson)
    if (parsed.length) return parsed
    return bindingsFromLegacy({
      listen: form.listen ?? '',
      ssl: 0,
      kind: 'http'
    }).map((item) => ({ ...item, udp: Number(form.proxyType) === 2 ? 1 : 0 }))
  },
  set: (list) => {
    const normalized = list.map((item) => ({
      ip: item.ip.trim(),
      port: item.port.trim(),
      ssl: 0,
      udp: item.udp ? 1 : 0
    }))
    form.listenJson = serializeListenBindings(normalized)
    form.listen = summarizeBindings(normalized).listen
    form.proxyType = normalized.some((item) => item.udp) ? 2 : 1
    clearError('listen')
    clearError('listenIp')
  }
})

const LOG_ACCESS_SUFFIX = 'nginxwebui_stream buffer=32k flush=5s'
const AUTO_ACCESS_LOG_RE = /^logs\/(?:\d+_)?(?:tcp|udp)_access\.log nginxwebui_stream buffer=32k flush=5s$/
const AUTO_ERROR_LOG_RE = /^logs\/(?:\d+_)?(?:tcp|udp)_error\.log warn$/

const logProtocol = computed(() => (Number(form.proxyType) === 2 ? 'udp' : 'tcp'))
const logPort = computed(() => (bindings.value[0]?.port ?? '').split('-')[0].trim())
const defaultAccessLog = computed(
  () => `logs/${logProtocol.value}_access.log ${LOG_ACCESS_SUFFIX}`
)
const defaultErrorLog = computed(() => `logs/${logProtocol.value}_error.log warn`)

/** 日志文件名按监听端口加前缀，和后端 _log_with_port 规则一致 */
function applyLogPort(value: string, port: string): string {
  const text = value.trim()
  if (!text || !port) return text
  const space = text.indexOf(' ')
  const path = space >= 0 ? text.slice(0, space) : text
  const options = space >= 0 ? text.slice(space + 1) : ''
  if (path === 'off' || path === 'stderr' || path === 'stdout' || path.startsWith('syslog:')) {
    return text
  }
  const normalized = path.replace(/\\/g, '/')
  const slash = normalized.lastIndexOf('/')
  const parent = slash >= 0 ? normalized.slice(0, slash) : ''
  let name = slash >= 0 ? normalized.slice(slash + 1) : normalized
  name = name.replace(/^\d+_/, '')
  const nextPath = `${parent ? `${parent}/` : ''}${port}_${name}`
  return options ? `${nextPath} ${options}` : nextPath
}

/** 监听端口或协议变化时更新日志：自动默认值跟随切换，自定义文件名只更新端口前缀 */
function refreshLogTargets() {
  const port = logPort.value
  const access = String(form.accessLog ?? '').trim()
  const nextAccess =
    !access || AUTO_ACCESS_LOG_RE.test(access) ? defaultAccessLog.value : access
  form.accessLog = applyLogPort(nextAccess, port)
  const error = String(form.errorLog ?? '').trim()
  const nextError = !error || AUTO_ERROR_LOG_RE.test(error) ? defaultErrorLog.value : error
  form.errorLog = applyLogPort(nextError, port)
}

function normalizeLogField(field: 'access' | 'error') {
  if (field === 'access') {
    form.accessLog = applyLogPort(
      String(form.accessLog ?? '').trim() || defaultAccessLog.value,
      logPort.value
    )
  } else {
    form.errorLog = applyLogPort(
      String(form.errorLog ?? '').trim() || defaultErrorLog.value,
      logPort.value
    )
  }
}

watch([logPort, logProtocol], () => {
  if (visible.value) refreshLogTargets()
})

const logParamOverrides = computed(() =>
  Array.from(
    new Set(
      serverParams.value
        .map((row) => String(row.name ?? '').trim().toLowerCase())
        .filter((name) => name === 'access_log' || name === 'error_log')
    )
  )
)

const proxyProtocolOn = computed({
  get: () => form.proxyProtocol === 1,
  set: (value: boolean) => {
    form.proxyProtocol = value ? 1 : 0
  }
})

// 响应报文数作为 UDP 专用快捷项，实际存储在 Server 级参数表里
const udpResponses = computed<string>({
  get: () => {
    const row = serverParams.value.find((item) => String(item.name ?? '').trim() === PROXY_RESPONSES)
    return String(row?.value ?? '')
  },
  set: (value: string) => {
    const text = String(value ?? '').trim()
    const rows = serverParams.value
    const first = rows.findIndex((item) => String(item.name ?? '').trim() === PROXY_RESPONSES)
    if (!text) {
      for (let i = rows.length - 1; i >= 0; i--) {
        if (String(rows[i].name ?? '').trim() === PROXY_RESPONSES) rows.splice(i, 1)
      }
      return
    }
    if (first >= 0) {
      rows[first].value = text
      for (let i = rows.length - 1; i > first; i--) {
        if (String(rows[i].name ?? '').trim() === PROXY_RESPONSES) rows.splice(i, 1)
      }
    } else {
      rows.push({ name: PROXY_RESPONSES, value: text, position: 0 })
    }
  }
})

const accessEnabled = ref(false)
watch(accessEnabled, (value) => {
  if (!value) {
    form.denyAllow = 0
    form.denyId = ''
    form.allowId = ''
    clearError('denyId')
    clearError('allowId')
  } else if (![1, 2, 3].includes(Number(form.denyAllow ?? 0))) {
    form.denyAllow = 1
  }
})

const showDeny = computed(
  () => accessEnabled.value && [1, 3].includes(Number(form.denyAllow))
)
const showAllow = computed(
  () => accessEnabled.value && [2, 3].includes(Number(form.denyAllow))
)

function protocolLabel(value: unknown): string {
  return Number(value) === 2 ? 'UDP' : 'TCP'
}

function targetName(row: Row): string {
  const items = row.targetItems as { target?: string }[] | undefined
  return items?.[0]?.target || ''
}

function normalizeAccess() {
  if (!showDeny.value) form.denyId = ''
  if (!showAllow.value) form.allowId = ''
}

function clearError(key: string) {
  delete errors[key]
}

function clearErrors() {
  for (const key of Object.keys(errors)) delete errors[key]
}

function parseParams(json?: string): ParamRow[] {
  try {
    const raw = JSON.parse(json || '[]')
    if (!Array.isArray(raw)) return []
    return raw.map((item: Record<string, unknown>) => ({
      name: String(item.name ?? ''),
      value: String(item.value ?? ''),
      position: Number(item.position ?? 0),
      templateValue: item.templateValue ? String(item.templateValue) : undefined,
      templateName: item.templateName ? String(item.templateName) : undefined
    }))
  } catch {
    return []
  }
}

async function loadRows(
  params: { curr: number; limit: number; [key: string]: unknown },
  signal?: AbortSignal
) {
  const result = await fetchServerPage(
    {
      current: params.curr,
      limit: params.limit,
      keywords: String(params.keywords ?? ''),
      proxyType: '1,2'
    },
    signal
  )
  return {
    count: result.count,
    curr: result.curr,
    limit: result.limit,
    records: result.records as unknown as Row[]
  }
}

function reload() {
  tableRef.value?.reload()
}

function onSelectionChange(rows: Row[]) {
  selection.value = rows
}

async function loadMeta(force = false) {
  await Promise.all([meta.ensureLists(force), meta.ensureUpstreams('stream', force)])
}

function resetForm() {
  clearErrors()
  Object.assign(form, {
    id: undefined,
    proxyType: 1,
    listen: '9000',
    listenJson: '',
    descr: '',
    proxyUpstreamId: '',
    proxyProtocol: 0,
    reuseport: true,
    accessLog: '',
    errorLog: '',
    denyAllow: 0,
    denyId: '',
    allowId: '',
    enable: true
  })
  form.accessLog = applyLogPort(defaultAccessLog.value, logPort.value)
  form.errorLog = applyLogPort(defaultErrorLog.value, logPort.value)
  accessEnabled.value = false
  serverParams.value = []
  preview.value = undefined
  previewError.value = ''
}

function fillForm(server: ServerModel, paramJson?: string) {
  const proxyType = Number(server.proxyType ?? 1) || 1
  Object.assign(form, {
    id: server.id,
    proxyType,
    listen: server.listen || '9000',
    listenJson:
      server.listenJson ||
      serializeListenBindings(
        bindingsFromLegacy({ listen: server.listen || '9000', ssl: 0, kind: 'http' }).map((item) => ({
          ...item,
          udp: proxyType === 2 ? 1 : 0
        }))
      ),
    descr: server.descr ?? '',
    proxyUpstreamId: server.proxyUpstreamId ?? '',
    proxyProtocol: proxyType === 2 ? 0 : Number(server.proxyProtocol ?? 0),
    reuseport: server.reuseport === true,
    denyAllow: Number(server.denyAllow ?? 0),
    denyId: server.denyId ?? '',
    allowId: server.allowId ?? '',
    enable: isEnabled(server.enable)
  })
  form.accessLog = applyLogPort(String(server.accessLog || defaultAccessLog.value), logPort.value)
  form.errorLog = applyLogPort(String(server.errorLog || defaultErrorLog.value), logPort.value)
  const parsed = parseParams(paramJson)
  accessEnabled.value = [1, 2, 3].includes(Number(form.denyAllow ?? 0))
  serverParams.value =
    proxyType === 1 ? stripUdpOnlyParams(parsed) : parsed
}

function onProtocolChange() {
  clearError('proxyType')
  clearError('proxyResponses')
  if (Number(form.proxyType) === 1) {
    serverParams.value = stripUdpOnlyParams(serverParams.value)
  } else {
    form.proxyProtocol = 0
  }
}

async function loadCapabilities() {
  try {
    const info = await fetchHealth()
    if (info?.streamUdp === false) udpSupported.value = false
  } catch {
    // 能力接口不可用时保持默认，由后端保存校验兜底
  }
}

function openCreate() {
  editingId.value = undefined
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  void (async () => {
    try {
      await loadMeta()
      formDirty.value = false
    } finally {
      loadingDetail.value = false
      await nextTick()
      dirtyReady.value = true
    }
  })()
}

async function openEdit(row: Row) {
  const id = String(row.id ?? '')
  if (!id) return
  editingId.value = id
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    const [detail] = await Promise.all([fetchServerDetail(id), loadMeta()])
    fillForm(detail.server ?? {}, detail.paramJson)
    formDirty.value = false
  } catch (error) {
    ElMessage.error((error as Error).message || '读取详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    await nextTick()
    dirtyReady.value = true
  }
}

const { preview, previewLoading, previewError, schedulePreview, cancelPreview, loadPreview, copyPreview } =
  useProxyPreview({
    visible,
    viewMode,
    fetch: () =>
      previewServer({
        server: { ...form } as unknown as ServerModel,
        paramJson: JSON.stringify(serverParams.value),
        locations: []
      })
  })

function validate(): string | null {
  clearErrors()
  let first: string | null = null
  const set = (key: string, message: string) => {
    if (!errors[key]) errors[key] = message
    if (!first) first = message
  }
  if (!udpSupported.value && bindings.value.some((item) => item.udp)) {
    set('listen', '当前环境不支持 UDP 代理，请改用 TCP')
  }
  if (
    Number(form.proxyType) === 2 &&
    serverParams.value.some(
      (row) =>
        String(row.name ?? '').trim() === PROXY_RESPONSES &&
        !/^\d+$/.test(String(row.value ?? '').trim())
    )
  ) {
    set('proxyResponses', '响应报文数需填写非负整数')
  }
  const list = bindings.value
  if (!list.length) {
    set('listen', '请至少添加一条监听')
  } else {
    const seen = new Set<string>()
    for (const item of list) {
      const bad = validatePort(item.port)
      if (bad) {
        set('listen', bad)
        break
      }
      const key = `${item.ip}:${item.port}`
      if (seen.has(key)) {
        set('listen', `监听重复：${item.ip || '*' }:${item.port}`)
        break
      }
      seen.add(key)
      if (item.ip) {
        const bare = item.ip.replace(/^\[|\]$/g, '')
        if (/\s/.test(item.ip) || /[;{}]/.test(item.ip)) {
          set('listenIp', '监听 IP 不能包含空格、分号或花括号')
        } else if (!/^[0-9A-Za-z.:-]+$/.test(bare)) {
          set('listenIp', '监听 IP 格式不正确，例如 0.0.0.0 或 [::]')
        }
      }
    }
  }
  if (!form.proxyUpstreamId) set('proxyUpstreamId', '请选择目标负载均衡')
  if (showDeny.value && !form.denyId) set('denyId', '请选择黑名单')
  if (showAllow.value && !form.allowId) set('allowId', '请选择白名单')
  for (const [value, key, label] of [
    [form.accessLog, 'accessLog', '访问日志'],
    [form.errorLog, 'errorLog', '错误日志']
  ] as const) {
    if (/[;{}]/.test(String(value ?? ''))) {
      set(key, `${label}不能包含分号或花括号`)
    }
  }
  return first
}

async function submit() {
  normalizeLogField('access')
  normalizeLogField('error')
  const message = validate()
  if (message) {
    ElMessage.warning(message)
    return
  }
  saving.value = true
  try {
    await saveServer({
      server: { ...form } as unknown as ServerModel,
      paramJson: JSON.stringify(serverParams.value),
      locations: []
    })
    ElMessage.success('已保存，记得到「配置上线」页点一次「上线并重载」让 nginx 生效')
    formDirty.value = false
    visible.value = false
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  } finally {
    saving.value = false
  }
}

function requestClose() {
  if (!formDirty.value) {
    visible.value = false
    return
  }
  ElMessageBox.confirm('当前修改尚未保存，关闭后将丢失。确认关闭？', '放弃修改', {
    type: 'warning',
    confirmButtonText: '放弃修改',
    cancelButtonText: '继续编辑'
  })
    .then(() => {
      formDirty.value = false
      visible.value = false
    })
    .catch(() => undefined)
}

function beforeDialogClose(done: () => void) {
  if (!formDirty.value) {
    done()
    return
  }
  ElMessageBox.confirm('当前修改尚未保存，关闭后将丢失。确认关闭？', '放弃修改', {
    type: 'warning',
    confirmButtonText: '放弃修改',
    cancelButtonText: '继续编辑'
  })
    .then(() => {
      formDirty.value = false
      done()
    })
    .catch(() => undefined)
}

function openParamImport() {
  paramExisting.value = serverParams.value.map((row) => row.name)
  paramImportVisible.value = true
}

function importParams(rows: ParsedParamRow[]) {
  const { added, updated, skipped } = mergeParsedParams(serverParams.value, rows)
  ElMessage.success(
    `已导入 Server 参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

async function toggleEnable(row: Row, value: boolean) {
  try {
    await setServerEnable(String(row.id), value)
    row.enable = value
    ElMessage.success(value ? '已启用' : '已停用')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(
    `确认删除「${row.descr || row.listen}」？`,
    '删除确认',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  try {
    await deleteServer(String(row.id))
    ElMessage.success('已删除')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

async function removeSelected() {
  const rows = [...selection.value]
  if (!rows.length) return
  const confirmed = await ElMessageBox.confirm(
    `确认删除选中的 ${rows.length} 条配置？`,
    '批量删除',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  const result = await batchRemove(
    rows,
    (row) => deleteServer(String(row.id)),
    (row) => String(row.descr || row.listen || '未命名代理'),
    '条配置'
  )
  await reportBatchResult(result, '条配置')
  selection.value = []
  reload()
}

watch(
  [form, serverParams],
  () => {
    if (visible.value && dirtyReady.value) formDirty.value = true
  },
  { deep: true }
)

const previewSignature = computed(() =>
  visible.value && viewMode.value !== 'config'
    ? JSON.stringify([form, serverParams.value])
    : ''
)
watch(previewSignature, (signature, previous) => {
  if (!signature) {
    cancelPreview()
    return
  }
  if (!previous) void loadPreview()
  else schedulePreview()
})

onMounted(() => {
  void loadMeta(true)
  void loadCapabilities()
})

onActivated(() => {
  if (!activatedOnce) {
    activatedOnce = true
    return
  }
  void loadMeta(true)
})

onDeactivated(() => {
  cancelPreview()
  visible.value = false
  paramImportVisible.value = false
})

onBeforeUnmount(() => {
  cancelPreview()
})
</script>

<style scoped lang="scss">
.tcp-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

.name-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.name-main {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.cell-strong {
  font-weight: 600;
}

.port-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.port-chip {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 2px 8px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.4;
  color: #344054;
  white-space: nowrap;
  background: #f2f4f7;
  border: 1px solid #e9ecf1;
  border-radius: 999px;
}

/* TCP / UDP 是四层代理最重要的区分，用柔和彩色胶囊凸显 */
.port-chip.is-tcp {
  color: #1d4ed8;
  background: #eff6ff;
  border-color: #bfdbfe;
}

.port-chip.is-udp {
  color: #6d28d9;
  background: #f5f3ff;
  border-color: #ddd6fe;
}

.port-sep {
  color: #b6c0ce;
}

.port-protocol {
  font-size: 9.5px;
  font-weight: 600;
  color: #667085;
}

.port-chip.is-tcp .port-protocol,
.port-chip.is-udp .port-protocol {
  color: inherit;
}

.port-chip.is-tcp .port-sep,
.port-chip.is-udp .port-sep {
  color: inherit;
  opacity: 0.4;
}

.target-pill {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  max-width: 100%;
  padding: 1px 8px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 11px;
  font-weight: 550;
  line-height: 18px;
  color: #344054;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: #f2f4f7;
  border: 1px solid #e9ecf1;
  border-radius: 999px;
}

.target-arrow {
  flex: none;
  font-weight: 600;
  color: #98a2b3;
}

.row-actions {
  display: flex;
  gap: 2px;
  justify-content: flex-end;
}

.row-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;

  &:hover {
    color: var(--primary);
    background: var(--primary-soft);
  }

  &.danger:hover {
    color: var(--err-ink);
    background: rgba(220, 38, 38, 0.08);
  }
}

:global(.tcp-dialog) {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 8vh);
  max-height: calc(100vh - 8vh);
  margin-bottom: 0 !important;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

:global(.tcp-dialog .el-dialog__header) {
  flex: none;
  padding: 20px 24px;
  margin: 0;
  border-bottom: 1px solid #e5e7eb;
}

:global(.tcp-dialog .el-dialog__title) {
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

:global(.tcp-dialog .el-dialog__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
  overflow: hidden;
}

:global(.tcp-dialog .el-dialog__footer) {
  flex: none;
  padding: 16px 24px;
  border-top: 1px solid #e5e7eb;
}

.edit-layout {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 3fr) minmax(360px, 2fr);
  grid-template-rows: minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
}

.edit-layout.view-config {
  grid-template-columns: 1fr;
}

.edit-layout.view-config .edit-preview {
  display: none;
}

.edit-layout.view-preview {
  grid-template-columns: 1fr;
}

.edit-layout.view-preview .edit-main {
  display: none;
}

.edit-layout.view-preview .edit-preview {
  border-left: 0;
}

.edit-main {
  min-width: 0;
  min-height: 0;
  padding: 24px 26px 28px;
  overflow: auto;
  background: #fff;
}

.edit-form {
  display: flex;
  flex-direction: column;
  gap: 0;

  :deep(.el-form-item) {
    margin-bottom: 18px;
  }

  :deep(.el-form-item__label) {
    padding-bottom: 6px;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.45;
    color: #6b7280;
  }

  :deep(.el-input__wrapper),
  :deep(.el-textarea__inner),
  :deep(.el-select__wrapper) {
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    box-shadow: none !important;
    transition:
      border-color 0.18s ease,
      box-shadow 0.18s ease;
  }

  :deep(.el-input__wrapper),
  :deep(.el-select__wrapper) {
    min-height: 36px;
  }

  :deep(.el-input__wrapper:hover),
  :deep(.el-select__wrapper:hover),
  :deep(.el-textarea__inner:hover) {
    border-color: #d1d5db;
  }

  :deep(.el-input__wrapper.is-focus),
  :deep(.el-select__wrapper.is-focused),
  :deep(.el-textarea__inner:focus) {
    border-color: rgba(79, 70, 229, 0.55);
    box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
  }
}

.form-card {
  padding: 0 0 26px;
  overflow: visible;
  background: transparent;
  border: 0;
  border-radius: 0;

  & + .form-card {
    padding-top: 26px;
    border-top: 1px solid #eef2f6;
  }

  &:last-child {
    padding-bottom: 0;
  }
}

.sec-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 0 0 18px;
  background: transparent;
  border: 0;

  &::before {
    flex: none;
    width: 4px;
    height: 16px;
    content: '';
    background: #4f46e5;
    border-radius: 2px;
  }
}

.sec-title {
  font-size: 15px;
  font-weight: 600;
  color: #101828;
}

.sec-switch {
  display: flex;
  gap: 9px;
  align-items: center;
  margin-left: auto;
}

.sec-count {
  min-width: 22px;
  padding: 2px 8px;
  margin-left: 2px;
  font-size: 11px;
  font-weight: 500;
  color: #667085;
  text-align: center;
  background: #f2f4f7;
  border-radius: 999px;
}

.sec-body {
  padding: 0;
}

.listen-row {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  min-height: 42px;
  width: 100%;
  padding: 3px 12px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.listen-row:hover {
  border-color: #d1d5db;
}

.listen-row:focus-within {
  border-color: rgba(99, 102, 241, 0.55);
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
}

.listen-row.is-error {
  border-color: #f04438;
}

.listen-ip {
  flex: 0 0 200px;
  min-width: 120px;
}

.listen-row :deep(.el-input__wrapper) {
  min-height: 32px;
  padding: 0;
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.listen-row :deep(.el-input__wrapper:hover),
.listen-row :deep(.el-input__wrapper.is-focus) {
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.listen-row :deep(.el-input__inner) {
  height: 32px;
  font-size: 13px;
  color: #1f2937;
  font-variant-numeric: tabular-nums;
}

.listen-row :deep(.el-input__inner::placeholder) {
  font-size: 12px;
  color: #98a2b3;
}

.listen-colon {
  flex: none;
  font-size: 14px;
  color: #98a2b3;
}

.listen-proto-group {
  flex: none;
}

.listen-divider {
  flex: none;
  width: 1px;
  height: 20px;
  background: #d0d5dd;
}

.listen-ports {
  flex: 1;
  min-width: 0;
}

.listen-option {
  display: flex;
  flex-basis: 100%;
  gap: 8px;
  align-items: center;
  width: 100%;
  margin-top: 2px;
}

.listen-option-label {
  font-size: 12px;
  color: #475569;
}

:deep(.el-form-item__label .hint-tip-wrap) {
  margin-left: 4px;
  vertical-align: middle;
}

.field-hint {
  flex-basis: 100%;
  width: 100%;
  margin-top: 4px;
  font-size: 11px;
  color: var(--app-text-3);
}

.edit-preview {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 0;
  overflow: hidden;
  color: #d4d4d4;
  background: #1e1e1e;
  border: 0;
  border-left: 1px solid #333;
}

.pv-hd {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  height: 48px;
  padding: 0 16px;
  background: #252526;
  border-bottom: 1px solid #333;
}

.pv-title {
  font-size: 13px;
  font-weight: 600;
  color: #e6edf7;
}

.pv-live {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 6px;
  font-size: 10px;
  font-weight: 500;
  color: #34d399;
  background: rgba(52, 211, 153, 0.1);
  border: 1px solid rgba(52, 211, 153, 0.2);
  border-radius: 4px;
}

.pv-live-dot {
  width: 5px;
  height: 5px;
  background: #34d399;
  border-radius: 50%;
  animation: pv-pulse 1.8s ease-in-out infinite;
}

@keyframes pv-pulse {
  0%,
  100% {
    opacity: 0.4;
    transform: scale(0.9);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

.pv-hd :deep(.el-button.is-link) {
  padding: 2px 5px;
  font-size: 11px;
  color: #a1a1aa;
}

.pv-hd :deep(.el-button.is-link:hover) {
  color: #fff;
}

.pv-file {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 9px 16px;
  margin: 0;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-bottom: 1px solid #2a2a2a;
}

.pv-code {
  flex: 1;
  min-height: 0;
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  font-family: 'Fira Code', ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
  color: #d4d4d4;
  white-space: pre;
  background: #1e1e1e;
  border-radius: 0;
}

.pv-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding: 24px;
  font-size: 12px;
  color: #71717a;
  text-align: center;
}

.pv-extra {
  flex: none;
  padding: 8px 16px;
  font-size: 11px;
  color: #a1a1aa;
  background: #1e1e1e;
  border-top: 1px solid #333;
}

@media (max-width: 1100px) {
  .edit-layout {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr);
  }

  .edit-layout.view-both {
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  }

  .edit-main {
    padding: 22px 20px;
  }

  .edit-preview {
    min-height: 0;
    border-top: 1px solid #333;
    border-left: 0;
  }
}

@media (max-width: 720px) {
  .edit-layout {
    height: auto;
    min-height: 0;
  }

  .edit-main {
    padding: 20px 16px;
  }

  .listen-row {
    flex-wrap: wrap;
  }

  .listen-ip {
    flex: 1 1 100%;
    width: 100%;
  }

  .edit-preview {
    min-height: 240px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .pv-live-dot {
    animation: none;
  }
}
</style>
