<template>
  <div class="row-actions">
    <span v-if="edit" class="row-action-wrap" :title="editTip">
      <button
        class="row-action"
        type="button"
        :aria-label="editTip"
        :disabled="editDisabled"
        @click.stop="$emit('edit')"
      >
        <el-icon><Edit /></el-icon>
      </button>
    </span>

    <span
      v-if="remove"
      class="row-action-wrap"
      :title="deleteDisabled ? deleteDisabledTip : deleteTip"
    >
      <button
        class="row-action danger"
        type="button"
        :aria-label="deleteTip"
        :disabled="deleteDisabled"
        @click.stop="$emit('remove')"
      >
        <el-icon><Delete /></el-icon>
      </button>
    </span>
  </div>
</template>

<script setup lang="ts">
import { Delete, Edit } from '@element-plus/icons-vue'

withDefaults(
  defineProps<{
    edit?: boolean
    remove?: boolean
    editDisabled?: boolean
    deleteDisabled?: boolean
    editTip?: string
    deleteTip?: string
    deleteDisabledTip?: string
  }>(),
  {
    edit: true,
    remove: true,
    editDisabled: false,
    deleteDisabled: false,
    editTip: '编辑',
    deleteTip: '删除',
    deleteDisabledTip: '当前状态不可删除'
  }
)

defineEmits<{ (e: 'edit'): void; (e: 'remove'): void }>()
</script>

<style scoped lang="scss">
.row-action-wrap {
  display: inline-flex;
}

.row-action:disabled {
  cursor: not-allowed;
  opacity: 0.4;
}

.row-action:disabled:hover {
  color: #94a3b8;
  background: transparent;
}
</style>
