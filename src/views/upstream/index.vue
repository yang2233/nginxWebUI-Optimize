<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="负载均衡"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadPage"
      selectable
      row-clickable
      empty-text="暂无负载均衡"
      @selection-change="onSelectionChange"
      @row-click="openEdit"
    >
      <template #toolbar>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">
          删除所选
        </el-button>
        <el-button size="small" type="primary" @click="openEdit()">新建上游组</el-button>
      </template>

      <template #name="{ row }">
        <span class="cell-strong">{{ row.name }}</span>
      </template>

      <template #descr="{ row }">
        <span class="muted">{{ row.descr || '—' }}</span>
      </template>

      <template #type="{ row }">
        <MetaChip :tone="Number(row.proxyType ?? 0) === 1 ? 'violet' : 'info'">
          {{ Number(row.proxyType ?? 0) === 1 ? '四层(TCP/UDP)' : 'HTTP' }}
        </MetaChip>
      </template>

      <template #nodes="{ row }">
        <div v-if="row.nodeItems?.length" class="node-lines">
          <div
            v-for="(node, index) in row.nodeItems.slice(0, 3)"
            :key="`${node.server}-${node.port}-${index}`"
            class="node-line"
          >
            <code class="node-address" :title="nodeAddress(node)">{{ nodeAddress(node) }}</code>
            <span v-if="nodeParams(node).length" class="node-params">
              <span v-for="(param, paramIndex) in nodeParams(node)" :key="paramIndex" class="node-param">
                <template v-if="param.key">
                  <span class="param-key">{{ param.key }}</span><span class="param-eq">=</span>
                </template>
                <span :class="`param-${param.kind}`">{{ param.value }}</span>
              </span>
            </span>
            <StatusText v-if="!isNodeEnabled(node.enable)" tone="muted">未启用</StatusText>
          </div>
          <div v-if="row.nodeItems.length > 3" class="node-more">
            还有 {{ row.nodeItems.length - 3 }} 个节点
          </div>
        </div>
        <span v-else class="muted">—</span>
      </template>

      <template #tactics="{ row }">
        <MetaChip>{{ Number(row.proxyType ?? 0) === 1 ? '—' : row.tactics || '轮询' }}</MetaChip>
      </template>

      <template #enable="{ row }">
        <el-switch
          :model-value="isUpstreamEnabled(row.enable)"
          :aria-label="`${row.name || '上游组'} 启用状态`"
          size="small"
          @click.stop
          @change="(value: string | number | boolean) => toggleEnable(row, Boolean(value))"
        />
      </template>

      <template #actions="{ row }">
        <div class="row-actions">
          <button class="row-action" type="button" title="编辑" aria-label="编辑" @click="openEdit(row)">
            <el-icon><Edit /></el-icon>
          </button>
          <button class="row-action" type="button" title="克隆" aria-label="克隆" @click="openClone(row)">
            <el-icon><CopyDocument /></el-icon>
          </button>
          <button class="row-action danger" type="button" title="删除" aria-label="删除" @click="removeOne(row)">
            <el-icon><Delete /></el-icon>
          </button>
        </div>
      </template>
    </ProTable>

    <!-- 上游组编辑：基础信息 + 节点（行内编辑）+ 参数，右侧实时配置预览 -->
    <el-dialog
      v-model="visible"
      :title="cloneMode ? '克隆上游组' : (editingId ? '编辑上游组' : '新建上游组')"
      width="min(1200px, 96vw)"
      top="4vh"
      class="upstream-dialog"
      :close-on-click-modal="false"
      :before-close="beforeDialogClose"
      append-to-body
    >
      <ViewModeTabs v-model="viewMode" :tabs="VIEW_MODE_TABS" aria-label="界面布局" />

      <div
        v-loading="loadingDetail"
        element-loading-text="正在加载配置详情…"
        class="edit-layout"
        :class="`view-${viewMode}`"
      >
        <div class="edit-main">
          <el-form
            ref="formRef"
            label-position="top"
            :model="form"
            :rules="formRules"
            class="edit-form"
            @submit.prevent
          >
            <section class="form-card">
              <div class="sec-head">
                <span class="sec-title">基础信息</span>
              </div>
              <div class="grid-2">
                <el-form-item label="组名" prop="name">
                  <el-input v-model="form.name" placeholder="例如：app_upstream" />
                </el-form-item>
                <el-form-item label="代理类型">
                  <el-select v-model="form.proxyType" style="width: 100%">
                    <el-option label="HTTP 反向代理" :value="0" />
                    <el-option label="四层代理（TCP/UDP）" :value="1" />
                  </el-select>
                </el-form-item>
                <el-form-item label="备注">
                  <el-input v-model="form.descr" placeholder="例如：主应用集群" />
                </el-form-item>
                <el-form-item v-if="Number(form.proxyType ?? 0) === 0" label="策略">
                  <el-select v-model="form.tactics" style="width: 100%">
                    <el-option
                      v-for="opt in TACTICS"
                      :key="opt.value"
                      :label="opt.label"
                      :value="opt.value"
                    />
                  </el-select>
                  <div class="field-hint">
                    ip_hash、hash 策略不支持备用节点 backup；需要备用节点请使用轮询或 least_conn
                  </div>
                </el-form-item>
              </div>
            </section>
          </el-form>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">节点</span>
              <span class="sec-count">{{ nodes.length }}</span>
              <span class="sec-hint">点击行展开 / 收起，收起自动保存 · 拖动左侧手柄调整顺序</span>
              <span class="sec-grow" />
              <el-button size="small" type="primary" plain @click="addNode">添加节点</el-button>
            </div>

            <div
              ref="nodeListRef"
              class="node-list"
              :class="{ 'drag-locked': editingIndex >= 0 }"
              @dragover="onNodeDragOver"
              @drop="onNodeDrop"
              @dragend="onNodeDragEnd"
            >
              <div
                v-for="(node, index) in nodes"
                :key="node.id ?? `new-${index}`"
                class="node-row"
                :class="[
                  editingIndex === index ? 'is-open' : '',
                  isNodeEnabled(displayNode(index).enable) ? '' : 'is-disabled',
                  dragIndex === index ? 'drag-ghost' : '',
                  dropClass(index)
                ]"
                :draggable="dragArmed === index"
                @dragstart="onNodeDragStart(index, $event)"
                @click="onNodeRowClick(index, $event)"
              >
                <div class="node-summary">
                  <span
                    class="drag-grip"
                    title="拖动排序"
                    aria-hidden="true"
                    @mousedown="onGripMouseDown(index)"
                  >
                    <i v-for="dot in 6" :key="dot" />
                  </span>
                  <code class="node-address" :title="nodeAddress(displayNode(index))">
                    {{ nodeAddress(displayNode(index)) || '（未填写地址）' }}
                  </code>
                  <span v-if="nodeParams(displayNode(index)).length" class="node-params">
                    <span
                      v-for="(param, paramIndex) in nodeParams(displayNode(index))"
                      :key="paramIndex"
                      class="node-param"
                    >
                      <template v-if="param.key">
                        <span class="param-key">{{ param.key }}</span><span class="param-eq">=</span>
                      </template>
                      <span :class="`param-${param.kind}`">{{ param.value }}</span>
                    </span>
                  </span>
                  <StatusText
                    :tone="displayNode(index).status === 'down' ? 'danger' : displayNode(index).status === 'backup' ? 'warning' : 'success'"
                  >
                    {{ statusLabel(displayNode(index).status) }}
                  </StatusText>
                  <StatusText v-if="!isNodeEnabled(displayNode(index).enable)" tone="muted">未启用</StatusText>
                  <span class="node-grow" />
                  <el-switch
                    :model-value="isNodeEnabled(displayNode(index).enable)"
                    :aria-label="`节点 ${nodeAddress(node) || index + 1} 启用状态`"
                    size="small"
                    @click.stop
                    @change="(value: string | number | boolean) => toggleNodeEnable(index, Boolean(value))"
                  />
                  <span class="row-actions">
                    <button
                      class="row-action"
                      type="button"
                      title="展开 / 收起编辑"
                      aria-label="展开或收起编辑"
                      @click.stop="toggleNodeEditor(index)"
                    >
                      <el-icon><Edit /></el-icon>
                    </button>
                    <button
                      class="row-action danger"
                      type="button"
                      title="删除节点"
                      aria-label="删除节点"
                      @click.stop="removeNode(index)"
                    >
                      <el-icon><Delete /></el-icon>
                    </button>
                  </span>
                </div>

                <!-- 行内编辑器：直接绑定草稿，实时联动右侧预览 -->
                <div v-if="editingIndex === index" class="node-editor" @click.stop>
                  <div class="ne-group">基础</div>
                  <div class="ne-grid">
                    <div class="field">
                      <label class="field-label">地址<span class="req">*</span></label>
                      <el-input
                        v-model="draft.server"
                        placeholder="127.0.0.1"
                        :class="{ 'is-error': nodeErrors.server }"
                        @input="clearNodeError('server')"
                      />
                      <div v-if="nodeErrors.server" class="field-error">{{ nodeErrors.server }}</div>
                    </div>
                    <div class="field">
                      <label class="field-label">端口<span class="req">*</span></label>
                      <el-input
                        v-model="draft.port"
                        placeholder="8080"
                        :class="{ 'is-error': nodeErrors.port }"
                        @input="clearNodeError('port')"
                      />
                      <div v-if="nodeErrors.port" class="field-error">{{ nodeErrors.port }}</div>
                    </div>
                    <div class="field">
                      <label class="field-label">权重 weight</label>
                      <el-input
                        v-model="draft.weight"
                        placeholder="10"
                        :class="{ 'is-error': nodeErrors.weight }"
                        @input="clearNodeError('weight')"
                      />
                      <div v-if="nodeErrors.weight" class="field-error">{{ nodeErrors.weight }}</div>
                    </div>
                    <div class="field">
                      <label class="field-label">状态</label>
                      <el-select v-model="draft.status" style="width: 100%">
                        <el-option
                          v-for="opt in SERVER_STATUS"
                          :key="opt.value"
                          :label="opt.label"
                          :value="opt.value"
                        />
                      </el-select>
                    </div>
                  </div>

                  <div class="ne-group">高级</div>
                  <div class="ne-grid">
                    <div class="field">
                      <label class="field-label">最大失败 max_fails</label>
                      <el-input
                        v-model="draft.maxFails"
                        placeholder="5"
                        :class="{ 'is-error': nodeErrors.maxFails }"
                        @input="clearNodeError('maxFails')"
                      />
                      <div v-if="nodeErrors.maxFails" class="field-error">{{ nodeErrors.maxFails }}</div>
                    </div>
                    <div class="field">
                      <label class="field-label">失败等待 fail_timeout</label>
                      <el-input
                        v-model="draft.failTimeout"
                        placeholder="60"
                        :class="{ 'is-error': nodeErrors.failTimeout }"
                        @input="clearNodeError('failTimeout')"
                      >
                        <template #suffix><span class="input-suffix-text">秒</span></template>
                      </el-input>
                      <div v-if="nodeErrors.failTimeout" class="field-error">{{ nodeErrors.failTimeout }}</div>
                    </div>
                    <div class="field">
                      <label class="field-label">最大连接 max_conns</label>
                      <el-input
                        v-model="draft.maxConns"
                        placeholder="100"
                        :class="{ 'is-error': nodeErrors.maxConns }"
                        @input="clearNodeError('maxConns')"
                      />
                      <div v-if="nodeErrors.maxConns" class="field-error">{{ nodeErrors.maxConns }}</div>
                    </div>
                    <div class="field ne-full">
                      <label class="field-label">自定义后缀 param</label>
                      <el-input
                        v-model="draft.param"
                        placeholder="例如：resolve，追加到 server 行末尾"
                      />
                    </div>
                  </div>

                </div>
              </div>

              <div v-if="!nodes.length" class="nodes-empty">还没有节点，点击右上角「添加节点」</div>
            </div>

            <div class="nodes-foot">
              <span class="nodes-tip">节点顺序即生成配置中 server 行的顺序；停用节点不会写入配置。</span>
            </div>
          </section>

          <section class="form-card">
            <div class="sec-head">
              <span class="sec-title">参数</span>
              <span class="sec-count">{{ params.length }}</span>
              <span class="sec-hint">
                {{ Number(form.proxyType ?? 0) === 1 ? 'TCP/UDP 参数统一追加在节点之后' : '前置 = 节点之前 · 追加 = 节点之后' }}
              </span>
              <span class="sec-grow" />
              <button
                type="button"
                class="params-collapse"
                :aria-expanded="paramsOpen"
                @click="paramsOpen = !paramsOpen"
              >
                {{ paramsOpen ? '收起' : '展开' }}
                <el-icon class="param-arrow" :class="{ open: paramsOpen }"><ArrowDown /></el-icon>
              </button>
            </div>
            <div v-if="paramsOpen" class="params-body">
              <ParamTable
                v-model="params"
                plain
                :show-position="Number(form.proxyType ?? 0) === 0"
                :templates="upstreamTemplates"
              >
                <template #footer-actions>
                  <el-button size="small" type="primary" plain @click="openParamImport">
                    导入配置
                  </el-button>
                </template>
              </ParamTable>
            </div>
          </section>
        </div>

        <ProxyPreviewPanel
          :preview="preview"
          :loading="previewLoading"
          :error="previewError"
          :context="previewContext"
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
      :existing-rows="params"
      @import="importParamRows"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { ArrowDown, CopyDocument, Delete, Edit } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import StatusText from '@/components/StatusText.vue'
