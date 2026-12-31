<template>
  <div class="page forward-page">
    <ProTable
      ref="tableRef"
      title="正向代理"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无正向代理"
      @selection-change="onSelectionChange"
      @row-click="openEdit"
    >
      <template #toolbar>
        <el-button size="small" :loading="checkingPorts" @click="checkPorts">端口检测</el-button>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openCreate">新增代理</el-button>
      </template>

      <template #name="{ row }">
        <div class="name-cell">
          <div class="name-main">
            <span class="cell-strong">{{ row.name || row.listen }}</span>
            <MetaChip v-if="row.passwordId" tone="info">认证</MetaChip>
          </div>
        </div>
      </template>

      <template #listen="{ row }">
        <span v-if="listenItems(row).length" class="port-chips">
          <span
            v-for="item in listenItems(row)"
            :key="item.address"
            class="port-chip"
            :title="`监听地址 ${item.address}`"
          >
            {{ item.port }}
          </span>
        </span>
        <span v-else class="muted">—</span>
      </template>

      <template #https="{ row }">
        <div
          v-if="row.connectEnable"
          class="https-cell"
          :title="`HTTPS 走 CONNECT 隧道；允许目标端口：${row.connectAllow || '443 80'}`"
        >
          <MetaChip tone="success">CONNECT</MetaChip>
          <MetaChip v-for="port in connectPorts(row)" :key="port" mono muted>
            {{ port }}
          </MetaChip>
        </div>
        <span v-else class="muted" title="未开启 CONNECT，正向代理不支持 HTTPS">仅 HTTP</span>
      </template>

      <template #resolver="{ row }">
        <span
          v-if="resolverTokens(row).length"
          class="resolver-chips"
          :title="row.resolver"
        >
          <MetaChip v-for="token in resolverTokens(row)" :key="token" mono>
            {{ token }}
          </MetaChip>
        </span>
        <span v-else class="muted">—</span>
      </template>

      <template #updated="{ row }">
        <span class="muted">{{ formatTime(row.updateTime) }}</span>
      </template>

      <template #status="{ row }">
        <el-switch
          :model-value="isEnabled(row.enable)"
          :aria-label="`${row.name || '正向代理'} 启用状态`"
          size="small"
          @change="(value: string | number | boolean) => toggleEnable(row, Boolean(value))"
        />
      </template>

      <template #actions="{ row }">
        <div class="row-actions">
                      <button class="row-action" type="button" title="编辑" aria-label="编辑" @click.stop="openEdit(row)">
              <el-icon><Edit /></el-icon>
            </button>
                      <button class="row-action" type="button" title="克隆" aria-label="克隆" @click.stop="openClone(row)">
              <el-icon><CopyDocument /></el-icon>
            </button>
                      <button class="row-action danger" type="button" title="删除" aria-label="删除" @click.stop="removeOne(row)">
              <el-icon><Delete /></el-icon>
            </button>
        </div>
      </template>

      <template #empty-action>
        <el-button size="small" type="primary" @click="openCreate">新增正向代理</el-button>
      </template>
    </ProTable>

    <PortCheckDialog v-model="portVisible" :result="portResult" />

    <!-- 编辑弹窗：与反向代理保持一致的固定高度、三态布局和实时预览 -->
    <el-dialog
      v-model="visible"
      :title="dialogTitle"
      width="min(1040px, 96vw)"
      top="4vh"
      class="forward-dialog"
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
                <el-form-item label="监听绑定" :error="errors.listen || errors.listenIp">
                  <ListenBindingsEditor v-model="bindings" :show-ssl="false" fixed-label="HTTP" />
                  <div class="listen-option">
                    <el-switch v-model="form.reuseport" size="small" />
                    <span class="listen-option-label">端口复用 reuseport</span>
                    <HintTip title="端口复用 reuseport" :width="300">
                      每个 listen 指令后追加 reuseport。Windows 等不支持的平台会自动忽略。
                    </HintTip>
                  </div>                </el-form-item>

                <el-form-item label="名称（选填）" :error="errors.name">
                  <el-input
                    v-model="form.name"
                    maxlength="60"
                    placeholder="留空时自动用监听地址命名"
                    @input="clearError('name')"
                  />
                </el-form-item>

                <el-form-item label="备注">
                  <el-input v-model="form.descr" placeholder="选填，会作为注释写入配置" />
                </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">代理设置</span>
              </div>
              <div class="sec-body">
                <div class="dns-row">
                  <el-form-item class="dns-resolver" label="DNS 解析服务器" :error="errors.resolver">
                    <TagInput
                      v-model="resolverList"
                      aria-label="DNS 解析服务器"
                      mono
                      placeholder="输入 DNS 服务器后按回车添加"
                      add-placeholder="+ 添加 DNS 服务器"
                      :normalize="normalizeResolver"
                      :validate="validateResolver"
                      :invalid="Boolean(errors.resolver)"
                      @update:model-value="clearError('resolver')"
                    />
                  </el-form-item>

                  <el-form-item class="dns-field" label="DNS 缓存时间" :error="errors.resolverValid">
                    <div class="number-unit">
                      <el-input-number
                        v-model="form.resolverValid"
                        :min="1"
                        :max="86400"
                        :controls="false"
                      />
                      <span class="number-unit-label">秒</span>
                    </div>
                  </el-form-item>

                  <el-form-item class="dns-field" label="DNS 超时" :error="errors.resolverTimeout">
                    <div class="number-unit">
                      <el-input-number
                        v-model="form.resolverTimeout"
                        :min="1"
                        :max="60"
                        :controls="false"
                      />
                      <span class="number-unit-label">秒</span>
                    </div>
                  </el-form-item>

                  <el-form-item class="dns-field dns-switch" label="禁用 IPv6 解析">
                    <div class="switch-wrap">
                      <el-switch v-model="form.resolverIpv6Off" />
                      <span class="switch-state" :class="{ 'is-on': form.resolverIpv6Off }">
                        {{ form.resolverIpv6Off ? '已开启' : '未开启' }}
                      </span>
                    </div>
                  </el-form-item>
                </div>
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
                        v-for="item in denyOptions"
                        :key="item.value"
                        :label="item.label"
                        :value="item.value"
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
                        v-for="item in denyOptions"
                        :key="item.value"
                        :label="item.label"
                        :value="item.value"
                      />
                    </el-select>
                  </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">用户认证</span>
                <div class="sec-switch">
                  <el-switch v-model="authEnabled" class="auth-switch" />
                </div>
              </div>
              <div v-if="authEnabled" class="sec-body">
                <el-form-item label="用户账号" :error="errors.passwordId">
                  <el-select
                    v-model="form.passwordId"
                    filterable
                    placeholder="选择用户名单里的账号"
                    style="width: 100%"
                    @change="clearError('passwordId')"
                  >
                    <el-option
                      v-for="item in passwordOptions"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    />
                  </el-select>
                </el-form-item>
                <div v-if="!passwordLists.length" class="field-hint">
                  还没有用户账号，先到「访问控制 › 用户名单」添加。
                </div>
              </div>
            </section>
            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">HTTPS / CONNECT</span>
              </div>
              <div class="sec-body">
                <el-form-item>
                  <template #label>
                    <span>启用 CONNECT 隧道</span>
                    <HintTip title="CONNECT 模块" :width="360">
                      CONNECT 隧道需要 nginx 编译 ngx_http_proxy_connect_module 模块；未安装模块时开启会导致
                      nginx -t 校验失败。
                    </HintTip>
                  </template>
                  <el-switch v-model="form.connectEnable" />
                </el-form-item>

                <template v-if="form.connectEnable">
                  <div class="connect-row">
                    <el-form-item label="允许的目标端口" :error="errors.connectAllow">
                      <TagInput
                        v-model="connectAllowList"
                        aria-label="允许的目标端口"
                        mono
                        placeholder="+ 添加端口"
                        add-placeholder="+ 添加端口"
                        :normalize="normalizePort"
                        :validate="validatePort"
                        :invalid="Boolean(errors.connectAllow)"
                        @update:model-value="clearError('connectAllow')"
                      />
                    </el-form-item>
                    <el-form-item label="连接建立超时" :error="errors.connectTimeout">
                      <div class="number-unit">
                        <el-input-number
                          v-model="form.connectTimeout"
                          :min="1"
                          :max="3600"
                          :controls="false"
                        />
                        <span class="number-unit-label">秒</span>
                      </div>
                    </el-form-item>
                    <el-form-item label="数据传输超时" :error="errors.dataTimeout">
                      <div class="number-unit">
                        <el-input-number
                          v-model="form.dataTimeout"
                          :min="1"
                          :max="3600"
                          :controls="false"
                        />
                        <span class="number-unit-label">秒</span>
                      </div>
                    </el-form-item>
                  </div>
                </template>

                <el-form-item label="SSL Server Name（SNI）">
                  <el-switch v-model="form.sslServerName" />
                </el-form-item>

                <el-form-item label="HTTP 版本">
                  <el-select v-model="form.httpVersion" style="width: 100%">
                    <el-option label="HTTP/1.1（推荐）" value="1.1" />
                    <el-option label="HTTP/1.0" value="1.0" />
                  </el-select>
                </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">日志</span>
              </div>
              <div class="sec-body">
                <el-form-item label="访问日志" :error="errors.accessLog">
                  <el-input
                    v-model="form.accessLog"
                    placeholder="logs/proxy_access.log combined buffer=32k flush=5s"
                    @input="clearError('accessLog')"
                    @blur="normalizeLogField('access')"
                  />
                </el-form-item>
                <el-form-item label="错误日志" :error="errors.errorLog">
                  <el-input
                    v-model="form.errorLog"
                    placeholder="logs/proxy_error.log warn"
                    @input="clearError('errorLog')"
                    @blur="normalizeLogField('error')"
                  />
                </el-form-item>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">Server 级参数</span>
                <span class="sec-count">{{ serverParams.length }}</span>
              </div>
              <div class="sec-body">
                <ParamTable
                  v-model="serverParams"
                  plain
                  show-position
                  :templates="serverTemplates"
                  :conflicts="serverParamConflicts"
                >
                  <template #footer-actions>
                    <el-button size="small" type="primary" plain @click="openServerParamImport">
                      导入配置
                    </el-button>
                  </template>
                </ParamTable>
              </div>
            </section>

            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">代理路径 / URI 模式</span>
                <HintTip title="参数说明" :width="400">
                  默认参数已展开，可直接修改或删除；带“前置”的参数会放在 proxy_pass 之前，其余按列表顺序写在后面。
                </HintTip>
              </div>
              <div class="sec-body">
                <div class="location-card">
                  <div class="location-head">
                    <div class="location-box" :class="{ 'is-error': Boolean(errors.path) }">
                      <span class="location-prefix">location</span>
                      <el-input
                        v-model="forwardLocation.path"
                        class="location-path-input"
                        placeholder="/"
                        readonly
                      />
                    </div>
                  </div>
                  <div v-if="errors.path" class="field-error">{{ errors.path }}</div>

                  <div class="proxy-param" :class="{ 'is-error': Boolean(errors.proxyPass) }">
                    <span class="proxy-param-grip" aria-hidden="true" title="proxy_pass 由系统固定生成">
                      <DragGrip />
                    </span>
                    <span class="proxy-param-name">proxy_pass</span>
                    <el-input
                      v-model="forwardLocation.proxyPass"
                      size="small"
                      class="proxy-param-value"
                      placeholder="$scheme://$http_host$request_uri"
                      @input="clearError('proxyPass')"
                    />
                    <span class="proxy-param-pos" title="proxy_pass 固定放在前置参数之后、追加参数之前">
                      <el-select :model-value="0" size="small" disabled>
                        <el-option label="追加" :value="0" />
                      </el-select>
                    </span>
                  </div>
                  <div v-if="errors.proxyPass" class="field-error">{{ errors.proxyPass }}</div>

                  <ParamTable
                    v-model="forwardLocation.params"
                    plain
                    show-position
                    :templates="locationTemplates"
                    :conflicts="locationConflicts(forwardLocation.params)"
                  >
                    <template #footer-actions>
                      <el-button size="small" type="primary" plain @click="openParamImport">
                        导入配置
                      </el-button>
                    </template>
                  </ParamTable>
                </div>

              </div>
            </section>
          </el-form>
        </div>

        <ProxyPreviewPanel
          :preview="preview"
          :loading="previewLoading"
          :error="previewError"
          :file-label="previewFile"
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
      v-model="serverParamImportVisible"
      title="导入 Server 参数"
      context="template"
      :existing-names="serverParamExisting"
      :existing-rows="serverParams"
      @import="importServerParams"
    />

    <ConfigImportDialog
      v-model="paramImportVisible"
      title="导入正向代理参数"
      context="template"
      :existing-names="paramExisting"
      :existing-rows="forwardLocation.params"
      @import="importParamRows"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CopyDocument, Delete, Document, Edit } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import HintTip from '@/components/HintTip.vue'
