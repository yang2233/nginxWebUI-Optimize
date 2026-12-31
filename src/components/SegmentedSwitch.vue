<template>
  <div ref="root" class="segmented-switch" role="tablist" :aria-label="ariaLabel">
    <span class="segmented-thumb" :class="{ ready }" :style="thumbStyle" aria-hidden="true" />
    <button
      v-for="(item, index) in tabs"
      :key="item.value"
      :ref="(el) => setButtonRef(el, index)"
      type="button"
      class="segmented-item"
      :class="{ active: modelValue === item.value }"
      role="tab"
      :aria-selected="modelValue === item.value"
      @click="select(item.value)"
    >
      {{ item.label }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ComponentPublicInstance } from 'vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    tabs: { label: string; value: string }[]
    ariaLabel?: string
  }>(),
  { ariaLabel: '切换' }
)

const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()

const root = ref<HTMLElement>()
const buttons = ref<HTMLElement[]>([])
const ready = ref(false)
const thumbStyle = ref<Record<string, string>>({
  width: '0px',
  transform: 'translateX(0px)'
})
let observer: ResizeObserver | undefined

function setButtonRef(el: Element | ComponentPublicInstance | null, index: number) {
  if (el instanceof HTMLElement) buttons.value[index] = el
}

function updateThumb() {
  const index = props.tabs.findIndex((item) => item.value === props.modelValue)
  const button = buttons.value[index]
  if (!root.value || !button) {
    ready.value = false
    return
  }
  thumbStyle.value = {
    width: `${button.offsetWidth}px`,
    transform: `translateX(${button.offsetLeft}px)`
  }
  ready.value = true
}

function select(value: string) {
  if (value !== props.modelValue) emit('update:modelValue', value)
}

watch(
  () => [props.modelValue, props.tabs.map((item) => item.label).join('|')],
  () => nextTick(updateThumb)
)

onMounted(() => {
  nextTick(() => {
    updateThumb()
    observer = new ResizeObserver(updateThumb)
    if (root.value) observer.observe(root.value)
  })
  window.addEventListener('resize', updateThumb)
})

onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('resize', updateThumb)
})
</script>

<style scoped lang="scss">
.segmented-switch {
  position: relative;
  display: inline-flex;
  gap: 2px;
  align-self: flex-start;
  padding: 3px;
  background: #eef1f5;
  border-radius: 9px;
  box-shadow: inset 0 0 0 1px rgba(16, 24, 40, 0.035);
}

.segmented-thumb {
  position: absolute;
  top: 3px;
  left: 0;
  z-index: 0;
  height: 30px;
  background: #fff;
  border-radius: 7px;
  box-shadow:
    0 1px 2px rgba(16, 24, 40, 0.1),
    0 0 0 1px rgba(16, 24, 40, 0.05);
  opacity: 0;
  transition:
    transform 0.26s cubic-bezier(0.22, 1, 0.36, 1),
    width 0.26s cubic-bezier(0.22, 1, 0.36, 1),
    opacity 0.12s ease;
}

.segmented-thumb.ready {
  opacity: 1;
}

.segmented-item {
  position: relative;
  z-index: 1;
  height: 30px;
  padding: 0 14px;
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 7px;
  transition: color 0.16s ease;

  &:hover {
    color: #344054;
  }

  &.active {
    font-weight: 600;
    color: #101828;
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.55);
    outline-offset: 1px;
  }
}
</style>
