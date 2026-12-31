<template>
  <div class="backup-page">
    <SegmentedSwitch v-model="tab" :tabs="backupTabs" aria-label="备份类型" />

    <ProTable
      v-if="tab === 'nginx'"
      ref="nginxTable"
      title="线上 nginx 配置"
      desc="上线前自动备份；恢复只覆盖线上文件"
      :columns="nginxColumns"
      :load="loadNginxRows"
      empty-text="还没有线上配置备份"
    >
      <template #toolbar>
        <el-button
          v-if="auth.isSuper"
          size="small"
          :loading="backingUp === 'nginx'"
          :disabled="backingUp !== null"
          @click="createNginx"
        >
          立即备份
        </el-button>
        <el-button v-if="auth.isSuper" size="small" type="danger" plain @click="clearNginx">清空</el-button>
      </template>

      <template #time="{ row }">
        <span class="mono">{{ row.time }}</span>
      </template>
      <template #descr="{ row }">
        <span :class="{ muted: !row.descr }">{{ row.descr || '—' }}</span>
      </template>
      <template #files="{ row }">
        <span>{{ row.fileCount }} 个</span>
      </template>
      <template #ops="{ row }">
        <div class="row-actions">
          <button type="button" class="row-action" title="下载" aria-label="下载" @click.stop="downloadNginx(row)">
            <el-icon><Download /></el-icon>
          </button>
          <button
            v-if="auth.isSuper"
            type="button"
            class="row-action"
            title="恢复"
            aria-label="恢复"
            @click.stop="restoreNginx(row)"
          >
            <el-icon><RefreshLeft /></el-icon>
          </button>
          <button
            v-if="auth.isSuper"
            type="button"
            class="row-action danger"
            title="删除"
            aria-label="删除"
            @click.stop="removeNginx(row)"
          >
            <el-icon><Delete /></el-icon>
          </button>
        </div>
      </template>
    </ProTable>

    <ProTable
      v-else
      ref="dbTable"
      title="数据库配置"
      desc="恢复后需重新上线；仅超级管理员可下载和恢复"
      :columns="dbColumns"
      :load="loadDbRows"
      empty-text="还没有数据库备份"
    >
      <template #toolbar>
        <el-button
          v-if="auth.isSuper"
          size="small"
          :loading="backingUp === 'db'"
          :disabled="backingUp !== null"
          @click="createDb"
        >
          立即备份
        </el-button>
        <el-button v-if="auth.isSuper" size="small" @click="fileInput?.click()">导入备份</el-button>
        <el-button size="small" @click="downloadLog">下载运行日志</el-button>
        <el-button v-if="auth.isSuper" size="small" type="danger" plain @click="clearDb">清空</el-button>
        <input ref="fileInput" type="file" accept=".json,application/json" hidden @change="onImportFile" />
      </template>

      <template #time="{ row }">
        <span class="mono">{{ row.time }}</span>
      </template>
      <template #descr="{ row }">
        <span :class="{ muted: !row.descr }">{{ row.descr || '—' }}</span>
      </template>
      <template #rows="{ row }">
        <span>{{ row.rowCount }} 条</span>
      </template>
      <template #ops="{ row }">
        <div v-if="auth.isSuper" class="row-actions">
          <button type="button" class="row-action" title="下载" aria-label="下载" @click.stop="downloadDb(row)">
            <el-icon><Download /></el-icon>
          </button>
          <button type="button" class="row-action" title="恢复" aria-label="恢复" @click.stop="restoreDb(row)">
            <el-icon><RefreshLeft /></el-icon>
          </button>
          <button type="button" class="row-action danger" title="删除" aria-label="删除" @click.stop="removeDb(row)">
            <el-icon><Delete /></el-icon>
          </button>
        </div>
      </template>
    </ProTable>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Download, RefreshLeft } from '@element-plus/icons-vue'
