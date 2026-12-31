<template>
  <div class="listen-bindings">
    <div class="bind-head">
      <span>协议</span>
      <span>监听 IP（可空）</span>
      <span>端口</span>
      <span />
    </div>

    <div v-for="(row, index) in modelValue" :key="index" class="bind-row">
      <select
        v-if="protoMode === 'http'"
        class="proto-sel"
        :class="row.ssl ? 'is-https' : 'is-http'"
        :value="row.ssl ? 'https' : 'http'"
        :aria-label="`第 ${index + 1} 条监听协议`"
        @change="setProto(index, ($event.target as HTMLSelectElement).value)"
      >
        <option value="http">HTTP</option>
        <option value="https">HTTPS</option>
      </select>
      <select
        v-else-if="protoMode === 'tcp'"
        class="proto-sel"
        :class="row.udp ? 'is-udp' : 'is-tcp'"
        :value="row.udp ? 'udp' : 'tcp'"
        :aria-label="`第 ${index + 1} 条监听协议`"
        @change="setTcpProto(index, ($event.target as HTMLSelectElement).value)"
      >
        <option value="tcp">TCP</option>
        <option value="udp" :disabled="!udpAllowed">UDP</option>
      </select>
      <span v-else class="proto-fixed">{{ fixedLabel }}</span>

      <input
        class="bind-input"
        :value="row.ip"
        placeholder="IP 可空，如 0.0.0.0 / [::]"
        :aria-label="`第 ${index + 1} 条监听 IP`"
        @input="setField(index, 'ip', ($event.target as HTMLInputElement).value)"
      />
      <input
        class="bind-input mono"
        :value="row.port"
        placeholder="端口"
        :aria-label="`第 ${index + 1} 条监听端口`"
        @input="setField(index, 'port', ($event.target as HTMLInputElement).value)"
      />
      <el-button
        link
        type="danger"
        :icon="Delete"
        class="bind-remove"
        title="删除该监听"
        :aria-label="`删除第 ${index + 1} 条监听`"
        @click="remove(index)"
      />
    </div>

    <button type="button" class="bind-add" @click="add">＋ 添加监听</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Delete } from '@element-plus/icons-vue'
import type { ListenBinding } from '@/utils/listen'

const props = withDefaults(
  defineProps<{
    modelValue: ListenBinding[]
    showSsl?: boolean
    fixedLabel?: string
    mode?: 'http' | 'tcp'
    udpAllowed?: boolean
  }>(),
  {
    showSsl: true,
    fixedLabel: 'HTTP',
    udpAllowed: true
  }
)
const emit = defineEmits<{ (e: 'update:modelValue', value: ListenBinding[]): void }>()

const protoMode = computed(() => props.mode ?? (props.showSsl ? 'http' : 'fixed'))

function setField(index: number, key: 'ip' | 'port', value: string) {
  emit(
    'update:modelValue',
    props.modelValue.map((item, i) => (i === index ? { ...item, [key]: value } : item))
  )
}

function setProto(index: number, value: string) {
  const ssl = value === 'https' ? 1 : 0
  emit(
    'update:modelValue',
    props.modelValue.map((item, i) => (i === index ? { ...item, ssl } : item))
  )
}

function setTcpProto(index: number, value: string) {
  const udp = value === 'udp' ? 1 : 0
  emit(
    'update:modelValue',
    props.modelValue.map((item, i) => (i === index ? { ...item, ssl: 0, udp } : item))
  )
}

function add() {
  emit('update:modelValue', [...props.modelValue, { ip: '', port: '', ssl: 0 }])
}

function remove(index: number) {
  emit(
    'update:modelValue',
    props.modelValue.filter((_, i) => i !== index)
  )
}
</script>

<style scoped lang="scss">
.listen-bindings {
  width: 100%;
}

.bind-head,
.bind-row {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr) 120px 32px;
  gap: 8px;
  align-items: center;
}

.bind-head {
  padding: 0 2px 6px;
  font-size: 11px;
  color: var(--el-text-color-secondary, #909399);
}

.bind-row {
  margin-bottom: 8px;
}

.proto-sel,
.proto-fixed,
.bind-input {
  height: 32px;
  padding: 0 10px;
  font: inherit;
  font-size: 12.5px;
  color: var(--app-text, #1f2937);
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  outline: none;
}

.proto-sel {
  width: 100%;
  font-weight: 600;
  cursor: pointer;

  &.is-https {
    color: #4338ca;
  }

  &.is-http,
  &.is-tcp {
    color: #0369a1;
  }

  &.is-udp {
    color: #4338ca;
  }

  &:focus {
    border-color: rgba(99, 102, 241, 0.55);
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
  }
}

.proto-fixed {
  display: inline-flex;
  align-items: center;
  font-weight: 600;
  color: #0369a1;
}

.bind-input {
  width: 100%;
  min-width: 0;

  &::placeholder {
    color: #98a2b3;
  }

  &.mono {
    font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  }

  &:focus {
    border-color: rgba(99, 102, 241, 0.55);
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
  }
}

.bind-remove {
  width: 28px;
  height: 28px;
  padding: 0;
}

.bind-remove.el-button.is-link {
  color: #94a3b8;
}

.bind-remove.el-button.is-link:hover {
  color: #e11d48;
}

.bind-add {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  height: 30px;
  padding: 0 10px;
  font: inherit;
  font-size: 11.5px;
  font-weight: 500;
  color: #4f46e5;
  cursor: pointer;
  background: #fff;
  border: 1px dashed #c7d2fe;
  border-radius: 6px;

  &:hover {
    color: #4338ca;
    background: #eef2ff;
    border-color: #a5b4fc;
  }
}
</style>
