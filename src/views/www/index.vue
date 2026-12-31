<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="静态站点"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无静态站点"
      @selection-change="onSelectionChange"
      @row-click="openUpload"
    >
      <template #toolbar>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openCreate">新建站点</el-button>
      </template>

      <template #dir="{ row }">
        <div class="dir-cell">
          <span class="dir-text mono cell-strong" :title="formatDir(String(row.dir ?? ''))">
            {{ formatDir(String(row.dir ?? '')) }}
          </span>
          <el-tag
            v-if="bases.length && !splitByBases(String(row.dir ?? ''))"
            size="small"
            type="warning"
            class="legacy-tag"
          >
            历史路径
          </el-tag>
        </div>
      </template>

      <template #package="{ row }">
        <MetaChip
          :tone="row.packageStatus === 'uploaded' ? 'success' : 'neutral'"
          :muted="row.packageStatus === 'empty'"
        >
          {{ packageLabel(row.packageStatus) }}
        </MetaChip>
      </template>

      <template #descr="{ row }">
        <span class="muted">{{ row.descr || '—' }}</span>
      </template>

      <template #updateTime="{ row }">
        <span class="muted">{{ formatTime(row.updateTime) }}</span>
      </template>

      <template #actions="{ row }">
        <div class="row-actions">
          <button class="row-action" type="button" title="上传站点包" aria-label="上传站点包" @click="openUpload(row)">
            <el-icon><Upload /></el-icon>
          </button>
          <button class="row-action" type="button" title="备份与恢复" aria-label="备份与恢复" @click="openBackups(row)">
            <el-icon><FolderOpened /></el-icon>
          </button>
          <button class="row-action danger" type="button" title="删除" aria-label="删除" @click="removeOne(row)">
            <el-icon><Delete /></el-icon>
          </button>
        </div>
      </template>
    </ProTable>

    <ModalForm
      ref="formRef"
      title="新建站点"
      :fields="fields"
      label-position="top"
      :submit="save"
      @saved="onSaved"
    >
      <template #extra>
        <el-form-item label="存放位置" required>
          <el-select v-model="baseKey" style="width: 100%" placeholder="选择基础目录">
            <el-option
              v-for="base in bases"
              :key="base.key"
              :label="`${base.label} · ${base.dir}`"
              :value="base.key"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="目录名称" required :error="subNameError || undefined">
          <el-input
            v-model="subName"
            maxlength="64"
            placeholder="如 mysite（字母/数字/点/下划线/连字符，最长 64）"
          />
          <div class="field-hint">创建后不可修改</div>
        </el-form-item>
        <el-form-item v-if="showFullDir" label="全局路径">
          <div class="dir-preview">
            <code class="mono">{{ fullDir }}</code>
          </div>
        </el-form-item>
        <el-form-item label="站点包">
          <el-upload
            :key="'zip-' + uploadSeed"
            class="zip-drop"
            drag
            :auto-upload="false"
            :limit="1"
            :show-file-list="false"
            accept=".zip"
            :on-change="onFileChange"
            :on-remove="onFileRemove"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">拖拽 zip 到此处，或 <em>点击选择</em></div>
          </el-upload>
          <div v-if="file" class="upload-files">
            <MetaChip closable @close="clearFile">{{ file.name }}</MetaChip>
          </div>
          <div class="field-hint">可选：不传包也能先建站，之后在列表里上传站点包</div>
        </el-form-item>
      </template>
    </ModalForm>

    <!-- 上传站点包：只负责上传包，不能改目录 -->
    <el-dialog
      v-model="uploadVisible"
      title="上传站点包"
      width="min(560px, 94vw)"
      append-to-body
    >
      <div class="upload-site mono">{{ formatDir(String(uploadSite?.dir ?? '')) }}</div>
      <div class="upload-tip">上传前会自动备份当前站点，再用新包替换旧文件</div>
      <el-upload
        :key="'zip-' + uploadSeed"
        class="zip-drop"
        drag
        :auto-upload="false"
        :limit="1"
        :show-file-list="false"
        accept=".zip"
        :on-change="onFileChange"
        :on-remove="onFileRemove"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽 zip 到此处，或 <em>点击选择</em></div>
      </el-upload>
      <div v-if="file" class="upload-files">
        <MetaChip closable @close="clearFile">{{ file.name }}</MetaChip>
      </div>
      <template #footer>
        <el-button @click="uploadVisible = false">取消</el-button>
        <el-button type="primary" :loading="uploadSubmitting" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>

    <!-- 备份与恢复 -->
    <el-dialog
      v-model="backupVisible"
      title="备份与恢复"
      width="min(680px, 94vw)"
      class="www-backup-dialog"
      append-to-body
    >
      <div class="backup-site mono">{{ formatDir(String(backupSite?.dir ?? '')) }}</div>
      <div class="backup-toolbar">
        <span class="muted">备份保存在服务数据目录 www-backup 下；恢复会替换目录当前内容</span>
        <el-button size="small" type="primary" plain :loading="backupCreating" @click="createBackup">
          立即备份
        </el-button>
      </div>
      <el-table :data="backups" size="small" max-height="420" empty-text="暂无备份">
        <el-table-column label="备份时间" min-width="150">
          <template #default="{ row }">{{ formatTime(row.time) }}</template>
        </el-table-column>
        <el-table-column label="文件名" min-width="180">
          <template #default="{ row }"><span class="mono">{{ row.name }}</span></template>
        </el-table-column>
        <el-table-column label="大小" width="90">
          <template #default="{ row }">{{ formatSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130" align="right">
          <template #default="{ row }">
            <div class="row-actions">
              <button
                class="row-action"
                type="button"
                title="恢复此备份"
                aria-label="恢复此备份"
                @click="restoreBackup(row as WwwBackup)"
              >
                <el-icon><RefreshLeft /></el-icon>
              </button>
              <button
                class="row-action"
                type="button"
                title="下载备份"
                aria-label="下载备份"
                @click="downloadBackup(row as WwwBackup)"
              >
                <el-icon><Download /></el-icon>
              </button>
              <button
                class="row-action danger"
                type="button"
                title="删除备份"
                aria-label="删除备份"
                @click="removeBackup(row as WwwBackup)"
              >
                <el-icon><Delete /></el-icon>
              </button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Download, FolderOpened, RefreshLeft, Upload, UploadFilled } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import MetaChip from '@/components/MetaChip.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import { wwwApi, uploadZip, downloadWwwBackup, type WwwBase, type WwwBackup } from '@/api/crud'
