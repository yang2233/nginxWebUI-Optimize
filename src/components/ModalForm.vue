<template>
  <el-dialog
    v-model="visible"
    :title="title"
    :width="width"
    :close-on-click-modal="false"
    :align-center="alignCenter"
    :class="['mf-dialog', { 'is-compact': compact }]"
    append-to-body
    @closed="onClosed"
  >
    <template #header>
      <div class="mf-header">
        <span class="mf-title">{{ title }}</span>
        <slot name="header-extra" :model="model" />
      </div>
    </template>

    <el-form
      ref="formRef"
      :model="model"
      :rules="formRules"
      :label-position="labelPosition"
      :label-width="labelPosition === 'top' ? undefined : '100px'"
      :class="{ 'is-compact': compact }"
      @submit.prevent
    >
      <el-form-item
        v-for="field in visibleFields"
        :key="field.prop"
        :label="field.label"
        :prop="field.prop"
      >
        <div class="field-wrap">
          <el-input
            v-if="!field.type || field.type === 'input'"
            v-model="model[field.prop]"
            :placeholder="field.placeholder"
            :disabled="field.disabled"
            clearable
          />
          <el-input
            v-else-if="field.type === 'password'"
            v-model="model[field.prop]"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="field.placeholder"
            :disabled="field.disabled"
          />
          <el-input
            v-else-if="field.type === 'textarea'"
            v-model="model[field.prop]"
            type="textarea"
            :rows="field.rows ?? 4"
            :placeholder="field.placeholder"
            :disabled="field.disabled"
          />
          <el-switch
            v-else-if="field.type === 'switch'"
            v-model="model[field.prop]"
            :disabled="field.disabled"
          />
          <el-select
            v-else-if="field.type === 'select'"
            v-model="model[field.prop]"
            :disabled="field.disabled"
            style="width: 100%"
          >
            <el-option
              v-for="opt in field.options ?? []"
              :key="String(opt.value)"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <div v-if="field.hint" class="field-hint">{{ field.hint }}</div>
        </div>
      </el-form-item>

      <!-- 页面自定义内容（例如 zip 上传、子表编辑） -->
      <slot name="extra" :model="model" />
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <slot name="footer-extra" :model="model" />
      <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, onDeactivated, reactive, ref, watch } from 'vue'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { isUnauthorized } from '@/api/client'

export interface FormField {
  prop: string
  label: string
  type?: 'input' | 'textarea' | 'password' | 'switch' | 'select'
  placeholder?: string
  rows?: number
  options?: { label: string; value: string | number }[]
  /** 必填：自动生成一条 blur 触发的必填规则 */
  required?: boolean
  /** 自定义校验：返回错误文案，null 表示通过 */
  validator?: (value: unknown, values: Record<string, unknown>) => string | null
  /** 只读展示（例如超管类型不可改） */
  disabled?: boolean
  /** 控件下方的说明文字 */
  hint?: string
  /** 根据当前表单值决定是否显示（用于联动字段） */
  show?: (values: Record<string, unknown>) => boolean
}

const props = withDefaults(
  defineProps<{
    title: string
    fields: FormField[]
    /** 保存：抛错则对话框保持打开并提示 */
    submit: (values: Record<string, unknown>) => Promise<void>
    defaults?: Record<string, unknown>
    rules?: FormRules
    width?: string
    /** 宽表单建议用 top，字段区左右留白一致 */
    labelPosition?: 'left' | 'top'
    /** 垂直居中显示（适合字段较少的弹窗） */
    alignCenter?: boolean
    /** 紧凑模式：缩小字段间距和弹窗留白 */
    compact?: boolean
  }>(),
  {
    defaults: () => ({}),
    rules: () => ({}),
    width: '520px',
    labelPosition: 'top',
    alignCenter: false,
    compact: false
  }
)

const emit = defineEmits<{ (e: 'saved'): void; (e: 'change', values: Record<string, unknown>): void }>()

const visible = ref(false)
const submitting = ref(false)
const formRef = ref<FormInstance>()
const model = reactive<Record<string, any>>({})