import ProTable, { type ProColumn, type Row } from '@/components/ProTable.vue'
import SegmentedSwitch from '@/components/SegmentedSwitch.vue'
import type { PageResult } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import {
  createDbBackup,
  createNginxBackup,
  deleteAllDbBackups,
  deleteAllNginxBackups,
  deleteDbBackup,
  deleteNginxBackup,
  downloadDbBackup,
  downloadNginxBackup,
  downloadRuntimeLog,
  fetchDbBackups,
  fetchNginxBackups,
  importDbBackup,
  restoreDbBackup,
  restoreNginxBackup,
  type DbBackupRow,
  type NginxBackupRow
} from '@/api/backup'

type Tab = 'nginx' | 'db'
type TableRef = { reload: () => void }

const auth = useAuthStore()
const tab = ref<Tab>('nginx')
const backupTabs = [
  { label: '线上配置', value: 'nginx' },
  { label: '数据库配置', value: 'db' }
]
const nginxTable = ref<TableRef>()
const dbTable = ref<TableRef>()
const fileInput = ref<HTMLInputElement>()
const backingUp = ref<'nginx' | 'db' | null>(null)

const nginxColumns: ProColumn[] = [
  { key: 'time', label: '备份时间', slot: 'time', width: 210 },
  { key: 'descr', label: '注释', slot: 'descr', minWidth: 260 },
  { key: 'fileCount', label: '文件', slot: 'files', width: 100 },
  { key: 'ops', label: '操作', slot: 'ops', width: 170, align: 'right' }
]

const dbColumns: ProColumn[] = [
  { key: 'time', label: '备份时间', slot: 'time', width: 210 },
  { key: 'descr', label: '注释', slot: 'descr', minWidth: 260 },
  { key: 'rowCount', label: '记录数', slot: 'rows', width: 100 },
  { key: 'ops', label: '操作', slot: 'ops', width: 170, align: 'right' }
]

async function loadNginxRows(
  params: { curr: number; limit: number },
  signal?: AbortSignal
): Promise<PageResult<Row>> {
  const data = await fetchNginxBackups({ curr: params.curr, limit: params.limit }, signal)
  return {
    count: data.count,
    curr: data.curr,
    limit: data.limit,
    records: (data.records ?? []) as unknown as Row[]
  }
}

async function loadDbRows(
  params: { curr: number; limit: number },
  signal?: AbortSignal
): Promise<PageResult<Row>> {
  const data = await fetchDbBackups({ curr: params.curr, limit: params.limit }, signal)
  return {
    count: data.count,
    curr: data.curr,
    limit: data.limit,
    records: (data.records ?? []) as unknown as Row[]
  }
}

async function promptComment(title: string, placeholder: string): Promise<string | null> {
  const result = await ElMessageBox.prompt('请填写本次备份的注释', title, {
    confirmButtonText: '备份',
    cancelButtonText: '取消',
    inputPlaceholder: placeholder,
    inputValidator: (value) => (String(value ?? '').trim() ? true : '请填写注释')
  }).catch(() => null)
  if (!result) return null
  return String(result.value ?? '').trim()
}

async function createNginx() {
  if (backingUp.value) return
  const descr = await promptComment('立即备份线上配置', '例如：发布订单接口前')
  if (!descr) return
  backingUp.value = 'nginx'
  const loading = ElLoading.service({
    lock: true,
    text: '正在备份线上配置，请稍候…',
    background: 'rgba(10, 18, 32, 0.35)'
  })
  try {
    await createNginxBackup(descr)
    ElMessage.success('线上配置备份完成')
    nginxTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '备份失败')
  } finally {
    loading.close()
    backingUp.value = null
  }
}