import ParamTable, { type ParamRow } from '@/components/ParamTable.vue'
import ConfigImportDialog from '@/components/ConfigImportDialog.vue'
import ViewModeTabs from '@/components/ViewModeTabs.vue'
import ProxyPreviewPanel from '@/components/ProxyPreviewPanel.vue'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { mergeParsedParams } from '@/composables/useParamImport'
import { useProxyPreview } from '@/composables/useProxyPreview'
import type { ParsedParamRow } from '@/api/conf'
import { listTemplates, type TemplateRow } from '@/api/template'
import {
  SERVER_STATUS,
  TACTICS,
  deleteUpstream,
  fetchUpstreamDetail,
  fetchUpstreamPage,
  previewUpstream,
  saveUpstream,
  setUpstreamEnable,
  type UpstreamRow,
  type UpstreamServerRow
} from '@/api/upstream'
import {
  draftFromNode,
  isNodeEnabled,
  nodeAddress,
  nodeFromDraft,
  nodeParams,
  statusLabel,
  validateNodeDraft,
  type NodeDraft,
  type NodeLike
} from './nodeFormat'

const tableRef = ref<{ reload: () => void }>()
const selection = ref<Row[]>([])
const formRef = ref<FormInstance>()
const nodeListRef = ref<HTMLElement>()

