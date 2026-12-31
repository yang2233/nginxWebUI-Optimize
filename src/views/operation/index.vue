<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="操作记录"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadPage"
      empty-text="还没有操作记录"
    >
      <template #toolbar>
        <el-button size="small" @click="reload">刷新</el-button>
      </template>
      <template #adminName="{ row }">
        <span :class="row.adminName ? 'cell-strong' : 'muted'">{{ row.adminName || '未登录' }}</span>
      </template>

      <template #result="{ row }">
        <StatusText variant="text" :tone="row.result === '成功' ? 'success' : row.result ? 'danger' : 'muted'">
          {{ row.result || '—' }}
        </StatusText>
      </template>

      <template #durationMs="{ row }">
        <span class="muted">{{ formatDuration(row.durationMs) }}</span>
      </template>

      <template #message="{ row }">
        <span v-if="row.message" class="cell-message" :title="row.message">{{ row.message }}</span>
        <span v-else class="muted">—</span>
      </template>
    </ProTable>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import ProTable, { type ProColumn, type Row, type SearchField } from '@/components/ProTable.vue'
import StatusText from '@/components/StatusText.vue'
import { fetchOperationPage } from '@/api/operation'

const tableRef = ref<{ reload: () => void }>()

function reload() {
  tableRef.value?.reload()
}

const columns: ProColumn[] = [
  { key: 'time', prop: 'time', label: '时间', width: 170 },
  { key: 'adminName', label: '账号', slot: 'adminName', width: 130 },
  { key: 'module', prop: 'module', label: '模块', width: 100 },
  { key: 'action', prop: 'action', label: '操作', width: 120 },
  { key: 'result', label: '结果', slot: 'result', width: 80 },
  { key: 'ip', prop: 'ip', label: 'IP', width: 140 },
  { key: 'durationMs', label: '耗时', slot: 'durationMs', width: 90 },
  { key: 'message', label: '说明', slot: 'message', minWidth: 160 }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '账号 / 模块 / 操作 / IP', width: 260 }
]

function formatDuration(value: number | string | undefined): string {
  const ms = Number(value ?? 0)
  if (!Number.isFinite(ms) || ms <= 0) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms} ms`
}

async function loadPage(
  params: { curr: number; limit: number; keywords?: string },
  signal?: AbortSignal
) {
  const page = await fetchOperationPage(
    { current: params.curr, limit: params.limit, keywords: params.keywords ?? '' },
    signal
  )
  return {
    count: page.count,
    curr: page.curr,
    limit: page.limit,
    records: (page.records ?? []) as unknown as Row[]
  }
}
</script>

<style scoped lang="scss">
.cell-strong {
  font-weight: 600;
}

.cell-message {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
