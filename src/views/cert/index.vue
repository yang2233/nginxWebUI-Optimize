<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="证书管理"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadPage"
      row-clickable
      empty-text="还没有证书"
      @row-click="openEdit"
    >
      <template #toolbar>
        <el-button size="small" @click="openUpload">上传证书</el-button>
        <el-button size="small" type="primary" @click="openCreate">新增证书</el-button>
      </template>

      <template #domain="{ row }">
        <div v-if="domainList(row).length" class="cert-domains">
          <span v-for="domain in domainList(row)" :key="domain" class="cert-domain">
            {{ domain }}
          </span>
        </div>
        <span v-else class="muted">未解析</span>
      </template>

      <template #descr="{ row }">
        <span class="muted">{{ row.descr || '—' }}</span>
      </template>

      <template #type="{ row }">
        <span class="cert-type-cell">
          <MetaChip>{{ typeLabel(row) }}</MetaChip>
          <MetaChip v-if="row.autoRenew" tone="success">自动续签</MetaChip>
        </span>
      </template>

      <template #expire="{ row }">
        <MetaChip
          v-if="certFileBroken(row)"
          tone="danger"
          :title="String(row.fileError || '证书文件不可用')"
          :aria-label="`${certFileLabel(row)}：${row.fileError || '证书文件不可用'}`"
        >
          {{ certFileLabel(row) }}
        </MetaChip>
        <div v-else-if="row.endTime" class="cell-stack">
          <span class="mono">{{ formatDate(row.endTime) }}</span>
          <span :class="daysLeft(row) !== null && daysLeft(row)! <= 15 ? 'warn' : 'muted'">
            {{ expireText(row) }}
          </span>
        </div>
        <span v-else class="muted">未签发</span>
      </template>

      <template #actions="{ row }">
        <div class="row-actions cert-actions">
          <el-button v-if="row.type !== 1" link type="primary" @click="apply(row)">
            {{ row.pem ? '续签' : '签发' }}
          </el-button>
          <el-button v-if="row.type === 2 && !row.pem" link type="primary" @click="showCodes(row)">解析记录</el-button>
          <button
            v-if="row.pem"
            type="button"
            class="row-action"
            title="下载"
            aria-label="下载"
            @click.stop="download(row)"
          >
            <el-icon><Download /></el-icon>
          </button>
          <RowActions @edit="openEdit(row)" @remove="removeOne(row)" />
        </div>
      </template>
    </ProTable>

    <!-- 新增 / 编辑：字段随"获取方式"和"DNS 服务商"变化 -->
    <ModalForm
      ref="formRef"
      :title="editingId ? '编辑证书' : '新增证书'"
      :fields="certFields"
      width="min(640px, 94vw)"
      class="cert-form-dialog"
      align-center
      compact
      :submit="save"
      @saved="reload"
      @change="onFormChange"
    >
      <template #footer-extra="{ model }">
        <el-button v-if="formType === 1" :loading="parsingPath" @click="parseFromPath(model)">
          解析适用域名
        </el-button>
      </template>
    </ModalForm>

    <!-- 上传已有证书文件 -->
    <el-dialog
      v-model="uploadVisible"
      title="上传证书"
      width="min(640px, 94vw)"
      class="cert-upload-dialog"
      :close-on-click-modal="false"
    >
      <el-form label-position="top">
        <el-form-item label="适用域名">
          <el-input v-model="uploadForm.domain" placeholder="选择证书文件或粘贴内容后自动解析，也可手动修改" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="uploadForm.descr" placeholder="例如：生产主站证书" />
        </el-form-item>
        <el-form-item label="上传方式">
          <el-radio-group v-model="uploadMode" size="small">
            <el-radio-button value="file">上传文件</el-radio-button>
            <el-radio-button value="paste">粘贴内容</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <template v-if="uploadMode === 'file'">
          <div class="upload-pair">
            <el-form-item label="证书文件" required>
              <el-upload
                :key="'pem-' + uploadSeed"
                class="cert-drop"
                drag
                :auto-upload="false"
                :limit="1"
                :show-file-list="false"
                accept=".pem,.crt,.cer"
                :on-change="onPemChange"
                :on-remove="() => (uploadForm.pem = undefined)"
              >
                <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
                <div class="el-upload__text">拖拽证书到此处，或 <em>点击选择</em></div>
              </el-upload>
              <div v-if="uploadForm.pem" class="upload-files">
                <MetaChip closable @close="clearPem">{{ uploadForm.pem.name }}</MetaChip>
              </div>
            </el-form-item>
            <el-form-item label="私钥文件" required>
              <el-upload
                :key="'key-' + uploadSeed"
                class="cert-drop"
                drag
                :auto-upload="false"
                :limit="1"
                :show-file-list="false"
                accept=".key,.pem"
                :on-change="onKeyChange"
                :on-remove="() => (uploadForm.key = undefined)"
              >
                <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
                <div class="el-upload__text">拖拽私钥到此处，或 <em>点击选择</em></div>
              </el-upload>
              <div v-if="uploadForm.key" class="upload-files">
                <MetaChip closable @close="clearKey">{{ uploadForm.key.name }}</MetaChip>
              </div>
            </el-form-item>
          </div>
        </template>

        <template v-else>
          <el-form-item label="证书内容" required>
            <el-input
              v-model="pastedPem"
              type="textarea"
              :rows="5"
              spellcheck="false"
              placeholder="-----BEGIN CERTIFICATE-----"
            />
          </el-form-item>
          <el-form-item label="私钥内容" required>
            <el-input
              v-model="pastedKey"
              type="textarea"
              :rows="5"
              spellcheck="false"
              placeholder="-----BEGIN PRIVATE KEY-----"
            />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="uploadVisible = false">取消</el-button>
        <el-button type="primary" :loading="uploading || parsing" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>

    <!-- 签发进度 -->
    <el-dialog
      v-model="applyVisible"
      :title="applyTitle"
      width="min(560px, 94vw)"
      :close-on-click-modal="false"
      :show-close="!applyRunning"
    >
      <div v-if="applyRunning" class="progress-box">
        <el-icon class="is-loading" :size="26"><Loading /></el-icon>
        <div>
          <div class="strong">{{ applyText }}</div>
          <div class="muted">acme.sh 正在与 CA 交互，最长约 3 分钟，请勿关闭页面</div>
        </div>
      </div>
      <pre v-if="applyOutput" class="terminal">{{ applyOutput }}</pre>
      <template #footer>
        <el-button :disabled="applyRunning" @click="applyVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- acme-dns 模式的解析记录 -->
    <el-dialog v-model="codeVisible" title="需要手动添加的解析记录" width="min(700px, 94vw)">
      <el-table :data="codes" size="small">
        <el-table-column prop="domain" label="主机记录" min-width="220" />
        <el-table-column prop="type" label="类型" width="90" />
        <el-table-column prop="value" label="记录值" min-width="240" />
      </el-table>
      <div class="muted code-tip">添加完成后回到本页点「签发」，acme-dns 会自动完成验证。</div>
      <template #footer>
        <el-button @click="codeVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onDeactivated, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Download, Loading, UploadFilled } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import RowActions from '@/components/RowActions.vue'