const visible = ref(false)
const loadingDetail = ref(false)
const saving = ref(false)
const viewMode = ref<'config' | 'both' | 'preview'>('config')
const VIEW_MODE_TABS = [
  { label: '配置视图', value: 'config' },
  { label: '分屏视图', value: 'both' },
  { label: '预览视图', value: 'preview' }
]

const editingId = ref<string | undefined>()
/** 克隆模式：保存时没有 id，后端会新建一条 */
const cloneMode = ref(false)
const form = reactive<UpstreamRow>({ name: '', descr: '', proxyType: 0, tactics: '', monitor: 0 })
const formRules: FormRules = {
  name: [{ required: true, message: '请填写组名', trigger: 'blur' }]
}
const nodes = ref<UpstreamServerRow[]>([])
const params = ref<ParamRow[]>([])
const paramsOpen = ref(true)
const templates = ref<TemplateRow[]>([])
const paramImportVisible = ref(false)
const paramExisting = ref<string[]>([])

/** 上游组参数使用 server 级参数模板 */
const upstreamTemplates = computed(() => templates.value.filter((item) => !item.def || item.def === 'server'))

// ---- 行内节点编辑 ----
const editingIndex = ref(-1)
const nodeErrors = ref<Record<string, string>>({})
const emptyDraft = (): NodeDraft => ({
  server: '',
  port: '',
  weight: '',
  status: 'none',
  enable: true,
  maxFails: '',
  failTimeout: '',
  maxConns: '',
  param: ''
})
const draft = reactive<NodeDraft>(emptyDraft())

