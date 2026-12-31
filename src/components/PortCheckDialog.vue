<template>
  <el-dialog v-model="visible" title="端口检测" width="min(560px, 94vw)">
    <div v-if="ok" class="port-result ok">
      <el-icon><CircleCheckFilled /></el-icon>
      <div>
        <div class="port-title">未发现端口占用</div>
        <div class="muted">
          已检查 {{ result.checked.length }} 个监听端口；nginx 自身占用的 {{ result.ignored }} 个端口已自动忽略。
        </div>
      </div>
    </div>

    <div v-else class="port-result bad">
      <el-icon><WarningFilled /></el-icon>
      <div class="port-body">
        <div class="port-title">以下端口已被占用</div>
        <div class="port-tags">
          <MetaChip
            v-for="item in result.occupied"
            :key="`${item.address}-${item.pid ?? 'unknown'}`"
            class="port-tag"
          >
            <span class="port-tag-addr">{{ item.address }}</span>
            <span v-if="item.process" class="port-tag-proc">
              · {{ item.process }}<template v-if="item.pid"> ({{ item.pid }})</template>
            </span>
          </MetaChip>
        </div>
        <div class="muted port-tip">
          已检查 {{ result.checked.length }} 个监听端口；nginx 自身监听已忽略（{{ result.ignored }} 个）。
          其余占用说明被其他程序占用，启动或重载 nginx 前请先释放。
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheckFilled, WarningFilled } from '@element-plus/icons-vue'
import MetaChip from './MetaChip.vue'
import type { PortCheckResult } from '@/api/server'

const props = defineProps<{
  modelValue: boolean
  result: PortCheckResult
}>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})
const ok = computed(() => props.result.occupied.length === 0)
</script>

<style scoped lang="scss">
.port-result {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  font-size: 13px;

  .el-icon {
    flex: none;
    margin-top: 2px;
    font-size: 20px;
  }

  &.ok .el-icon {
    color: var(--ok);
  }

  &.bad .el-icon {
    color: var(--warn);
  }
}

.port-title {
  margin-bottom: 6px;
  font-weight: 600;
}

.port-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}

.port-tag-addr {
  font-family: ui-monospace, Consolas, monospace;
}

.port-tag-proc {
  margin-left: 4px;
  color: var(--app-text-2);
}

.port-tip {
  line-height: 1.6;
}
</style>