import ParamTable, { type ParamConflict, type ParamRow } from '@/components/ParamTable.vue'
import DragGrip from '@/components/DragGrip.vue'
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
  splitListen,
  validatePort
} from '@/utils/proxy'
import type { ParsedParamRow } from '@/api/conf'
import {
  deleteForward,
  fetchForwardDetail,
  fetchForwardPage,
  previewForward,
  saveForward,
  setForwardEnable,
  testForwardPorts,
} from '@/api/forward'
import type { ForwardRow } from '@/api/types'

const DEFAULT_RESOLVER = '223.5.5.5 8.8.8.8'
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
} = usePortCheck(testForwardPorts)
const meta = useProxyMetaStore()
const { templates, denyLists, passwordLists } = storeToRefs(meta)

async function loadRows(
  params: { curr: number; limit: number; keywords?: unknown; [key: string]: unknown },
  signal?: AbortSignal
) {
  const page = await fetchForwardPage(
    {
      current: params.curr,
      limit: params.limit,
      keywords: String(params.keywords ?? '')
    },
    signal
  )
  return {
    count: page.count,
    curr: page.curr,
    limit: page.limit,
    records: (page.records ?? []) as unknown as Row[]
  }
}

function reload() {
  tableRef.value?.reload()
}

function onSelectionChange(rows: Row[]) {
  selection.value = rows
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(
    `确认删除「${row.name || row.listen}」？`,
    '删除确认',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  try {
    await deleteForward(String(row.id))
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
    (row) => deleteForward(String(row.id)),
    (row) => String(row.name || row.listen || '未命名代理'),
    '条配置'
  )
  await reportBatchResult(result, '条配置')
  selection.value = []
  reload()
}

/* ---------------- 列表 ---------------- */

const columns: ProColumn[] = [
  { key: 'name', label: '名称', slot: 'name', width: 220 },
  { key: 'listen', label: '监听端口', slot: 'listen', width: 120 },
  { key: 'https', label: 'CONNECT 隧道', slot: 'https', minWidth: 190 },
  { key: 'resolver', label: 'DNS 解析服务器', slot: 'resolver', minWidth: 200 },
  { key: 'updated', label: '更新时间', slot: 'updated', minWidth: 130 },
  { key: 'status', label: '状态', slot: 'status', width: 80 },
  { key: 'actions', label: '操作', slot: 'actions', width: 120, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '名称 / 监听 / DNS / 备注', width: 260 }
]

/** 列表的 CONNECT 允许端口 */
function connectPorts(row: Row): string[] {
  if (!row.connectEnable) return []
  return String(row.connectAllow ?? '')
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

/** DNS 服务器逐个展示；ipv6=off / valid=30s 这类选项不占位置 */
function resolverTokens(row: Row): string[] {
  const tokens = String(row.resolver ?? '')
    .split(/\s+/)
    .map((item) => item.trim())
    .filter(Boolean)
  const servers = tokens.filter((token) => !token.includes('='))
  return servers.length ? servers : tokens
}

async function toggleEnable(row: Row, enable: boolean) {
  try {
    await setForwardEnable(String(row.id), enable)
    ElMessage.success(enable ? '已启用' : '已停用')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
  reload()
}

/* ---------------- 表单状态 ---------------- */

interface ForwardForm {
  id?: string
  name: string
  listen: string
  listenJson: string
  resolver: string
  descr: string
  denyAllow: number
  denyId: string
  allowId: string
  passwordId: string
  enable: boolean
  resolverValid: number
  resolverIpv6Off: boolean
  resolverTimeout: number
  reuseport: boolean
  connectEnable: boolean
  connectAllow: string
  connectTimeout: number
  dataTimeout: number
  sslServerName: boolean
  httpVersion: string
  nextUpstream: string
  nextTries: number
  nextTimeout: number
  accessLog: string
  errorLog: string
}

const DEFAULT_ACCESS_LOG = 'logs/proxy_access.log combined buffer=32k flush=5s'
const DEFAULT_ERROR_LOG = 'logs/proxy_error.log warn'

const form = reactive<ForwardForm>({
  id: undefined,
  name: '',
  listen: '3128',
  listenJson: '',
  resolver: DEFAULT_RESOLVER,
  descr: '',
  denyAllow: 0,
  denyId: '',
  allowId: '',
  passwordId: '',
  enable: true,
  resolverValid: 30,
  resolverIpv6Off: true,
  resolverTimeout: 5,
  reuseport: true,
  connectEnable: false,
  connectAllow: '443 80',
  connectTimeout: 30,
  dataTimeout: 120,
  sslServerName: true,
  httpVersion: '1.1',
  nextUpstream: 'error timeout http_502 http_503',
  nextTries: 2,
  nextTimeout: 10,
  accessLog: DEFAULT_ACCESS_LOG,
  errorLog: DEFAULT_ERROR_LOG
})

const errors = reactive<Record<string, string>>({})
const visible = ref(false)
const loadingDetail = ref(false)
const saving = ref(false)
const cloneMode = ref(false)
const formDirty = ref(false)
const dirtyReady = ref(false)
let activatedOnce = false

interface ForwardLocationDraft {
  path: string
  proxyPass: string
  params: ParamRow[]
}

const forwardLocation = ref<ForwardLocationDraft>({
  path: '/',
  proxyPass: '$scheme://$http_host$request_uri',
  params: []
})
const serverParams = ref<ParamRow[]>([])
const paramImportVisible = ref(false)
const paramExisting = ref<string[]>([])
const serverParamImportVisible = ref(false)
const serverParamExisting = ref<string[]>([])
/** 弹窗布局：配置视图 / 分屏视图 / 预览视图，默认只显示配置 */
const viewMode = ref<'config' | 'both' | 'preview'>('config')

const dialogTitle = computed(() => {
  if (cloneMode.value) return '克隆正向代理'
  return form.id ? '编辑正向代理' : '新增正向代理'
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

/* ---------------- 监听地址 ---------------- */

/** 监听绑定：结构化 listenJson 为唯一数据源，旧列仅作摘要兼容 */
const bindings = computed<ListenBinding[]>({
  get: () => {
    const parsed = parseListenBindings(form.listenJson)
    if (parsed.length) return parsed
    return bindingsFromLegacy({ listen: form.listen ?? '', ssl: 0, kind: 'forward' })
  },
  set: (list) => {
    const normalized = list.map((item) => ({ ip: item.ip.trim(), port: item.port.trim(), ssl: 0 }))
    form.listenJson = serializeListenBindings(normalized)
    form.listen = summarizeBindings(normalized).listen
    clearError('listen')
    clearError('listenIp')
  }
})

/** 日志文件名按监听端口加前缀，和后端 _forward_log_with_port 规则一致 */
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

const logPort = computed(() => (bindings.value[0]?.port ?? '').split('-')[0].trim())

/** 失焦时把日志字段整理成最终形态：空值回默认，文件名补上监听端口前缀 */
function normalizeLogField(field: 'access' | 'error') {
  const port = logPort.value
  if (field === 'access') {
    form.accessLog = applyLogPort(String(form.accessLog ?? '').trim() || DEFAULT_ACCESS_LOG, port)
  } else {
    form.errorLog = applyLogPort(String(form.errorLog ?? '').trim() || DEFAULT_ERROR_LOG, port)
  }
}

// 监听端口变化时，日志文件名前缀跟着切换（off / syslog / 无前缀的自定义名按后端规则处理）
watch(logPort, (port) => {
  if (!visible.value) return
  form.accessLog = applyLogPort(String(form.accessLog ?? '').trim() || DEFAULT_ACCESS_LOG, port)
  form.errorLog = applyLogPort(String(form.errorLog ?? '').trim() || DEFAULT_ERROR_LOG, port)
})

/** DNS 解析服务器：列表展示，表单里仍是空格分隔的字符串 */
const resolverList = computed<string[]>({
  get: () =>
    String(form.resolver ?? '')
      .split(/\s+/)
      .map((item) => item.trim())
      .filter(Boolean),
  set: (values: string[]) => {
    form.resolver = values.join(' ')
  }
})

function normalizeResolver(value: string): string {
  return value.trim()
}

/** 和后端一致：只接受 IP，或 ipv6 / valid / status_zone 这类选项 */
function validateResolver(value: string): string {
  if (value.includes('=')) {
    const [key, ...rest] = value.split('=')
    const option = rest.join('=')
    if (!['ipv6', 'valid', 'status_zone'].includes(key) || !option) {
      return `DNS 选项「${value}」不受支持`
    }
    return ''
  }
  if (value.includes(':')) {
    if (!/^[0-9a-fA-F:]+$/.test(value)) return `DNS 地址「${value}」格式不正确`
    return ''
  }
  if (/^\d{1,3}(\.\d{1,3}){3}$/.test(value)) {
    if (value.split('.').some((part) => Number(part) > 255)) {
      return `DNS 地址「${value}」格式不正确`
    }
    return ''
  }
  return `DNS 地址「${value}」格式不正确；只支持 IP 地址`
}

/** CONNECT 允许的目标端口：列表展示，表单里仍是空格分隔的字符串 */
const connectAllowList = computed<string[]>({
  get: () =>
    String(form.connectAllow ?? '')
      .split(/[\s,]+/)
      .map((item) => item.trim())
      .filter(Boolean),
  set: (values: string[]) => {
    form.connectAllow = values.join(' ')
  }
})

/** 切换访问模式时清掉当前模式用不到的名单 */
function normalizeAccess() {
  if (!showDeny.value) form.denyId = ''
  if (!showAllow.value) form.allowId = ''
}

/** 用户认证：开关只控制是否引用用户名单，账号 id 存在 passwordId 里 */
const authEnabled = ref(false)
watch(authEnabled, (value) => {
  if (!value) form.passwordId = ''
})

/* ---------------- 参数模板与冲突提示 ---------------- */

const locationTemplates = computed(() =>
  templates.value.filter((item) => !item.def || item.def === 'location')
)
const serverTemplates = computed(() =>
  templates.value.filter((item) => !item.def || item.def === 'server')
)

/** Server 级参数与表单自动生成指令同名时的重复提示 */
const serverParamConflicts = computed<Record<string, ParamConflict>>(() => {
  const conflicts: Record<string, ParamConflict> = {}
  const warn = (name: string, message: string) => {
    conflicts[name] = { tone: 'warning', message }
  }
  warn('listen', '与「监听 IP / 端口」自动生成的 listen 重复')
  warn('resolver', '与「DNS 解析服务器」自动生成的 resolver 重复')
  warn('resolver_timeout', '与「DNS 超时」自动生成的 resolver_timeout 重复')
  if (form.connectEnable) {
    warn('proxy_connect', '与 CONNECT 开关自动生成的 proxy_connect 重复')
    warn('proxy_connect_allow', '与「允许的目标端口」自动生成的 proxy_connect_allow 重复')
    warn(
      'proxy_connect_connect_timeout',
      '与「连接建立超时」自动生成的 proxy_connect_connect_timeout 重复'
    )
    warn('proxy_connect_data_timeout', '与「数据传输超时」自动生成的 proxy_connect_data_timeout 重复')
  }
  if (form.sslServerName) {
    warn('proxy_ssl_server_name', '与「SSL Server Name（SNI）」自动生成的 proxy_ssl_server_name 重复')
  }
  warn('proxy_http_version', '与「HTTP 版本」自动生成的 proxy_http_version 重复')
  warn('access_log', '与「访问日志」自动生成的 access_log 重复')
  warn('error_log', '与「错误日志」自动生成的 error_log 重复')
  if (form.passwordId) {
    warn('auth_basic', '与「用户认证」自动生成的 auth_basic 重复')
    warn('auth_basic_user_file', '与「用户认证」自动生成的 auth_basic_user_file 重复')
  }
  warn('proxy_pass', 'proxy_pass 需要写在 location 中，server 级参数会被忽略')
  return conflicts
})

/** 参数表里如果又写了 proxy_pass，会被忽略（每条路径的 proxy_pass 在卡片上方单独配置） */
function locationConflicts(params: ParamRow[]): Record<string, ParamConflict> {
  const conflicts: Record<string, ParamConflict> = {}
  for (const row of params) {
    const name = String(row.name ?? '').trim().toLowerCase()
    if (name === 'proxy_pass') {
      conflicts[name] = { tone: 'warning', message: 'proxy_pass 请填在上方的输入框里，此参数会被忽略' }
    }
  }
  return conflicts
}

function clearError(key: string) {
  delete errors[key]
}

function clearErrors() {
  for (const key of Object.keys(errors)) delete errors[key]
}

/* ---------------- location 参数（默认展开） ---------------- */

const PARAMS_EXPANDED_MARKER = '__params_expanded__'

function parseForwardParams(json?: string): { rows: ParamRow[]; expanded: boolean } {
  try {
    const raw = JSON.parse(json || '[]')
    if (!Array.isArray(raw)) return { rows: [], expanded: false }
    const expanded = raw.some(
      (row) => row && typeof row === 'object' && String(row.name) === PARAMS_EXPANDED_MARKER
    )
    const rows = stripRemovedLocationDefaults(
      raw
        .filter(
          (row) => row && typeof row === 'object' && String(row.name) !== PARAMS_EXPANDED_MARKER
        )
        .map((row) => ({
          name: String(row.name ?? ''),
          value: String(row.value ?? ''),
          position: String(row.position ?? 0) === '1' ? 1 : 0
        }))
    )
    return { rows, expanded }
  } catch {
    return { rows: [], expanded: false }
  }
}

/** 系统自动生成的 location 默认参数 */
function defaultLocationParams(): ParamRow[] {
  return [
    {
      name: 'proxy_next_upstream',
      value: form.nextUpstream.trim() || 'error timeout http_502 http_503',
      position: 0
    },
    { name: 'proxy_next_upstream_tries', value: String(form.nextTries || 2), position: 0 },
    { name: 'proxy_next_upstream_timeout', value: `${form.nextTimeout || 10}s`, position: 0 }
  ]
}

/** 旧版本自动带上的 location 参数；新配置不再生成，打开旧数据时顺手清掉 */
const REMOVED_LOCATION_DEFAULTS: { name: string; value: string }[] = [
  { name: 'proxy_set_header', value: 'Host $host' },
  { name: 'proxy_set_header', value: 'X-Real-IP $remote_addr' },
  { name: 'proxy_set_header', value: 'X-Forwarded-For $proxy_add_x_forwarded_for' },
  { name: 'proxy_set_header', value: 'Proxy-Connection ""' },
  { name: 'proxy_connect_timeout', value: '30s' },
  { name: 'proxy_read_timeout', value: '60s' },
  { name: 'proxy_send_timeout', value: '60s' },
  { name: 'proxy_buffering', value: 'off' }
]

function isRemovedLocationDefault(row: ParamRow): boolean {
  const name = String(row.name ?? '').trim().toLowerCase()
  const value = String(row.value ?? '').trim()
  return REMOVED_LOCATION_DEFAULTS.some((item) => item.name === name && item.value === value)
}

function stripRemovedLocationDefaults(rows: ParamRow[]): ParamRow[] {
  return rows.filter((row) => !isRemovedLocationDefault(row))
}

function headerNameOf(value: string): string {
  return String(value || '').trim().split(/\s+/)[0]?.toLowerCase() ?? ''
}

/** 默认参数与已有行是否指同一个指令（proxy_set_header 按头名判断） */
function matchesDefault(def: ParamRow, row: ParamRow): boolean {
  if (String(row.name ?? '').trim().toLowerCase() !== def.name.toLowerCase()) return false
  if (def.name === 'proxy_set_header') {
    return headerNameOf(row.value) === headerNameOf(def.value)
  }
  return true
}

/** 旧数据没有展开标记时补上默认参数，避免表格是空的；已展开的按保存内容为准 */
function expandLocationParams(parsed: { rows: ParamRow[]; expanded: boolean }): ParamRow[] {
  if (parsed.expanded) return parsed.rows
  const defaults = defaultLocationParams()
  const missing = defaults.filter((def) => !parsed.rows.some((row) => matchesDefault(def, row)))
  return [...missing, ...parsed.rows]
}

const DEFAULT_FORWARD_PROXY_PASS = '$scheme://$http_host$request_uri'

function newLocation(path = '/'): ForwardLocationDraft {
  return { path, proxyPass: DEFAULT_FORWARD_PROXY_PASS, params: defaultLocationParams() }
}

function parseLocationRows(value: unknown): ParamRow[] {
  if (!Array.isArray(value)) return []
  return stripRemovedLocationDefaults(
    value
      .filter((row) => row && typeof row === 'object' && String(row.name) !== PARAMS_EXPANDED_MARKER)
      .map((row) => ({
        name: String(row.name ?? ''),
        value: String(row.value ?? ''),
        position: String(row.position ?? 0) === '1' ? 1 : 0
      }))
  )
}

/** 读取保存的 locationJson（只取第一条）；老数据只有 forwardParamJson 时转成一条 location */
function parseLocation(row: ForwardRow): ForwardLocationDraft {
  if (row.locationJson) {
    try {
      const raw = JSON.parse(row.locationJson)
      const item = Array.isArray(raw) ? raw.find((entry) => entry && typeof entry === 'object') : null
      if (item) {
        return {
          path: String(item.path ?? '/'),
          proxyPass: String(item.proxyPass ?? item.proxy_pass ?? DEFAULT_FORWARD_PROXY_PASS),
          params: parseLocationRows(item.params)
        }
      }
    } catch {
      // 解析失败时回退到老的参数表
    }
  }
  return {
    path: '/',
    proxyPass: DEFAULT_FORWARD_PROXY_PASS,
    params: expandLocationParams(parseForwardParams(row.forwardParamJson))
  }
}

function serializeLocations(): string {
  return JSON.stringify([
    {
      path: forwardLocation.value.path.trim(),
      proxyPass: forwardLocation.value.proxyPass.trim(),
      params: forwardLocation.value.params
    }
  ])
}

function openParamImport() {
  paramExisting.value = forwardLocation.value.params.map((row) => row.name)
  paramImportVisible.value = true
}

function importParamRows(rows: ParsedParamRow[]) {
  const { added, updated, skipped } = mergeParsedParams(forwardLocation.value.params, rows)
  ElMessage.success(
    `已导入参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

/** Server 级参数：支持普通指令行和 __raw__ 原始配置行 */
function parseServerParams(json?: string): ParamRow[] {
  try {
    const raw = JSON.parse(json || '[]')
    if (!Array.isArray(raw)) return []
    return raw
      .filter((row) => row && typeof row === 'object')
      .map((row) => ({
        name: String(row.name ?? ''),
        value: String(row.value ?? ''),
        position: String(row.position ?? 0) === '1' ? 1 : 0
      }))
  } catch {
    return []
  }
}

function openServerParamImport() {
  serverParamExisting.value = serverParams.value.map((row) => row.name)
  serverParamImportVisible.value = true
}

function importServerParams(rows: ParsedParamRow[]) {
  const { added, updated, skipped } = mergeParsedParams(serverParams.value, rows)
  ElMessage.success(
    `已导入 Server 参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

/* ---------------- 名单选项 ---------------- */

const denyOptions = computed(() =>
  denyLists.value.map((row) => ({ label: String(row.name ?? row.id), value: String(row.id) }))
)
const passwordOptions = computed(() =>
  passwordLists.value.map((row) => ({ label: String(row.name ?? row.id), value: String(row.id) }))
)

/* ---------------- 打开弹窗 ---------------- */

function resetForm() {
  Object.assign(form, {
    id: undefined,
    name: '',
    listen: '3128',
    listenJson: '',
    resolver: DEFAULT_RESOLVER,
    descr: '',
    denyAllow: 0,
    denyId: '',
    allowId: '',
    passwordId: '',
    enable: true,
    resolverValid: 30,
    resolverIpv6Off: true,
    resolverTimeout: 5,
    reuseport: true,
    connectEnable: false,
    connectAllow: '443 80',
    connectTimeout: 30,
    dataTimeout: 120,
    sslServerName: true,
    httpVersion: '1.1',
    nextUpstream: 'error timeout http_502 http_503',
    nextTries: 2,
    nextTimeout: 10,
    accessLog: DEFAULT_ACCESS_LOG,
    errorLog: DEFAULT_ERROR_LOG
  })
  accessEnabled.value = false
  authEnabled.value = false
  clearErrors()
  form.accessLog = applyLogPort(DEFAULT_ACCESS_LOG, logPort.value)
  form.errorLog = applyLogPort(DEFAULT_ERROR_LOG, logPort.value)
  forwardLocation.value = newLocation('/')
  serverParams.value = []
  preview.value = undefined
  previewError.value = ''
}

function fillForm(row: ForwardRow) {
  Object.assign(form, {
    id: row.id,
    name: row.name ?? '',
    listen: row.listen || '3128',
    listenJson:
      row.listenJson ||
      serializeListenBindings(bindingsFromLegacy({ listen: row.listen || '3128', ssl: 0, kind: 'forward' })),
    resolver: row.resolver || DEFAULT_RESOLVER,
    descr: row.descr ?? '',
    denyAllow: Number(row.denyAllow ?? 0),
    denyId: row.denyId ?? '',
    allowId: row.allowId ?? '',
    passwordId: row.passwordId ?? '',
    enable: isEnabled(row.enable),
    resolverValid: Number(row.resolverValid ?? 30),
    resolverIpv6Off: row.resolverIpv6Off !== false,
    resolverTimeout: Number(row.resolverTimeout ?? 5),
    reuseport: row.reuseport !== false,
    connectEnable: String(row.connectEnable) === 'true',
    connectAllow: row.connectAllow ?? '443 80',
    connectTimeout: Number(row.connectTimeout ?? 30),
    dataTimeout: Number(row.dataTimeout ?? 120),
    sslServerName: row.sslServerName !== false,
    httpVersion: row.httpVersion ?? '1.1',
    nextUpstream: row.nextUpstream ?? 'error timeout http_502 http_503',
    nextTries: Number(row.nextTries ?? 2),
    nextTimeout: Number(row.nextTimeout ?? 10),
    accessLog: row.accessLog || DEFAULT_ACCESS_LOG,
    errorLog: row.errorLog || DEFAULT_ERROR_LOG
  })
  accessEnabled.value = [1, 2, 3].includes(Number(form.denyAllow ?? 0))
  authEnabled.value = Boolean(form.passwordId)
  form.accessLog = applyLogPort(String(row.accessLog || DEFAULT_ACCESS_LOG), logPort.value)
  form.errorLog = applyLogPort(String(row.errorLog || DEFAULT_ERROR_LOG), logPort.value)
  forwardLocation.value = parseLocation(row)
  serverParams.value = parseServerParams(row.serverParamJson)
}

function openCreate() {
  cloneMode.value = false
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
      schedulePreview()
    } finally {
      loadingDetail.value = false
      await nextTick()
      dirtyReady.value = true
    }
  })()
}

async function openEdit(row: Row) {
  cloneMode.value = false
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    const [detail] = await Promise.all([fetchForwardDetail(String(row.id)), loadMeta()])
    fillForm(detail)
    formDirty.value = false
  } catch (error) {
    ElMessage.error((error as Error).message || '读取详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    schedulePreview()
    await nextTick()
    dirtyReady.value = true
  }
}

async function openClone(row: Row) {
  cloneMode.value = true
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetForm()
  visible.value = true
  loadingDetail.value = true
  try {
    const [detail] = await Promise.all([fetchForwardDetail(String(row.id)), loadMeta()])
    fillForm({ ...detail, id: undefined, name: `${detail.name ?? ''}（副本）` })
    formDirty.value = false
    ElMessage.info('已克隆配置，请修改监听端口后保存')
  } catch (error) {
    ElMessage.error((error as Error).message || '读取详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    schedulePreview()
    await nextTick()
    dirtyReady.value = true
  }
}

/* ---------------- 校验与保存 ---------------- */

function validate(): string | null {
  clearErrors()

  if (form.name.trim().length > 60) {
    errors.name = '名称最多 60 个字符'
    return errors.name
  }

  const list = bindings.value
  if (!list.length) {
    errors.listen = '请至少添加一条监听'
    return errors.listen
  }
  const seen = new Set<string>()
  for (const item of list) {
    const badPort = validatePort(item.port)
    if (badPort) {
      errors.listen = badPort
      return errors.listen
    }
    const key = `${item.ip}:${item.port}`
    if (seen.has(key)) {
      errors.listen = `监听重复：${item.ip || '*' }:${item.port}`
      return errors.listen
    }
    seen.add(key)
    if (item.ip && !/^[0-9A-Za-z.:[\]\-]+$/.test(item.ip)) {
      errors.listenIp = '监听 IP 格式不正确，例如 0.0.0.0 或 [::]'
      return errors.listenIp
    }
  }

  if (!form.resolver.trim()) {
    errors.resolver = '请填写 DNS 解析服务器'
    return errors.resolver
  }
  if (/[;{}]/.test(form.resolver)) {
    errors.resolver = 'DNS 中不能包含分号或花括号'
    return errors.resolver
  }

  const numberFields: [keyof ForwardForm, string, string, number, number][] = [
    ['resolverValid', 'resolverValid', 'DNS 缓存时间', 1, 86400],
    ['resolverTimeout', 'resolverTimeout', 'DNS 超时', 1, 60],
    ['connectTimeout', 'connectTimeout', 'CONNECT 连接超时', 1, 3600],
    ['dataTimeout', 'dataTimeout', 'CONNECT 数据传输超时', 1, 3600]
  ]
  for (const [field, errorKey, label, min, max] of numberFields) {
    const value = Number(form[field])
    if (!Number.isInteger(value) || value < min || value > max) {
      errors[errorKey] = `${label}需为 ${min}–${max} 的整数`
      return errors[errorKey]
    }
  }

  if (form.connectEnable) {
    const allow = form.connectAllow.replace(/,/g, ' ').split(/\s+/).filter(Boolean)
    if (!allow.length) {
      errors.connectAllow = '请填写 CONNECT 允许端口'
      return errors.connectAllow
    }
    const bad = allow.find((port) => !/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535)
    if (bad) {
      errors.connectAllow = `CONNECT 端口「${bad}」需为 1–65535 的数字`
      return errors.connectAllow
    }
  }

  for (const [value, key, label] of [
    [form.accessLog, 'accessLog', '访问日志'],
    [form.errorLog, 'errorLog', '错误日志']
  ] as const) {
    if (/[;{}]/.test(value)) {
      errors[key] = `${label}不能包含分号或花括号`
      return errors[key]
    }
  }

  if (showDeny.value && !form.denyId) {
    errors.denyId = '请选择黑名单'
    return errors.denyId
  }
  if (showAllow.value && !form.allowId) {
    errors.allowId = '请选择白名单'
    return errors.allowId
  }
  if (authEnabled.value && !form.passwordId) {
    errors.passwordId = '请选择用户账号'
    return errors.passwordId
  }

  const path = forwardLocation.value.path.trim()
  if (!path) {
    errors.path = '请填写代理路径'
    return errors.path
  }
  if (!path.startsWith('/') && !path.startsWith('~')) {
    errors.path = '代理路径需以 / 开头（或用 ~ 表示正则）'
    return errors.path
  }
  if (/[;{}\s]/.test(path)) {
    errors.path = '代理路径不能包含空格、分号或花括号'
    return errors.path
  }

  const proxyPass = forwardLocation.value.proxyPass.trim()
  if (!proxyPass) {
    errors.proxyPass = '请填写 proxy_pass'
    return errors.proxyPass
  }
  if (/[;{}\r\n]/.test(proxyPass)) {
    errors.proxyPass = 'proxy_pass 不能包含分号或花括号'
    return errors.proxyPass
  }

  return null
}

async function submit() {
  const message = validate()
  if (message) {
    ElMessage.warning(message)
    return
  }

  saving.value = true
  try {
    await saveForward({
      ...form,
      enable: form.enable ? 'true' : 'false',
      forwardParamJson: JSON.stringify(forwardLocation.value.params),
      serverParamJson: JSON.stringify(serverParams.value),
      locationJson: serializeLocations()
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

/* ---------------- 配置预览 ---------------- */

const previewFile = computed(() => {
  if (!preview.value?.decompose) return 'nginx.conf'
  // 正向代理拆分配置时文件名是 forward.<监听地址>.conf，名称只是页面标签
  const fileName = preview.value.fileName
  if (fileName) return `conf.d/${fileName}`
  const listen = String(form.listen || '').trim() || 'forward'
  return `conf.d/forward.${listen}.conf`
})

const { preview, previewLoading, previewError, schedulePreview, cancelPreview, loadPreview, copyPreview } =
  useProxyPreview({
    visible,
    viewMode,
    fetch: () =>
      previewForward({
        ...form,
        forwardParamJson: JSON.stringify(forwardLocation.value.params),
        serverParamJson: JSON.stringify(serverParams.value),
        locationJson: serializeLocations()
      } as ForwardRow)
  })

watch(
  [form, forwardLocation, serverParams],
  () => {
    if (visible.value && dirtyReady.value) formDirty.value = true
  },
  { deep: true }
)

// 预览变更签名只在预览视图打开时计算，避免配置视图下深度遍历表单
const previewSignature = computed(() =>
  visible.value && viewMode.value !== 'config'
    ? JSON.stringify([form, forwardLocation.value, serverParams.value])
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

async function loadMeta(force = false) {
  await meta.ensureLists(force)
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

onMounted(() => {
  void loadMeta(true)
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
  serverParamImportVisible.value = false
})

onBeforeUnmount(() => {
  cancelPreview()
})

</script>

<style scoped lang="scss">
.forward-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

.name-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-start;
}

.name-main {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.https-cell {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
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

.resolver-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  row-gap: 4px;
  cursor: default;
}

.resolver-chips :deep(.meta-chip + .meta-chip) {
  margin-left: 4px;
}

.cell-strong {
  font-weight: 600;
}

/* ---------------- 固定高度弹窗 ---------------- */
:global(.forward-dialog) {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 8vh);
  max-height: calc(100vh - 8vh);
  margin-bottom: 0 !important;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

:global(.forward-dialog .el-dialog__header) {
  flex: none;
  padding: 20px 24px;
  margin: 0;
  border-bottom: 1px solid #e5e7eb;
}

:global(.forward-dialog .el-dialog__title) {
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

:global(.forward-dialog .el-dialog__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
  overflow: hidden;
}

:global(.forward-dialog .el-dialog__footer) {
  flex: none;
  padding: 16px 24px;
  border-top: 1px solid #e5e7eb;
}

.view-tabs {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 0;
  align-items: center;
  padding: 0 24px;
  background: #fafafa;
  border-bottom: 1px solid #e5e7eb;
}

.view-tab {
  padding: 12px 16px;
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;
  transition:
    color 0.16s ease,
    border-color 0.16s ease;

  &:hover {
    color: #344054;
  }

  &.active {
    color: #4f46e5;
    border-bottom-color: #4f46e5;
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.45);
    outline-offset: -2px;
  }
}

.edit-layout {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 3fr) minmax(340px, 2fr);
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

.sec-count {
  min-width: 22px;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 500;
  color: #667085;
  text-align: center;
  background: #f2f4f7;
  border-radius: 999px;
}

.sec-body {
  display: flex;
  flex-direction: column;
}

.dns-row,
.connect-row {
  display: grid;
  gap: 12px;
  align-items: start;
  margin-bottom: 18px;
}

.dns-row {
  grid-template-columns: minmax(0, 2.4fr) minmax(0, 1fr) minmax(0, 1fr) max-content;
}

.connect-row {
  grid-template-columns: minmax(0, 2.4fr) minmax(0, 1fr) minmax(0, 1fr);
}

.dns-row .el-form-item,
.connect-row .el-form-item {
  min-width: 0;
  margin-bottom: 0;
}

.number-unit {
  position: relative;
  width: 100%;
}

.number-unit :deep(.el-input-number) {
  width: 100%;
}

.number-unit :deep(.el-input-number .el-input__wrapper) {
  padding-right: 30px;
}

.number-unit :deep(.el-input-number .el-input__inner) {
  text-align: left;
}

.number-unit-label {
  position: absolute;
  top: 50%;
  right: 11px;
  font-size: 11px;
  color: #98a2b3;
  pointer-events: none;
  transform: translateY(-50%);
}

.switch-wrap {
  display: flex;
  gap: 8px;
  align-items: center;
  height: 36px;
}

.switch-state {
  font-size: 11px;
  color: #98a2b3;
}

.switch-state.is-on {
  font-weight: 500;
  color: #4f46e5;
}

.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 12px;
}

.grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.listen-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.listen-row {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  min-height: 42px;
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

.listen-row.is-error:focus-within {
  border-color: #f04438;
  box-shadow: 0 0 0 3px rgba(240, 68, 56, 0.12);
}

.listen-row :deep(.el-input__wrapper) {
  min-height: 32px;
  padding: 0;
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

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

.listen-ip {
  flex: 0 0 200px;
  min-width: 120px;
}

.listen-ports {
  flex: 1;
  min-width: 0;
}

.listen-colon {
  flex: none;
  font-weight: 600;
  color: #94a3b8;
}

.listen-option {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 2px;
}

.listen-option-label {
  font-size: 12px;
  color: #475569;
}

.sec-switch {
  display: flex;
  gap: 9px;
  align-items: center;
  margin-left: auto;
}

.location-card {
  padding: 14px;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
}

.location-head {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 10px;
}

.location-box {
  display: flex;
  align-items: center;
  height: 36px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
}

.location-prefix {
  display: flex;
  align-items: center;
  height: 100%;
  padding: 0 10px;
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 12px;
  font-weight: 600;
  color: #4f46e5;
  background: #f9fafb;
  border-right: 1px solid #e5e7eb;
}

.location-box {
  flex: 0 1 320px;
  min-width: 0;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.location-box:focus-within {
  border-color: rgba(99, 102, 241, 0.55);
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
}

.location-box.is-error {
  border-color: #f04438;
}

.location-box :deep(.el-input__wrapper) {
  min-height: 34px;
  padding: 0 10px;
  background: transparent;
  border: 0;
  box-shadow: none !important;
}

.location-box :deep(.el-input__inner) {
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 13px;
  color: #1f2937;
}

.location-path-input {
  flex: 1;
  min-width: 0;
}

.proxy-param {
  display: grid;
  grid-template-columns: 24px minmax(150px, 200px) minmax(0, 1fr) 108px 32px;
  gap: 8px;
  align-items: center;
  padding: 9px 12px;
  margin-bottom: 10px;
  background: #f9fafb;
  border: 1px solid #f3f4f6;
  border-radius: 6px;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.proxy-param:hover {
  background: #f5f7fa;
  border-color: #eef1f5;
}

.proxy-param:focus-within {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.18);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.06);
}

.proxy-param.is-error {
  border-color: #f04438;
}

.proxy-param-grip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 24px;
  color: #cbd5e1;
  cursor: default;
  opacity: 0.65;
}

.proxy-param-name {
  display: flex;
  align-items: center;
  min-width: 0;
  min-height: 30px;
  padding: 0 8px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 12px;
  color: #344054;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.proxy-param-value {
  min-width: 0;
}

.proxy-param :deep(.el-input__wrapper) {
  min-height: 30px;
  padding: 0 8px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  box-shadow: none !important;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.proxy-param:hover :deep(.el-input__wrapper) {
  background: #fff;
  border-color: #e8edf3;
}

.proxy-param :deep(.el-input__wrapper.is-focus) {
  background: #fff;
  border-color: rgba(79, 70, 229, 0.45);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.1) !important;
}

.proxy-param :deep(.el-input__inner) {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}

.proxy-param-pos {
  width: 100%;
}

.proxy-param-pos :deep(.el-select__wrapper) {
  min-height: 24px;
  padding: 0 4px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  box-shadow: none !important;
}

.proxy-param-pos :deep(.el-select__wrapper.is-disabled) {
  color: #98a2b3;
  background: transparent;
}

.field-error {
  font-size: 11px;
  line-height: 1.4;
  color: #dc2626;
}

.location-type {
  font-size: 11px;
  color: #667085;
}

.field-hint {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-2);
}

/* ---------------- 预览面板 ---------------- */
.edit-preview {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  color: #d4d4d4;
  background: #1e1e1e;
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
}

.pv-hd :deep(.el-button.is-link) {
  color: #a6b6c9;
}

.pv-file {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
  padding: 10px 16px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: #8ba0b8;
  background: #1e1e1e;
  border-bottom: 1px solid #2d2d2d;
}

.pv-code {
  flex: 1;
  margin: 0;
  padding: 14px 16px;
  overflow: auto;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.65;
  color: #d4d4d4;
  white-space: pre;
}

.pv-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding: 20px;
  font-size: 12.5px;
  color: #8ba0b8;
  text-align: center;
}

.pv-extra {
  flex: none;
  padding: 8px 16px 12px;
  font-size: 11px;
  color: #8ba0b8;
  border-top: 1px solid #2d2d2d;
}

@media (max-width: 900px) {
  .edit-layout {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr);
  }

  .edit-layout.view-both {
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  }

  .edit-main {
    padding: 20px 16px;
  }

  .edit-preview {
    min-height: 0;
    border-top: 1px solid #333;
    border-left: 0;
  }
}

@media (max-width: 720px) {
  .dns-row,
  .connect-row {
    grid-template-columns: 1fr;
  }

  .grid-3,
  .grid-2 {
    grid-template-columns: 1fr;
  }
}
</style>