import { batchRemove, reportBatchResult } from '@/composables/useBatchRemove'
import { formatTime } from '@/utils/format'

const tableRef = ref<{ reload: () => void }>()
const formRef = ref<{ open: (row?: Row) => void; close: () => void }>()
const selection = ref<Row[]>([])
const file = ref<File | null>(null)
const uploadSeed = ref(0)

// ---- 目标目录白名单（基础目录 + 子目录名） ----
const bases = ref<WwwBase[]>([])
const baseKey = ref('')
const subName = ref('')
const uploadVisible = ref(false)
const uploadSite = ref<Row | null>(null)
const uploadSubmitting = ref(false)

onMounted(async () => {
  try {
    bases.value = await wwwApi.bases()
    baseKey.value = bases.value[0]?.key ?? ''
  } catch {
    bases.value = []
  }
})

function trimSep(path: string): string {
  return path.replace(/[\\/]+$/, '')
}

/** 目录是否落在基础目录内；是则拆出基础目录与子目录（忽略大小写与分隔符差异，兼容 Windows） */
function splitByBases(dir: string): { baseKey: string; sub: string } | null {
  const raw = trimSep(String(dir ?? '')).replace(/\\/g, '/')
  for (const base of bases.value) {
    const baseRaw = trimSep(base.dir).replace(/\\/g, '/')
    if (raw.toLowerCase() === baseRaw.toLowerCase()) return { baseKey: base.key, sub: '' }
    if (raw.toLowerCase().startsWith(`${baseRaw.toLowerCase()}/`)) {
      return { baseKey: base.key, sub: raw.slice(baseRaw.length + 1) }
    }
  }
  return null
}

