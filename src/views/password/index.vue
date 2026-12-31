<template>
  <div class="page">
    <ProTable
      ref="tableRef"
      title="用户名单"
      :columns="columns"
      :search-fields="searchFields"
      :load="loadRows"
      selectable
      row-clickable
      empty-text="暂无用户"
      @selection-change="onSelectionChange"
      @row-click="openForm"
    >
      <template #toolbar>
        <el-button size="small" :disabled="selection.length === 0" @click="removeSelected">删除所选</el-button>
        <el-button size="small" type="primary" @click="openForm()">新增用户</el-button>
      </template>

      <template #name="{ row }">
        <span class="mono cell-strong">{{ row.name }}</span>
      </template>

      <template #pass>
        <span class="mono muted">••••••</span>
      </template>

      <template #descr="{ row }">
        <span class="muted">{{ row.descr || '—' }}</span>
      </template>

      <template #actions="{ row }">
        <RowActions @edit="openForm(row)" @remove="removeOne(row)" />
      </template>
    </ProTable>

    <ModalForm
      ref="formRef"
      :title="editing ? '编辑用户' : '新增用户'"
      :fields="fields"
      :submit="save"
      @saved="reload"
    />
  </div>
</template>

<script setup lang="ts">
import ProTable, { type ProColumn, type SearchField } from '@/components/ProTable.vue'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import RowActions from '@/components/RowActions.vue'
import { useCrud } from '@/composables/useCrud'
import { passwordApi } from '@/api/crud'

const { tableRef, formRef, selection, editing, loadRows, reload, openForm, save, removeOne, removeSelected, onSelectionChange } =
  useCrud({
    api: passwordApi,
    label: (row) => String(row.name ?? ''),
    match: (row, keyword) => `${row.name ?? ''} ${row.descr ?? ''}`.toLowerCase().includes(keyword)
  })

const columns: ProColumn[] = [
  { key: 'name', label: '用户名', slot: 'name', width: 220 },
  { key: 'pass', label: '密码', slot: 'pass', width: 140 },
  { key: 'descr', label: '备注', slot: 'descr', minWidth: 240 },
  { key: 'actions', label: '操作', slot: 'actions', width: 140, align: 'right' }
]

const searchFields: SearchField[] = [
  { prop: 'keywords', label: '关键字', placeholder: '用户名 / 备注', width: 240 }
]

/** 用户名会作为文件名落盘，只允许字母数字与 _ - */
function validateName(value: unknown): string | null {
  const raw = String(value ?? '').trim()
  if (!raw) return null
  return /^[A-Za-z0-9_-]+$/.test(raw) ? null : '用户名只能包含字母、数字、下划线和短横线'
}

const fields: FormField[] = [
  {
    prop: 'name',
    label: '用户名',
    placeholder: '仅字母数字，会作为文件名',
    required: true,
    validator: validateName
  },
  { prop: 'pass', label: '密码', type: 'password', placeholder: '编辑时留空则保持不变' },
  { prop: 'descr', label: '备注', placeholder: '例如：内部后台' }
]


</script>

<style scoped lang="scss">
.cell-strong {
  font-weight: 600;
}
</style>
