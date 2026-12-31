<template>
  <el-dialog
    :model-value="modelValue"
    title="批量设置证书"
    width="min(620px, 94vw)"
    class="batch-cert-dialog"
    :close-on-click-modal="false"
    @update:model-value="onVisibleChange"
    @open="handleOpen"
    @closed="handleClosed"
  >
    <div class="batch-cert-body">
      <div class="batch-summary">
        <div class="batch-summary-count">
          <strong>{{ targetRows.length }}</strong>
          <span>条反向代理已选中</span>
        </div>
        <div class="batch-summary-desc">
          <template v-if="eligibleCount">
            <span>将更新 <b>{{ eligibleCount }}</b> 条已开启 HTTPS 的代理证书引用。</span>
            <span v-if="skippedCount" class="batch-skip">
              未开启 HTTPS 的 {{ skippedCount }} 条代理将自动跳过。
            </span>
          </template>
          <span v-else class="batch-skip">所选代理均未开启 HTTPS，无法设置证书引用，请重新选择。</span>
        </div>
      </div>

      <template v-if="eligibleCount">
        <div class="batch-field">
          <label class="batch-label" for="batch-cert-select">目标证书</label>
          <el-select
            id="batch-cert-select"
            v-model="certId"
            class="batch-select"
            filterable
            clearable
            :loading="certLoading"
            :disabled="certLoading || Boolean(certError) || !usableCerts.length"
            placeholder="请选择要应用的证书"
            aria-label="目标证书"
          >
            <el-option
              v-for="cert in usableCerts"
              :key="cert.id"
              :label="certOptionLabel(cert)"
              :value="String(cert.id)"
            />
          </el-select>
        </div>

        <div v-if="certError" class="batch-state is-error" role="alert">
          <span>{{ certError }}</span>
          <el-button link type="primary" @click="loadCerts">重试</el-button>
        </div>
        <div v-else-if="!certLoading && !usableCerts.length" class="batch-empty">
          <span>暂无可用的 SSL 证书</span>
          <el-button link type="primary" @click="goCert">前往证书管理</el-button>
        </div>
      </template>
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button v-if="eligibleCount" type="primary" :loading="saving" :disabled="!canApply" @click="submit">
        应用证书
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import type { Row } from './ProTable.vue'
import { fetchCertPage, type CertRow } from '@/api/cert'
import { batchSetServerCert, type BatchCertResult } from '@/api/server'
import { formatDate } from '@/utils/format'

const props = defineProps<{
  modelValue: boolean
  rows: Row[]
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'applied', result: BatchCertResult): void
}>()

const router = useRouter()
const certs = ref<CertRow[]>([])
const certId = ref('')
const certLoading = ref(false)
const certError = ref('')
const saving = ref(false)
const targetRows = ref<Row[]>([])
let requestToken = 0

function certUsable(cert: CertRow | undefined): boolean {
  if (!cert?.id || !cert.pem || !cert.key) return false
  return cert.fileState !== 'missing' && cert.fileState !== 'invalid'
}

const usableCerts = computed(() => certs.value.filter((cert) => certUsable(cert)))

/** 与后端一致：只有已开启 HTTPS 的反向代理才会被批量更新 */
function isHttpsReverseProxy(row: Row): boolean {
  const proxyType = Number(row.proxyType ?? 0)
  const ssl = row.ssl
  const sslOn =
    Number(ssl) === 1 || ssl === true || String(ssl ?? '').trim().toLowerCase() === 'true'
  return proxyType === 0 && sslOn
}

const eligibleCount = computed(() => targetRows.value.filter(isHttpsReverseProxy).length)
const skippedCount = computed(() => Math.max(0, targetRows.value.length - eligibleCount.value))
const pickedCert = computed(() =>
  usableCerts.value.find((cert) => String(cert.id) === certId.value)
)
const canApply = computed(
  () =>
    eligibleCount.value > 0 &&
    Boolean(pickedCert.value) &&
    !certLoading.value &&
    !certError.value &&
    !saving.value
)