/** 展开中的行用草稿实时渲染摘要，其余行用已提交数据 */
function displayNode(index: number): NodeLike {
  const node = nodes.value[index]
  if (editingIndex.value === index) return { ...node, ...draft, enable: draft.enable ? 1 : 0 }
  return node
}

/** 预览用的节点序列：展开中的行以草稿为准（不完整节点由后端跳过） */
const effectiveNodes = computed<UpstreamServerRow[]>(() => {
  if (editingIndex.value < 0) return nodes.value
  return nodes.value.map((node, index) =>
    index === editingIndex.value ? nodeFromDraft(draft, node) : node
  )
})

// ---- 拖动排序（原生 HTML5 DnD，与 ParamTable 交互一致） ----
const dragArmed = ref(-1)
const dragIndex = ref(-1)
const dropIndex = ref(-1)

function onGripMouseDown(index: number) {
  if (editingIndex.value >= 0) return
  dragArmed.value = index
}
function onNodeDragStart(index: number, event: DragEvent) {
  if (editingIndex.value >= 0 || dragArmed.value !== index) {
    event.preventDefault()
    return
  }
  dragIndex.value = index
  dropIndex.value = index
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', String(index))
  }
}
function dropTargetIndex(clientY: number): number {
  const rows = Array.from(nodeListRef.value?.querySelectorAll<HTMLElement>('.node-row') ?? [])
  for (let i = 0; i < rows.length; i += 1) {
    const rect = rows[i].getBoundingClientRect()
    if (clientY < rect.top + rect.height / 2) return i
  }
  return rows.length
}
function onNodeDragOver(event: DragEvent) {
  if (dragIndex.value < 0) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  dropIndex.value = dropTargetIndex(event.clientY)
}
function onNodeDrop(event: DragEvent) {
  event.preventDefault()
  const from = dragIndex.value
  let to = dropTargetIndex(event.clientY)
  resetDrag()
  if (from < 0) return
  if (to > from) to -= 1
  if (to < 0 || to >= nodes.value.length || from === to) return
  const [moved] = nodes.value.splice(from, 1)
  nodes.value.splice(to, 0, moved)
  schedulePreview()
}
function onNodeDragEnd() {
  resetDrag()
}
function resetDrag() {
  dragArmed.value = -1
  dragIndex.value = -1
  dropIndex.value = -1
}
/** 按住手柄但未拖动时，松开鼠标即解除 draggable，避免影响行内文本选择 */
function onWindowMouseUp() {
  if (dragIndex.value < 0) dragArmed.value = -1
}
onMounted(() => window.addEventListener('mouseup', onWindowMouseUp))
onBeforeUnmount(() => window.removeEventListener('mouseup', onWindowMouseUp))
function dropClass(index: number): string {
  if (
    dragIndex.value < 0 ||
    dropIndex.value === dragIndex.value ||
    dropIndex.value === dragIndex.value + 1
  ) {
    return ''
  }
  if (dropIndex.value === index) return 'drop-before'
  if (dropIndex.value === nodes.value.length && index === nodes.value.length - 1) return 'drop-after'
  return ''
}