const visibleFields = computed(() =>
  props.fields.filter((field) => !field.show || field.show(model))
)

/** 页面的 rules 优先；required / validator 字段自动补规则 */
const formRules = computed<FormRules>(() => {
  const generated: FormRules = {}
  for (const field of props.fields) {
    const list: unknown[] = []
    if (field.required) {
      list.push({ required: true, message: `请填写${field.label}`, trigger: 'blur' })
    }
    if (field.validator) {
      list.push({
        validator: (_rule: unknown, value: unknown, callback: (error?: Error) => void) => {
          const message = field.validator?.(value, model)
          if (message) callback(new Error(message))
          else callback()
        },
        trigger: 'blur'
      })
    }
    if (list.length) generated[field.prop] = list as FormRules[string]
  }
  return { ...generated, ...props.rules }
})

// 把表单变化抛给父组件：字段联动（如证书的 DNS 商切换）需要用到当前值
watch(model, (values) => emit('change', { ...values }), { deep: true })

function focusFirstField() {
  requestAnimationFrame(() => {
    const root = formRef.value?.$el as HTMLElement | undefined
    const target = root?.querySelector<HTMLElement>(
      'input:not([type="hidden"]), textarea, .el-select__wrapper'
    )
    target?.focus()
  })
}

/** 由父组件调用：传 row 表示编辑，不传表示新增 */
function open(row?: Record<string, unknown>) {
  for (const key of Object.keys(model)) delete model[key]
  Object.assign(model, { ...props.defaults, ...(row ?? {}) })
  visible.value = true
  // 打开后清理上一次的校验红框，并把焦点放到第一个字段
  requestAnimationFrame(() => formRef.value?.clearValidate())
  focusFirstField()
}

function onClosed() {
  formRef.value?.resetFields()
}

/**
 * 页面被 keep-alive 缓存时，离开路由不会卸载组件；
 * 不主动关闭的话，弹窗会挂在新页面上（append-to-body）。
 */
onDeactivated(() => {
  visible.value = false
})

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    await props.submit({ ...model })
    visible.value = false
    emit('saved')
  } catch (error) {
    if (isUnauthorized(error)) {
      ElMessage.warning('登录已过期，请重新登录')
    } else {
      ElMessage.error((error as Error).message || '保存失败')
    }
  } finally {
    submitting.value = false
  }
}

defineExpose({ open, close: () => (visible.value = false) })
</script>

<style scoped lang="scss">
.mf-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding-right: 26px;
}

.mf-title {
  min-width: 0;
  overflow: hidden;
  font-size: 16px;
  font-weight: 650;
  color: #0f172a;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:deep(.el-form-item) {
  margin-bottom: 16px;
}

:deep(.el-form-item.is-error) {
  margin-bottom: 30px;
}

:deep(.el-form-item__label) {
  padding-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
  color: #475569;
}

.is-compact {
  :deep(.el-form-item) {
    margin-bottom: 9px;
  }

  :deep(.el-form-item.is-error) {
    margin-bottom: 27px;
  }

  :deep(.el-form-item__label) {
    padding-bottom: 4px;
    font-size: 12px;
  }

  :deep(.el-input__wrapper) {
    min-height: 32px;
  }
}

:deep(.el-input__wrapper) {
  min-height: 36px;
  background: #fff;
  border-radius: 7px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
  transition: box-shadow 0.15s ease;
}

:deep(.el-input__wrapper:hover) {
  box-shadow: 0 0 0 1px #cbd5e1 inset;
}

:deep(.el-input__wrapper.is-focus) {
  box-shadow:
    0 0 0 1px #6366f1 inset,
    0 0 0 3px rgba(99, 102, 241, 0.14);
}

:deep(.el-textarea__inner) {
  border-radius: 7px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}

:deep(.el-textarea__inner:focus) {
  box-shadow:
    0 0 0 1px #6366f1 inset,
    0 0 0 3px rgba(99, 102, 241, 0.14);
}

.field-wrap {
  width: 100%;
}

.field-hint {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.6;
  color: #94a3b8;
}
</style>
