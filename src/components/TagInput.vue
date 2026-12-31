<template>
  <div class="tag-input-wrap">
    <div
      v-bind="$attrs"
      class="tag-input"
      :class="{
        'is-focus': focused,
        'is-disabled': disabled,
        'is-error': Boolean(errorText) || invalid,
        'is-plain': plain
      }"
      @click="focusInput"
    >
      <span
        v-for="(item, index) in modelValue"
        :key="`${item}-${index}`"
        class="tag-chip"
        :class="{ 'is-mono': mono }"
      >
        <span class="tag-chip-text" :title="item">{{ item }}</span>
        <button
          v-if="!disabled"
          type="button"
          class="tag-chip-close"
          :aria-label="`移除 ${item}`"
          :title="`移除 ${item}`"
          @mousedown.prevent
          @click.stop="removeAt(index)"
        >
          ×
        </button>
      </span>

      <input
        ref="inputRef"
        v-model="draft"
        class="tag-field"
        type="text"
        :placeholder="modelValue.length ? addPlaceholder : placeholder"
        :disabled="disabled"
        :aria-label="ariaLabel || placeholder"
        :maxlength="maxlength"
        autocomplete="off"
        spellcheck="false"
        @focus="focused = true"
        @blur="onBlur"
        @keydown="onKeydown"
        @paste="onPaste"
        @input="errorText = ''"
      />
    </div>

    <div v-if="errorText" class="tag-input-error">{{ errorText }}</div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref } from 'vue'

defineOptions({ inheritAttrs: false })

/**
 * 标签式输入：回车 / 空格 / 逗号添加，× 或退格删除，粘贴多值自动拆分。
 * 表单里仍然只存一个字符串，由父组件用 computed 与数组互转。
 */
const props = withDefaults(
  defineProps<{
    modelValue: string[]
    placeholder?: string
    /** 已有标签时输入框里的提示，用来告诉用户还能继续加 */
    addPlaceholder?: string
    ariaLabel?: string
    maxlength?: number
    disabled?: boolean
    mono?: boolean
    /** 去掉自己的边框和底色，嵌在别的输入容器里用 */
    plain?: boolean
    /** 外部（表单校验）报错时只染红边框，错误文案由 form-item 显示 */
    invalid?: boolean
    /** 入库前的规范化，例如域名转小写、去尾点 */
    normalize?: (value: string) => string
    /** 返回非空字符串表示不允许添加，字符串就是提示语 */
    validate?: (value: string) => string
  }>(),
  {
    placeholder: '输入后按回车添加',
    addPlaceholder: '继续添加',
    ariaLabel: '',
    maxlength: 255,
    disabled: false,
    mono: false,
    plain: false,
    invalid: false
  }
)

const emit = defineEmits<{ (e: 'update:modelValue', value: string[]): void }>()

const SEPARATOR = /[\s,，;；]+/
const SEPARATOR_KEYS = new Set([',', '，', ';', '；', ' '])

const draft = ref('')
const focused = ref(false)
const errorText = ref('')
const inputRef = ref<HTMLInputElement>()

function focusInput() {
  if (props.disabled) return
  inputRef.value?.focus()
}

function focus() {
  void nextTick(() => inputRef.value?.focus())
}

/** 把一段文本拆成多个标签；任一项不合法则整体不添加，保留输入内容 */
function ingest(raw: string): boolean {
  const parts = raw.split(SEPARATOR).map((part) => part.trim()).filter(Boolean)
  if (!parts.length) return true

  const next = [...props.modelValue]
  for (const part of parts) {
    const value = props.normalize ? props.normalize(part) : part
    if (!value) continue
    const message = props.validate?.(value) ?? ''
    if (message) {
      errorText.value = message
      return false
    }
    if (!next.includes(value)) next.push(value)
  }

  errorText.value = ''
  if (next.length !== props.modelValue.length) emit('update:modelValue', next)
  return true
}

function commit() {
  const text = draft.value.trim()
  if (!text) {
    draft.value = ''
    return
  }
  if (ingest(text)) draft.value = ''
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    commit()
    return
  }
  if (event.key === 'Backspace' && !draft.value) {
    removeAt(props.modelValue.length - 1)
    return
  }
  if (SEPARATOR_KEYS.has(event.key)) {
    event.preventDefault()
    commit()
  }
}

function onPaste(event: ClipboardEvent) {
  const text = event.clipboardData?.getData('text') ?? ''
  // 只有一个值时走默认粘贴，方便继续编辑
  if (text.split(SEPARATOR).filter(Boolean).length < 2) return
  event.preventDefault()
  if (ingest(text)) draft.value = ''
}

function onBlur() {
  focused.value = false
  commit()
}

function removeAt(index: number) {
  if (index < 0 || index >= props.modelValue.length) return
  emit(
    'update:modelValue',
    props.modelValue.filter((_, itemIndex) => itemIndex !== index)
  )
  // 关闭标签用的是 mousedown.prevent（避免先触发 blur 提交草稿），焦点要手动还回来
  focusInput()
}

defineExpose({ focus, commit })
</script>

<style scoped lang="scss">
.tag-input-wrap {
  width: 100%;
  min-width: 0;
}

.tag-input {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  min-height: 36px;
  padding: 4px 6px;
  cursor: text;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.tag-input:hover {
  border-color: #d1d5db;
}

.tag-input.is-focus {
  border-color: rgba(99, 102, 241, 0.55);
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
}

.tag-input.is-error {
  border-color: #f04438;
}

.tag-input.is-error.is-focus {
  box-shadow: 0 0 0 3px rgba(240, 68, 56, 0.12);
}

.tag-input.is-disabled {
  cursor: not-allowed;
  background: #f9fafb;
}

/* 嵌在其它输入容器里：不要边框、底色和内边距，由外层统一画框和焦点环 */
.tag-input.is-plain {
  min-height: 28px;
  padding: 0;
  background: transparent;
  border-color: transparent;
  border-radius: 0;
}

.tag-input.is-plain:hover,
.tag-input.is-plain.is-focus,
.tag-input.is-plain.is-error,
.tag-input.is-plain.is-error.is-focus {
  border-color: transparent;
  box-shadow: none;
}

.tag-chip {
  display: inline-flex;
  gap: 2px;
  align-items: center;
  max-width: 100%;
  height: 24px;
  padding: 0 3px 0 8px;
  font-size: 12.5px;
  line-height: 1;
  color: #4338ca;
  background: #eef2ff;
  border-radius: 4px;
}

.tag-chip.is-mono {
  font-family: ui-monospace, Consolas, 'Cascadia Code', monospace;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.tag-chip-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tag-chip-close {
  width: 17px;
  height: 17px;
  padding: 0;
  font-family: inherit;
  font-size: 13px;
  line-height: 15px;
  color: #818cf8;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 3px;
  transition:
    color 0.14s ease,
    background-color 0.14s ease;
}

.tag-chip-close:hover {
  color: #312e81;
  background: rgba(99, 102, 241, 0.16);
}

.tag-chip-close:focus-visible {
  outline: 2px solid rgba(99, 102, 241, 0.45);
  outline-offset: 1px;
}

.tag-field {
  flex: 1 1 110px;
  min-width: 72px;
  height: 24px;
  padding: 0 2px;
  font-family: inherit;
  font-size: 13px;
  color: #1f2937;
  background: transparent;
  border: 0;
  outline: none;
}

.tag-field::placeholder {
  font-size: 12.5px;
  color: #98a2b3;
}

.tag-field:disabled {
  cursor: not-allowed;
}

.tag-input-error {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.45;
  color: #dc2626;
}
</style>