import { uploadFile } from '@/api/crud'
import {
  DNS_CRED_FIELDS,
  DNS_PROVIDERS,
  applyCert,
  fetchCertDetail,
  deleteCert,
  downloadCert,
  fetchCertCodes,
  fetchCertPage,
  parseCertDomains,
  saveCert,
  type CertCode,
  type CertRow
} from '@/api/cert'
import { formatDate } from '@/utils/format'

const tableRef = ref<{ reload: () => void }>()
const formRef = ref<{ open: (row?: Row) => void }>()

const editingId = ref<string | undefined>()
const formValues = ref<Record<string, unknown>>({})

const applyVisible = ref(false)
const applyRunning = ref(false)
const applyTitle = ref('签发证书')
const applyText = ref('')
const applyOutput = ref('')

const codeVisible = ref(false)
const codes = ref<CertCode[]>([])

const uploadVisible = ref(false)
const uploading = ref(false)
const parsing = ref(false)
const uploadMode = ref<'file' | 'paste'>('file')
const pastedPem = ref('')

/** 粘贴模式：内容变化防抖自动解析适用域名（与选文件自动解析同规则：域名为空才回填） */
let pasteParseTimer: ReturnType<typeof setTimeout> | undefined
watch(pastedPem, (text) => {
  if (uploadMode.value !== 'paste') return
  const value = text.trim()
  if (!value) return
  if (pasteParseTimer) clearTimeout(pasteParseTimer)
  pasteParseTimer = setTimeout(async () => {
    parsing.value = true
    try {
      const file = new File([value], 'paste.pem', { type: 'application/x-pem-file' })
      const domains = await parseCertDomains({ file })
      if (!uploadForm.domain.trim()) uploadForm.domain = domains.join(',')
    } catch {
      // 解析失败保留手动填写入口
    } finally {
      parsing.value = false
    }
  }, 500)
})
const pastedKey = ref('')
const uploadSeed = ref(0)
const uploadForm = reactive<{ domain: string; descr: string; pem?: File; key?: File }>({
  domain: '',
  descr: '',
  pem: undefined,
  key: undefined
})