// ---- 实时预览（复用代理页 composable） ----
const previewContext = computed(() => (Number(form.proxyType ?? 0) === 1 ? 'stream {}' : 'http {}'))
const { preview, previewLoading, previewError, schedulePreview, cancelPreview, loadPreview, copyPreview } =
  useProxyPreview({
    visible,
    viewMode,
    fetch: () =>
      previewUpstream({
        upstream: { ...form, id: cloneMode.value ? undefined : editingId.value },
        servers: effectiveNodes.value,
        params: params.value
      })
  })

// 只有预览视图打开时才深度遍历表单生成变更签名，配置视图下不监听大表单
const previewSignature = computed(() =>
  visible.value && viewMode.value !== 'config'
    ? JSON.stringify([form, effectiveNodes.value, params.value])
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

// ---- 未保存修改跟踪 ----
const formDirty = ref(false)
const dirtyReady = ref(false)
watch(
  [form, nodes, params, draft],
  () => {
    if (visible.value && dirtyReady.value) formDirty.value = true
  },
  { deep: true }
)

onMounted(async () => {
  try {
    templates.value = (await listTemplates()) as unknown as TemplateRow[]
  } catch {
    templates.value = []
  }
})

/** keep-alive 缓存下离开路由时收起弹窗，避免挂在新页面上 */
onDeactivated(() => {
  visible.value = false
})

const columns: ProColumn[] = [
  { key: 'name', label: '组名', slot: 'name', minWidth: 170 },
  { key: 'type', label: '类型', slot: 'type', width: 124 },
  { key: 'descr', label: '备注', slot: 'descr', minWidth: 150 },
  { key: 'nodes', label: '上游节点', slot: 'nodes', minWidth: 370 },
  { key: 'tactics', label: '策略', slot: 'tactics', width: 120 },
  { key: 'enable', label: '状态', slot: 'enable', width: 70, align: 'center' },
  { key: 'actions', label: '操作', slot: 'actions', width: 120, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '组名 / 备注', width: 240 },
  {
    prop: 'proxyType',
    label: '类型',
    type: 'select',
    width: 120,
    options: [
      { label: '全部', value: '' },
      { label: 'HTTP', value: '0' },
      { label: '四层(TCP/UDP)', value: '1' }
    ]
  }
]

function isUpstreamEnabled(value: unknown): boolean {
  return value !== 0 && value !== false && value !== '0' && value !== 'false'
}

async function toggleEnable(row: Row, enable: boolean) {
  try {
    await setUpstreamEnable(String(row.id ?? ''), enable)
    row.enable = enable
    ElMessage.success(enable ? '已启用' : '已停用')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

function parseParams(json?: string): ParamRow[] {
  if (!json) return []
  try {
    const parsed = JSON.parse(json)
    return Array.isArray(parsed) ? (parsed as ParamRow[]) : []
  } catch {
    return []
  }
}

async function loadPage(
  params_: { curr: number; limit: number; [key: string]: unknown },
  signal?: AbortSignal
) {
  const page = await fetchUpstreamPage(
    {
      current: params_.curr,
      limit: params_.limit,
      keywords: String(params_.keywords ?? ''),
      proxyType: String(params_.proxyType ?? '')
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

function onSelectionChange(value: Row[]) {
  selection.value = value
}

function resetNodeEditor() {
  editingIndex.value = -1
  nodeErrors.value = {}
  Object.assign(draft, emptyDraft())
}

async function openEdit(row?: Row) {
  cloneMode.value = false
  viewMode.value = 'config'
  dirtyReady.value = false
  formDirty.value = false
  resetNodeEditor()
  paramsOpen.value = true
  visible.value = true
  loadingDetail.value = true
  try {
    if (row?.id) {
      editingId.value = String(row.id)
      const detail = await fetchUpstreamDetail(String(row.id))
      Object.assign(form, {
        id: undefined,
        name: '',
        descr: '',
        proxyType: 0,
        tactics: '',
        monitor: 0,
        ...(detail.upstream as unknown as Partial<UpstreamRow>)
      })
      nodes.value = (detail.upstreamServerList ?? []).map((item) => ({ ...item }))
      params.value = parseParams(detail.paramJson)
    } else {
      editingId.value = undefined
      Object.assign(form, { id: undefined, name: '', descr: '', proxyType: 0, tactics: '', monitor: 0 })
      nodes.value = []
      params.value = []
    }
    preview.value = undefined
    previewError.value = ''
    schedulePreview()
  } catch (error) {
    ElMessage.error((error as Error).message || '加载配置详情失败')
    visible.value = false
  } finally {
    loadingDetail.value = false
    await nextTick()
    dirtyReady.value = true
  }
}

/**
 * 克隆：复制上游组 + 节点 + 参数，丢掉主键后按新增保存。
 * 组名加 `_copy` 后缀，避免生成两个同名 upstream。
 */
async function openClone(row: Row) {
  try {
    const detail = await fetchUpstreamDetail(String(row.id))
    editingId.value = undefined
    cloneMode.value = true
    viewMode.value = 'config'
    dirtyReady.value = false
    formDirty.value = false
    resetNodeEditor()
    paramsOpen.value = true

    const upstream = { ...(detail.upstream as unknown as Row) }
    delete upstream.id
    upstream.name = `${String(upstream.name ?? '')}_copy`
    upstream.descr = upstream.descr ? `${upstream.descr}（副本）` : '（副本）'

    Object.assign(form, {
      id: undefined,
      name: '',
      descr: '',
      proxyType: 0,
      tactics: '',
      monitor: 0,
      ...(upstream as unknown as Partial<UpstreamRow>)
    })
    nodes.value = (detail.upstreamServerList ?? []).map((item) => {
      const copy = { ...item }
      delete copy.id
      delete copy.upstreamId
      return copy
    })
    params.value = parseParams(detail.paramJson)
    preview.value = undefined
    previewError.value = ''
    visible.value = true
    schedulePreview()
    ElMessage.info('已克隆上游组，请确认组名后保存')
    await nextTick()
    dirtyReady.value = true
  } catch (error) {
    ElMessage.error((error as Error).message || '克隆失败')
  }
}

// ---- 行内节点编辑 ----
function openNodeEditor(index: number) {
  const node = nodes.value[index]
  if (!node) return
  editingIndex.value = index
  nodeErrors.value = {}
  Object.assign(draft, draftFromNode(node))
}

/** 点击行 / 编辑按钮：展开或收起；收起时自动提交草稿 */
function toggleNodeEditor(index: number) {
  if (editingIndex.value === index) {
    commitNodeEditor()
    return
  }
  if (editingIndex.value >= 0 && !commitNodeEditor()) return
  openNodeEditor(index)
}

/** 收起并保存：校验通过才写入节点数组；不通过保持展开并标红 */
function commitNodeEditor(): boolean {
  const index = editingIndex.value
  if (index < 0) return true
  const errors = validateNodeDraft(draft)
  nodeErrors.value = errors
  if (Object.keys(errors).length) {
    ElMessage.warning('请先修正标红的字段')
    return false
  }
  nodes.value[index] = nodeFromDraft(draft, nodes.value[index])
  resetNodeEditor()
  schedulePreview()
  return true
}

function onNodeRowClick(index: number, event: MouseEvent) {
  const target = event.target as HTMLElement | null
  if (
    target?.closest(
      'button, a, input, textarea, select, label, .el-switch, .drag-grip, .node-editor'
    )
  ) {
    return
  }
  toggleNodeEditor(index)
}

/** 新节点高级参数推荐值：max_fails / fail_timeout 取 nginx 文档示例，max_conns 取常用上限（可清空表示不限制） */
const NEW_NODE_DEFAULTS = { maxFails: '3', failTimeout: '30', maxConns: '100' }

function addNode() {
  if (editingIndex.value >= 0 && !commitNodeEditor()) return
  nodes.value.push({ server: '', status: 'none', enable: 1 })
  openNodeEditor(nodes.value.length - 1)
  Object.assign(draft, NEW_NODE_DEFAULTS)
  schedulePreview()
}

function clearNodeError(field: string) {
  if (nodeErrors.value[field]) delete nodeErrors.value[field]
}

function removeNode(index: number) {
  if (editingIndex.value === index) resetNodeEditor()
  else if (editingIndex.value > index) editingIndex.value -= 1
  nodes.value.splice(index, 1)
  schedulePreview()
}

function toggleNodeEnable(index: number, enable: boolean) {
  nodes.value[index].enable = enable ? 1 : 0
  if (editingIndex.value === index) draft.enable = enable
  schedulePreview()
}

// ---- 参数导入 ----
function openParamImport() {
  paramExisting.value = params.value.map((row) => row.name)
  paramImportVisible.value = true
}

function importParamRows(rows: ParsedParamRow[]) {
  const { added, updated, skipped } = mergeParsedParams(params.value, rows)
  ElMessage.success(
    `已导入参数：新增 ${added}，覆盖 ${updated}${skipped ? `，跳过重复 ${skipped}` : ''}`
  )
}

// ---- 保存 / 关闭 ----
/** 保存：上游组 + 节点 + 参数一起提交（后端是整体替换语义） */
async function submit() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (editingIndex.value >= 0 && !commitNodeEditor()) return
  const upstream: UpstreamRow = {
    ...form,
    id: cloneMode.value ? undefined : editingId.value,
    // switch 给的是 boolean，后端要 Integer
    monitor: form.monitor ? 1 : 0
  }
  const tactics = String(upstream.tactics ?? '').trim().toLowerCase()
  if (
    !nodes.value.some(
      (node) => isNodeEnabled(node.enable) && String(node.status ?? 'none') !== 'backup'
    )
  ) {
    ElMessage.error('负载均衡至少需要一个启用且非备用（backup）的节点')
    return
  }
  if (
    nodes.value.some(
      (node) =>
        isNodeEnabled(node.enable) &&
        (!String(node.server ?? '').trim() ||
          node.port === undefined ||
          node.port === null ||
          String(node.port).trim() === '')
    )
  ) {
    ElMessage.error('存在地址或端口未填写的启用节点')
    return
  }
  if (
    Number(upstream.proxyType ?? 0) === 0 &&
    (tactics === 'ip_hash' || tactics.startsWith('hash')) &&
    nodes.value.some((node) => String(node.status ?? '') === 'backup')
  ) {
    ElMessage.error(
      `${tactics} 策略不支持备用节点 backup，请改用轮询或 least_conn，或将节点状态改为正常`
    )
    return
  }
  saving.value = true
  try {
    await saveUpstream({ upstream, servers: nodes.value, params: params.value })
    ElMessage.success('已保存')
    formDirty.value = false
    visible.value = false
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  } finally {
    saving.value = false
  }
}

/** 有未保存修改时，关闭弹窗前先确认 */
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

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(`确认删除上游组「${row.name}」及其所有节点？`, '删除确认', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  await deleteUpstream(String(row.id))
  ElMessage.success('已删除')
  reload()
}

async function removeSelected() {
  const rows = [...selection.value]
  if (!rows.length) return
  const confirmed = await ElMessageBox.confirm(
    `确认删除选中的 ${rows.length} 个上游组及其所有节点？`,
    '批量删除',
    {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    }
  ).catch(() => false)
  if (!confirmed) return

  const result = await batchRemove(
    rows,
    (row) => deleteUpstream(String(row.id)),
    (row) => String(row.name || '未命名上游组'),
    '个上游组'
  )
  await reportBatchResult(result, '个上游组')
  selection.value = []
  reload()
}
</script>

<style scoped lang="scss">
/* 列表数据行 hover 反馈 */
.pro-list :deep(.el-table__body tr:hover > td.el-table__cell) {
  background-color: #f9fafb;
}

/* ---- 节点摘要（列表页与弹窗共用） ---- */
.node-lines {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
  padding: 1px 0;
}

.node-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  align-self: flex-start;
  max-width: 100%;
  min-width: 0;
}

.node-address {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  height: 18px;
  padding: 0 8px;
  overflow: hidden;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 10.5px;
  font-weight: 550;
  line-height: 1;
  color: #344054;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: #f2f4f7;
  border: 1px solid #e9ecf1;
  border-radius: 999px;
}

.node-params {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.node-param {
  display: inline-flex;
  gap: 2px;
  align-items: center;
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 10.5px;
  line-height: 18px;
  white-space: nowrap;
}

.param-key {
  color: #98a2b3;
}

.param-eq {
  color: #cbd5e1;
}

.param-number {
  font-weight: 600;
  color: #475467;
}

.param-duration {
  font-weight: 600;
  color: #475467;
}

.param-status {
  font-weight: 600;
  color: #b54708;
}

.param-extra {
  font-weight: 600;
  color: #475467;
}

.node-more {
  padding-left: 2px;
  font-size: 10px;
  color: #98a2b3;
}

/* ---- 弹窗骨架：头/底固定，内容区内部滚动（对齐反向代理弹窗） ---- */
:global(.upstream-dialog) {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 8vh);
  max-height: calc(100vh - 8vh);
  margin-bottom: 0 !important;
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
}

:global(.upstream-dialog .el-dialog__header) {
  flex: none;
  padding: 20px 24px;
  margin: 0;
  border-bottom: 1px solid #e5e7eb;
}

:global(.upstream-dialog .el-dialog__title) {
  font-size: 18px;
  font-weight: 600;
  color: #111827;
}

:global(.upstream-dialog .el-dialog__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
  overflow: hidden;
}

:global(.upstream-dialog .el-dialog__footer) {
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
}

/* ---- 分节卡片（对齐代理页扁平分节） ---- */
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
  margin-left: 2px;
  font-size: 11px;
  font-weight: 500;
  color: #667085;
  text-align: center;
  background: #f2f4f7;
  border-radius: 999px;
}

.sec-hint {
  font-size: 11px;
  color: #94a3b8;
}

.sec-grow {
  flex: 1;
}

.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
  align-items: start;
}

.field-hint {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.6;
  color: #94a3b8;
}

/* ---- 节点行卡片 ---- */
.node-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.node-row {
  background: #fff;
  border: 1px solid #eef2f6;
  border-radius: 8px;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.node-row:hover {
  border-color: #dbe3ef;
}

.node-row.is-open {
  border-color: #c7d2fe;
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.08);
}

.node-row.is-disabled .node-summary {
  opacity: 0.62;
}

.node-row.drag-ghost {
  opacity: 0.45;
  border-style: dashed;
  border-color: #6366f1;
}

.node-row.drop-before {
  box-shadow: 0 -2px 0 0 #6366f1;
}

.node-row.drop-after {
  box-shadow: 0 2px 0 0 #6366f1;
}

.node-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
  padding: 9px 12px;
  cursor: pointer;
}

.drag-grip {
  display: grid;
  flex: none;
  grid-template-columns: repeat(2, 3px);
  grid-auto-rows: 3px;
  gap: 3px;
  align-content: center;
  justify-content: center;
  width: 15px;
  height: 18px;
  color: #c3ccd9;
  cursor: grab;
  border-radius: 4px;

  &:hover {
    color: #6366f1;
    background: #eef2ff;
  }

  i {
    display: block;
    width: 3px;
    height: 3px;
    background: currentColor;
    border-radius: 50%;
  }
}

.node-list.drag-locked .drag-grip {
  cursor: not-allowed;
  opacity: 0.4;
}

.node-grow {
  flex: 1;
}

.nodes-empty {
  padding: 18px;
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
  border: 1px dashed #e2e8f0;
  border-radius: 8px;
}

.nodes-foot {
  margin-top: 10px;
}

.nodes-tip {
  font-size: 11px;
  color: #94a3b8;
}

/* ---- 行内编辑器 ---- */
.node-editor {
  padding: 4px 14px 14px;
  border-top: 1px dashed #eef2f6;
}

.ne-group {
  margin: 12px 0 8px;
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
}

.ne-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
  align-items: start;
}

