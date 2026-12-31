<template>
  <div class="merged-page">
    <SegmentedSwitch
      :model-value="active"
      :tabs="tabs"
      :aria-label="ariaLabel"
      @update:model-value="navigate"
    />
    <router-view />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SegmentedSwitch from '@/components/SegmentedSwitch.vue'

const props = defineProps<{
  tabs: { label: string; value: string; path: string }[]
  ariaLabel?: string
}>()

const route = useRoute()
const router = useRouter()

const active = computed(
  () =>
    props.tabs.find(
      (tab) => route.path === tab.path || route.path.startsWith(`${tab.path}/`)
    )?.value ?? props.tabs[0]?.value ?? ''
)

function navigate(value: string) {
  const tab = props.tabs.find((item) => item.value === value)
  if (tab && route.path !== tab.path) router.push(tab.path)
}
</script>

<style scoped lang="scss">
.merged-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  height: 100%;
  min-height: 0;
}

.merged-page :deep(.page) {
  flex: 1;
  height: auto;
  min-height: 0;
}
</style>