const columns: ProColumn[] = [
  { key: 'domain', label: '适用域名', slot: 'domain', minWidth: 300 },
  { key: 'descr', label: '备注', slot: 'descr', minWidth: 180 },
  { key: 'expire', label: '到期时间', slot: 'expire', width: 150 },
  { key: 'type', label: '类型', slot: 'type', width: 168 },
  { key: 'actions', label: '操作', slot: 'actions', width: 300, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '域名', width: 220 }
]

const formType = computed(() => Number(formValues.value.type ?? 0))
const formDns = computed(() => String(formValues.value.dnsType ?? ''))

/** 泛域名、普通域名、IP 都允许；空值交给 required 规则 */
function validateDomains(value: unknown): string | null {
  const raw = String(value ?? '').trim()
  if (!raw) return null
  const list = raw.split(/[,\s]+/).filter(Boolean)
  const domainRe = /^(\*\.)?([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/i
  const ipRe = /^\d{1,3}(\.\d{1,3}){3}$/
  const bad = list.find((item) => !domainRe.test(item) && !ipRe.test(item))
  return bad ? `「${bad}」不是有效的域名（泛域名写 *.example.com）` : null
}

const certFields = computed<FormField[]>(() => {
  const fields: FormField[] = [
    {
      prop: 'domain',
      label: '适用域名',
      required: formType.value !== 1,
      validator: validateDomains,
      placeholder:
        formType.value === 1
          ? '留空自动从证书解析；也可手动填写'
          : 'a.com 或 a.com,www.a.com；泛域名写 *.a.com'
    },
    {
      prop: 'descr',
      label: '备注',
      placeholder: '例如：生产主站证书'
    },
    {
      prop: 'type',
      label: '获取方式',
      type: 'select',
      options: [
        { label: '申请证书（DNS API 自动验证）', value: 0 },
        { label: '指定本地路径', value: 1 },
        { label: 'DNS 验证（acme-dns）', value: 2 }
      ]
    }
  ]

  if (formType.value === 0) {
    fields.push({ prop: 'dnsType', label: 'DNS 服务商', type: 'select', options: DNS_PROVIDERS })
    for (const cred of DNS_CRED_FIELDS[formDns.value] ?? []) {
      fields.push({ prop: cred.prop, label: cred.label, placeholder: cred.label })
    }
    fields.push({
      prop: 'encryption',
      label: '密钥类型',
      type: 'select',
      options: [
        { label: 'RSA 2048', value: 'RSA' },
        { label: 'ECC 256', value: 'ECC' }
      ]
    })
  } else if (formType.value === 1) {
    fields.push({
      prop: 'pem',
      label: '证书路径',
      placeholder: '/home/nginxWebUI/cert/a.com.pem'
    })
    fields.push({
      prop: 'key',
      label: '私钥路径',
      placeholder: '/home/nginxWebUI/cert/a.com.key'
    })
  } else {
    fields.push({
      prop: 'encryption',
      label: '密钥类型',
      type: 'select',
      options: [
        { label: 'RSA 2048', value: 'RSA' },
        { label: 'ECC 256', value: 'ECC' }
      ]
    })
  }

  if (formType.value !== 1) {
    fields.push({
      prop: 'autoRenew',
      label: '到期自动续签',
      type: 'switch',
      hint: '到期前 30 天自动续签并重载 nginx（仅 Linux 生效）'
    })
  }

  return fields
})

function typeLabel(row: Row): string {
  if (row.type === 1) return row.source === 'upload' ? '上传证书' : '指定路径'
  if (row.type === 2) return 'DNS 验证'
  return '自动签发'
}

function domainList(row: Row): string[] {
  return String(row.domain ?? '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

function daysLeft(row: Row): number | null {
  const end = Number(row.endTime ?? 0)
  if (!end) return null
  return Math.ceil((end - Date.now()) / 86400000)
}

/** 证书文件被移除 / 损坏：列表需明确显示异常，不能继续展示正常到期状态 */
function certFileBroken(row: Row): boolean {
  return row.fileState === 'missing' || row.fileState === 'invalid'
}

function certFileLabel(row: Row): string {
  return row.fileState === 'missing' ? '证书文件缺失' : '证书文件无效'
}

/** 过期后不要再显示"剩 0 天"，那会被读成"今天到期" */
function expireText(row: Row): string {
  const days = daysLeft(row)
  if (days === null) return '—'
  if (days < 0) return `已过期 ${Math.abs(days)} 天`
  return `剩 ${days} 天`
}

function onFormChange(values: Record<string, unknown>) {
  formValues.value = values
}

async function loadPage(
  params: { curr: number; limit: number; [key: string]: unknown },
  signal?: AbortSignal
) {
  const page = await fetchCertPage(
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

function openCreate() {
  editingId.value = undefined
  formValues.value = { type: 0, dnsType: 'ali', encryption: 'RSA', autoRenew: false }
  formRef.value?.open({ domain: '', type: 0, dnsType: 'ali', encryption: 'RSA', autoRenew: false })
}

function openUpload() {
  uploadForm.domain = ''
  uploadForm.descr = ''
  uploadForm.pem = undefined
  uploadForm.key = undefined
  uploadMode.value = 'file'
  pastedPem.value = ''
  pastedKey.value = ''
  uploadSeed.value += 1
  uploadVisible.value = true
}

async function onPemChange(file: { raw?: File }) {
  uploadForm.pem = file.raw
  if (!file.raw) return
  parsing.value = true
  try {
    const domains = await parseCertDomains({ file: file.raw })
    if (!uploadForm.domain.trim()) uploadForm.domain = domains.join(',')
  } catch {
    // 解析失败时保留手动填写入口
  } finally {
    parsing.value = false
  }
}

/** 新增/编辑表单：按 pem 路径解析适用域名并回填 */
const parsingPath = ref(false)
async function parseFromPath(model: Record<string, unknown>) {
  const path = String(model.pem ?? '').trim()
  if (!path) {
    ElMessage.warning('请先填写证书路径')
    return
  }
  parsingPath.value = true
  try {
    const domains = await parseCertDomains({ path })
    model.domain = domains.join(',')
    ElMessage.success(`已解析 ${domains.length} 个适用域名`)
  } catch (error) {
    ElMessage.error((error as Error).message || '解析失败')
  } finally {
    parsingPath.value = false
  }
}

function onKeyChange(file: { raw?: File }) {
  uploadForm.key = file.raw
}

function clearPem() {
  uploadForm.pem = undefined
  uploadSeed.value += 1
}

function clearKey() {
  uploadForm.key = undefined
  uploadSeed.value += 1
}

async function submitUpload() {
  let domain = uploadForm.domain.trim()
  let pemFile = uploadForm.pem
  let keyFile = uploadForm.key

  if (uploadMode.value === 'paste') {
    const pemText = pastedPem.value.trim()
    const keyText = pastedKey.value.trim()
    if (!pemText || !keyText) {
      ElMessage.warning('请粘贴证书内容和私钥内容')
      return
    }
    const baseName = domain.replace(/[^A-Za-z0-9._-]/g, '_') || 'certificate'
    pemFile = new File([pemText], `${baseName}.pem`, { type: 'application/x-pem-file' })
    keyFile = new File([keyText], `${baseName}.key`, { type: 'application/x-pem-file' })
  }

  if (!pemFile || !keyFile) {
    ElMessage.warning('请选择或粘贴证书文件和私钥文件')
    return
  }
  if (!domain) {
    try {
      const domains = await parseCertDomains({ file: pemFile })
      domain = domains.join(',')
      uploadForm.domain = domain
    } catch {
      // ignore and fall through to warning
    }
  }
  if (!domain) {
    ElMessage.warning('未能解析出域名，请手动填写')
    return
  }

  uploading.value = true
  try {
    const [pem, key] = await Promise.all([uploadFile(pemFile), uploadFile(keyFile)])
    await saveCert({ domain, descr: uploadForm.descr.trim(), source: 'upload', type: 1, pem, key })
    ElMessage.success(uploadMode.value === 'paste' ? '证书已保存' : '证书已上传')
    uploadVisible.value = false
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '上传失败')
  } finally {
    uploading.value = false
  }
}

async function openEdit(row: Row) {
  editingId.value = String(row.id)
  // 列表不返回 DNS 凭证，编辑时取 detail 全量字段
  let full: Row = row
  try {
    full = ((await fetchCertDetail(String(row.id))) as unknown as Row) ?? row
  } catch {
    full = row
  }
  formValues.value = { ...full }
  formRef.value?.open({
    ...full,
    encryption: full.encryption ?? 'RSA'
  })
}

async function save(values: Record<string, unknown>) {
  const payload = { ...values } as unknown as CertRow
  payload.type = Number(values.type ?? 0)
  // 切换了获取方式后，把不适用的字段清掉，避免后端存到无意义的数据
  if (payload.type !== 1) {
    delete payload.pem
    delete payload.key
  }
  await saveCert(payload)
  ElMessage.success('已保存')
}

async function apply(row: Row) {
  const isRenew = Boolean(row.pem)
  const action = isRenew ? '续签' : '签发'
  const confirmed = await ElMessageBox.confirm(
    `确认${action}「${row.domain}」？签发过程最长约 3 分钟。`,
    `${action}证书`,
    { type: 'info', confirmButtonText: action, cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return

  applyTitle.value = `${action}证书 · ${row.domain}`
  applyText.value = `${action}中…`
  applyOutput.value = ''
  applyRunning.value = true
  applyVisible.value = true

  try {
    await applyCert(String(row.id), isRenew ? 'renew' : 'issue')
    applyRunning.value = false
    applyVisible.value = false
    ElMessage.success(`${action}成功`)
    reload()
  } catch (error) {
    applyRunning.value = false
    applyText.value = `${action}失败`
    applyOutput.value = (error as Error).message || '未知错误'
  }
}

async function showCodes(row: Row) {
  codes.value = (await fetchCertCodes(String(row.id))) ?? []
  codeVisible.value = true
}

async function download(row: Row) {
  try {
    const name = await downloadCert(String(row.id))
    ElMessage.success(`已开始下载：${name}`)
  } catch (error) {
    ElMessage.error((error as Error).message || '下载失败')
  }
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(
    `确认删除证书「${row.domain}」？本地证书文件也会一并删除。`,
    '删除确认',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return

  try {
    await deleteCert(String(row.id))
    ElMessage.success('已删除')
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

/** 离开被缓存的页面时收起弹窗；签发进行中保留进度弹窗 */
onDeactivated(() => {
  uploadVisible.value = false
  codeVisible.value = false
  if (!applyRunning.value) applyVisible.value = false
})
</script>

<style scoped lang="scss">
.cert-type-cell {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.cert-domains {
  display: flex;
  flex-wrap: wrap;
  gap: 3px 10px;
}

.cert-domain {
  font-family: ui-monospace, Consolas, "Cascadia Code", monospace;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  color: #1d2939;
  letter-spacing: -0.01em;
}

.cell-stack {
  display: flex;
  flex-direction: column;
  gap: 2px;

  .cell-strong {
    font-weight: 600;
  }

  .muted {
    font-size: 11px;
  }

  .warn {
    font-size: 11px;
    color: var(--warn-ink);
  }
}

.cert-actions {
  flex-wrap: wrap;
  row-gap: 4px;
}

.progress-box {
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 8px 4px 16px;

  .strong {
    font-weight: 600;
  }

  .muted {
    margin-top: 4px;
    font-size: 12px;
  }
}

.terminal {
  max-height: 260px;
  padding: 12px;
}

.code-tip {
  margin-top: 10px;
  font-size: 12px;
}

.upload-pair {
  display: flex;
  gap: 18px;
  align-items: flex-start;

  :deep(.el-form-item) {
    flex: 1;
    min-width: 0;
    margin-bottom: 12px;
  }
}

.cert-drop {
  width: 100%;

  :deep(.el-upload) {
    width: 100%;
  }

  :deep(.el-upload-dragger) {
    padding: 14px 8px;
  }

  :deep(.el-icon--upload) {
    margin-bottom: 5px;
    font-size: 28px;
    color: var(--primary);
  }

  :deep(.el-upload__text) {
    font-size: 11px;
  }
}

.upload-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 7px;
}
</style>