function certKind(cert: CertRow): string {
  if (cert.type === 1) return cert.source === 'upload' ? '上传证书' : '指定路径'
  if (cert.type === 2) return 'DNS 验证'
  return '自动申请'
}

function certOptionLabel(cert: CertRow): string {
  const domain = cert.domain || '未命名证书'
  const expiry = Number(cert.endTime) ? ` · 到期 ${formatDate(cert.endTime)}` : ''
  return `${domain} · ${certKind(cert)}${expiry}`
}

async function loadCerts(): Promise<void> {
  const token = ++requestToken
  certLoading.value = true
  certError.value = ''
  try {
    const page = await fetchCertPage({ current: 1, limit: 1000 })
    if (token !== requestToken) return
    certs.value = page?.records ?? []
  } catch (error) {
    if (token !== requestToken) return
    certs.value = []
    certError.value = (error as Error).message || '证书列表读取失败，请稍后重试'
  } finally {
    if (token === requestToken) certLoading.value = false
  }
  if (token !== requestToken || certError.value) return
  // 只有一张可用证书时直接选中，减少一次操作
  if (usableCerts.value.length === 1) certId.value = String(usableCerts.value[0].id)
}

function handleOpen(): void {
  targetRows.value = [...props.rows]
  certId.value = ''
  certError.value = ''
  certs.value = []
  void loadCerts()
}

function handleClosed(): void {
  requestToken += 1
  certLoading.value = false
  saving.value = false
  certs.value = []
  certId.value = ''
  certError.value = ''
  targetRows.value = []
}

function onVisibleChange(value: boolean): void {
  emit('update:modelValue', value)
}

function close(): void {
  emit('update:modelValue', false)
}

function goCert(): void {
  close()
  void router.push('/cert')
}

async function submit(): Promise<void> {
  if (!canApply.value || !pickedCert.value) return
  const ids = targetRows.value.map((row) => String(row.id ?? '')).filter(Boolean)
  if (!ids.length) return

  saving.value = true
  try {
    const result = await batchSetServerCert(ids, String(pickedCert.value.id))
    emit('applied', result)
    close()
  } catch (error) {
    ElMessage.error((error as Error).message || '批量设置证书失败')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped lang="scss">
.batch-cert-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.batch-summary {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 14px 16px;
  background: var(--app-subtle);
  border: 1px solid var(--app-line);
  border-radius: 10px;
}

.batch-summary-count {
  display: flex;
  flex: none;
  gap: 5px;
  align-items: baseline;
  padding-right: 16px;
  font-size: 12px;
  color: var(--app-text-2);
  border-right: 1px solid var(--app-line);

  strong {
    font-size: 26px;
    font-weight: 650;
    line-height: 1;
    color: var(--app-text);
    letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
  }
}

.batch-summary-desc {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  font-size: 12px;
  line-height: 1.65;
  color: var(--app-text-2);

  b {
    font-weight: 600;
    color: var(--app-text);
  }
}

.batch-skip {
  color: var(--warn-ink);
}

.batch-label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text);
}

.batch-select {
  width: 100%;
}

.batch-state {
  padding: 14px 16px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-3);
  text-align: center;
  background: var(--app-subtle);
  border: 1px solid var(--app-line);
  border-radius: 10px;

  &.is-error {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
    justify-content: center;
    color: var(--err-ink);
  }
}

.batch-empty {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  justify-content: center;
  padding: 14px 16px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-3);
  text-align: center;
  background: var(--app-subtle);
  border: 1px dashed var(--app-line-strong);
  border-radius: 10px;
}

@media (max-width: 560px) {
  .batch-summary {
    flex-direction: column;
    gap: 8px;
    align-items: stretch;
  }

  .batch-summary-count {
    width: 100%;
    padding-right: 0;
    padding-bottom: 8px;
    border-right: 0;
    border-bottom: 1px solid var(--app-line);
  }
}
</style>