.ne-full {
  grid-column: 1 / -1;
}

.field {
  min-width: 0;
  margin-bottom: 10px;
}

.field-label {
  display: block;
  padding-bottom: 5px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  color: #475569;

  .req {
    margin-left: 2px;
    color: #dc2626;
  }
}

.field-error {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #dc2626;
}

.node-editor {
  :deep(.el-input__wrapper) {
    min-height: 32px;
    border-radius: 7px;
  }

  :deep(.el-input.is-error .el-input__wrapper) {
    box-shadow: 0 0 0 1px #dc2626 inset;
  }
}

.input-suffix-text {
  font-size: 12px;
  color: #94a3b8;
}

/* ---- 参数区 ---- */
.params-collapse {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 2px 6px;
  font-size: 12px;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 5px;

  &:hover {
    color: #4f46e5;
    background: #eef2ff;
  }
}

.param-arrow {
  transition: transform 0.18s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.params-body {
  margin-top: 4px;
}

/* ---- 响应式（对齐代理页断点） ---- */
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

  .edit-layout .edit-preview {
    min-height: 0;
    border-top: 1px solid #333;
    border-left: 0;
  }
}

@media (max-width: 720px) {
  .grid-2,
  .ne-grid {
    grid-template-columns: 1fr;
  }

  .edit-main {
    padding: 20px 16px;
  }

  .edit-layout {
    height: auto;
    min-height: 0;
  }

  .edit-layout .edit-preview {
    min-height: 240px;
  }
}
</style>