async function createDb() {
  if (backingUp.value) return
  const descr = await promptComment('立即备份数据库', '例如：升级前全量备份')
  if (!descr) return
  backingUp.value = 'db'
  const loading = ElLoading.service({
    lock: true,
    text: '正在备份数据库配置，请稍候…',
    background: 'rgba(10, 18, 32, 0.35)'
  })
  try {
    await createDbBackup(descr)
    ElMessage.success('数据库配置备份完成')
    dbTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '备份失败')
  } finally {
    loading.close()
    backingUp.value = null
  }
}

async function downloadNginx(row: NginxBackupRow | Record<string, any>) {
  try {
    await downloadNginxBackup(row as NginxBackupRow)
  } catch (error) {
    ElMessage.error((error as Error).message || '下载失败')
  }
}

async function restoreNginx(row: NginxBackupRow | Record<string, any>) {
  const item = row as NginxBackupRow
  const confirmed = await ElMessageBox.confirm(
    `将恢复 ${item.time} 的线上 nginx.conf 与 conf.d。\n\n只恢复线上文件，不修改数据库配置。`,
    '恢复线上配置',
    { type: 'warning', confirmButtonText: '恢复', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  try {
    await restoreNginxBackup(item.id)
    ElMessage.success('线上配置已恢复；当前 nginx 进程尚未重载')
    nginxTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '恢复失败')
  }
}

async function restoreDb(row: DbBackupRow | Record<string, any>) {
  const item = row as DbBackupRow
  const confirmed = await ElMessageBox.confirm(
    `将恢复 ${item.time} 的整库配置。\n\n只恢复数据库配置，不会自动更新 nginx 文件；恢复后请到「配置上线」执行上线并重载。`,
    '恢复数据库配置',
    { type: 'warning', confirmButtonText: '恢复', cancelButtonText: '取消' }
  ).catch(() => false)
  if (!confirmed) return
  try {
    await restoreDbBackup(item.id)
    ElMessage.success('数据库配置已恢复，请到「配置上线」重新上线')
    dbTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '恢复失败')
  }
}

async function removeNginx(row: NginxBackupRow | Record<string, any>) {
  const item = row as NginxBackupRow
  const confirmed = await ElMessageBox.confirm(`确认删除 ${item.time} 的备份？`, '删除备份', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  try {
    await deleteNginxBackup(item.id)
    ElMessage.success('已删除')
    nginxTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

async function removeDb(row: DbBackupRow | Record<string, any>) {
  const item = row as DbBackupRow
  const confirmed = await ElMessageBox.confirm(`确认删除 ${item.time} 的数据库备份？`, '删除备份', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  try {
    await deleteDbBackup(item.id)
    ElMessage.success('已删除')
    dbTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  }
}

async function clearNginx() {
  const confirmed = await ElMessageBox.confirm('将删除全部线上配置备份，确认继续？', '清空线上配置备份', {
    type: 'warning',
    confirmButtonText: '全部删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  try {
    await deleteAllNginxBackups()
    ElMessage.success('已清空')
    nginxTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

async function clearDb() {
  const confirmed = await ElMessageBox.confirm('将删除全部数据库备份，确认继续？', '清空数据库备份', {
    type: 'warning',
    confirmButtonText: '全部删除',
    cancelButtonText: '取消'
  }).catch(() => false)
  if (!confirmed) return
  try {
    await deleteAllDbBackups()
    ElMessage.success('已清空')
    dbTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
}

async function downloadDb(row: DbBackupRow | Record<string, any>) {
  try {
    await downloadDbBackup(row as DbBackupRow)
  } catch (error) {
    ElMessage.error((error as Error).message || '下载失败')
  }
}

async function downloadLog() {
  try {
    await downloadRuntimeLog()
  } catch (error) {
    ElMessage.error((error as Error).message || '下载运行日志失败')
  }
}

async function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    await importDbBackup(file, file.name)
    ElMessage.success('已导入数据库备份，可在列表中恢复')
    dbTable.value?.reload()
  } catch (error) {
    ElMessage.error((error as Error).message || '导入失败')
  }
}
</script>

<style scoped lang="scss">
.backup-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}

</style>
