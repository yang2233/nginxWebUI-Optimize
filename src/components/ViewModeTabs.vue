<template>
  <div class="view-tabs" role="tablist" :aria-label="ariaLabel">
    <button
      v-for="(tab, index) in tabs"
      :key="tab.value"
      type="button"
      class="view-tab"
      :class="{ active: modelValue === tab.value }"
      role="tab"
      :aria-selected="modelValue === tab.value"
      :tabindex="modelValue === tab.value ? 0 : -1"
      @click="select(tab.value)"
      @keydown="onKeydown($event, index)"
    >
      {{ tab.label }}
    </button>
  </div>
</template>

<script setup lang="ts">
const props = withDefaults(
  defineProps<{
    modelValue: string
    tabs: { label: string; value: string }[]
    ariaLabel?: string
  }>(),
  { ariaLabel: '界面布局' }
)

const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()

function select(value: string) {
  if (value !== props.modelValue) emit('update:modelValue', value)
}

function onKeydown(event: KeyboardEvent, index: number) {
  const keys: Record<string, number> = {
    ArrowRight: index + 1,
    ArrowDown: index + 1,
    ArrowLeft: index - 1,
    ArrowUp: index - 1,
    Home: 0,
    End: props.tabs.length - 1
  }
  if (!(event.key in keys)) return
  event.preventDefault()
  const total = props.tabs.length
  if (!total) return
  const next = ((keys[event.key] % total) + total) % total
  const tab = props.tabs[next]
  if (!tab) return
  select(tab.value)
  const buttons = (event.currentTarget as HTMLElement).parentElement?.querySelectorAll<HTMLElement>(
    '[role="tab"]'
  )
  buttons?.[next]?.focus()
}
</script>

<style scoped lang="scss">
.view-tabs {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 0;
  align-items: center;
  padding: 0 24px;
  background: #fafafa;
  border-bottom: 1px solid #e5e7eb;
}

.view-tab {
  padding: 12px 16px;
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  color: #667085;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;
  transition:
    color 0.16s ease,
    border-color 0.16s ease;

  &:hover {
    color: #344054;
  }

  &.active {
    color: #4f46e5;
    border-bottom-color: #4f46e5;
  }

  &:focus-visible {
    outline: 2px solid rgba(79, 70, 229, 0.45);
    outline-offset: -2px;
  }
}

@media (max-width: 820px) {
  .view-tabs {
    padding: 0 16px;
    overflow-x: auto;
  }
}
</style>