const selectedBase = computed(() => bases.value.find((base) => base.key === baseKey.value))
const fullDir = computed(() => {
  const base = selectedBase.value
  if (!base) return ''
  const sub = subName.value.trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
  const root = trimSep(base.dir)
  if (!sub) return root
  // 跟随基础目录的分隔符风格，避免 Windows 下出现 \ 与 / 混用
  const sep = root.includes('\\') ? '\\' : '/'
  return root + sep + sub.replace(/\//g, sep)
})

/** 历史数据可能混用分隔符：含反斜杠时统一为反斜杠显示 */
function formatDir(dir: string): string {
  return dir.includes('\\') ? dir.replace(/\//g, '\\') : dir
}

/** 站点包状态文案（中性标识，不区分颜色） */
function packageLabel(status: unknown): string {
  if (status === 'uploaded') return '已上传'
  if (status === 'empty') return '已清空'
  return '未上传'
}

const SUBDIR_MAX = 64
const SUBDIR_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/
const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i

/** 子目录名：1-64 位，字母/数字/点/下划线/连字符，字母或数字开头，不能是 Windows 保留名 */
function validateSubName(value: string): string | null {
  const text = value.trim()
  if (!text) return '请填写目录名称'
  if (text.length > SUBDIR_MAX) return `目录名称不能超过 ${SUBDIR_MAX} 个字符`
  if (!SUBDIR_PATTERN.test(text)) {
    return '目录名称只能包含字母、数字、点、下划线和连字符，且须以字母或数字开头'
  }
  if (text.endsWith('.')) return '目录名称不能以点结尾'
  if (WINDOWS_RESERVED.test(text.split('.')[0])) return '目录名称不能使用系统保留名'
  return null
}
/** 仅在用户已填写时展示格式错误，避免刚打开弹窗就飘红 */
const subNameError = computed(() => (subName.value.trim() ? validateSubName(subName.value) : null))
const showFullDir = computed(
  () => Boolean(subName.value.trim()) && !subNameError.value && Boolean(fullDir.value)
)

const columns: ProColumn[] = [
  { key: 'dir', label: '目录', slot: 'dir', minWidth: 380 },
  { key: 'descr', label: '备注', slot: 'descr', minWidth: 200 },
  { key: 'package', label: '站点包', slot: 'package', width: 96 },
  { key: 'updateTime', label: '更新时间', slot: 'updateTime', width: 160 },
  { key: 'actions', label: '操作', slot: 'actions', width: 220, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '目录 / 备注', width: 240 }
]

const fields: FormField[] = [
  { prop: 'descr', label: '备注', placeholder: '例如：官网静态页' }
]

async function loadRows(
  params: { curr: number; limit: number; keywords?: unknown; [key: string]: unknown },
  signal?: AbortSignal
) {
  const all = await wwwApi.list(signal)
  const keyword = String(params?.keywords ?? '').trim().toLowerCase()
  const rows = keyword
    ? all.filter((row) => `${row.dir ?? ''} ${row.descr ?? ''}`.toLowerCase().includes(keyword))
    : all
  return { count: rows.length, curr: 1, limit: rows.length, records: rows }
}

function reload() {
  tableRef.value?.reload()
}

function openCreate() {
  baseKey.value = bases.value[0]?.key ?? ''
  subName.value = ''
  file.value = null
  uploadSeed.value += 1
  formRef.value?.open({ descr: '' })
}

/** 上传站点包：只负责上传包，目标目录只读展示（创建后不可修改） */
function openUpload(row: Row) {
  uploadSite.value = row
  file.value = null
  uploadSeed.value += 1
  uploadVisible.value = true
}

async function submitUpload() {
  const site = uploadSite.value
  if (!site) return
  if (!file.value) {
    ElMessage.warning('请先选择站点 zip 包')
    return
  }
  uploadSubmitting.value = true
  try {
    const dirTemp = await uploadZip(file.value)
    await wwwApi.addOver({ id: site.id, dir: site.dir, descr: site.descr, dirTemp })
    ElMessage.success('站点包已上传')
    uploadVisible.value = false
    file.value = null
    uploadSeed.value += 1
    reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '上传失败')
  } finally {
    uploadSubmitting.value = false
  }
}

function onFileChange(uploadFile: { raw?: File }) {
  const raw = uploadFile.raw
  if (raw && raw.size > 200 * 1024 * 1024) {
    ElMessage.warning('站点包不能超过 200 MB')
    file.value = null
    return
  }
  file.value = raw ?? null
}

function onFileRemove() {
  file.value = null
}

function clearFile() {
  file.value = null
  uploadSeed.value += 1
}

async function save(values: Record<string, unknown>) {
  const subError = validateSubName(subName.value)
  if (subError) throw new Error(subError)
  if (!fullDir.value) throw new Error('请选择存放位置')
  // 站点包可选：不选包也能先建站
  let dirTemp: string | undefined
  if (file.value) dirTemp = await uploadZip(file.value)
  await wwwApi.addOver({ dir: fullDir.value, descr: values.descr, dirTemp })
  ElMessage.success(dirTemp ? '已创建站点并上传站点包' : '已创建站点，可稍后上传站点包')
  file.value = null
  uploadSeed.value += 1
}

function onSaved() {
  reload()
}

async function removeOne(row: Row) {
  const confirmed = await ElMessageBox.confirm(`确认删除站点「${row.dir}」？目录下的文件与备份将一并删除。`, '删除确认', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  await wwwApi.remove(String(row.id))
  ElMessage.success('已删除')
  reload()
}

async function removeSelected() {
  if (selection.value.length === 0) return
  const rows = [...selection.value]
  const confirmed = await ElMessageBox.confirm(`确认删除选中的 ${rows.length} 个站点？其目录文件与备份将一并删除。`, '批量删除', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return

  const result = await batchRemove(
    rows,
    (row) => wwwApi.remove(String(row.id)),
    (row) => String(row.dir ?? '未命名站点'),
    '个站点'
  )
  await reportBatchResult(result, '个站点')
  selection.value = []
  reload()
}

function onSelectionChange(rows: Row[]) {
  selection.value = rows
}

// ---- 备份与恢复 ----
const backupVisible = ref(false)
const backupSite = ref<Row | null>(null)
const backups = ref<WwwBackup[]>([])
const backupCreating = ref(false)

async function loadBackups() {
  if (!backupSite.value) return
  try {
    backups.value = await wwwApi.backups(String(backupSite.value.id))
  } catch {
    backups.value = []
  }
}

function openBackups(row: Row) {
  backupSite.value = row
  backupVisible.value = true
  void loadBackups()
}

async function createBackup() {
  if (!backupSite.value) return
  backupCreating.value = true
  try {
    await wwwApi.backup(String(backupSite.value.id))
    ElMessage.success('已创建备份')
    await loadBackups()
  } catch (error) {
    ElMessage.error((error as Error).message || '备份失败')
  } finally {
    backupCreating.value = false
  }
}

async function restoreBackup(row: WwwBackup) {
  const site = backupSite.value
  if (!site) return
  const confirmed = await ElMessageBox.confirm(
    `恢复将清空「${site.dir}」当前内容并替换为备份 ${row.name}，确认恢复？`,
    '恢复备份',
    { type: 'warning', confirmButtonText: '恢复', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  try {
    await wwwApi.restore(String(site.id), row.name)
    ElMessage.success('已恢复')
    await loadBackups()
  } catch (error) {
    ElMessage.error((error as Error).message || '恢复失败')
  }
}

async function downloadBackup(row: WwwBackup) {
  try {
    await downloadWwwBackup(String(backupSite.value?.id ?? ''), row.name)
  } catch (error) {
    ElMessage.error((error as Error).message || '下载失败')
  }
}

async function removeBackup(row: WwwBackup) {
  const site = backupSite.value
  if (!site) return
  const confirmed = await ElMessageBox.confirm(`确认删除备份 ${row.name}？`, '删除备份', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  try {
    await wwwApi.backupRemove(String(site.id), row.name)
    ElMessage.success('已删除备份')
    await loadBackups()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

function formatSize(bytes: number): string {
  if (!Number.isFinite(bytes)) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

</script>

<style scoped lang="scss">
.cell-strong {
  font-weight: 600;
}

.zip-drop {
  width: 100%;

  :deep(.el-upload) {
    width: 100%;
  }

  :deep(.el-upload-dragger) {
    padding: 18px 12px;
  }

  :deep(.el-icon--upload) {
    margin-bottom: 6px;
    font-size: 34px;
    color: var(--primary);
  }
}

.upload-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.legacy-tag {
  flex: none;
}

.dir-cell {
  display: flex;
  align-items: center;
  width: 100%;
  min-width: 0;
}

.dir-text {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-site {
  margin-bottom: 12px;
  font-size: 12px;
  color: #334155;
  word-break: break-all;
}

.upload-tip {
  margin-bottom: 10px;
  font-size: 12px;
  color: #94a3b8;
}

.dir-preview {
  display: flex;
  gap: 8px;
  align-items: baseline;
  padding: 7px 10px;
  background: #f8fafc;
  border: 1px solid #eef2f6;
  border-radius: 6px;
}

.dir-preview code {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: #334155;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-error {
  font-size: 11.5px;
  color: #dc2626;
}

.backup-site {
  margin-bottom: 10px;
  font-size: 12px;
  color: #334155;
}

.backup-toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

/* 弹窗限高：表格内部滚动，body 兜底滚动，避免撑满屏幕 */
:global(.www-backup-dialog .el-dialog__body) {
  max-height: calc(100vh - 210px);
  overflow: auto;
}
</style>
