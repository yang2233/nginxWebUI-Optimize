<template>
  <HintTip :label="label" :width="440">
    {{ title }}
  </HintTip>
</template>

<script setup lang="ts">
import HintTip from './HintTip.vue'

withDefaults(defineProps<{ title: string; label?: string }>(), { label: '使用说明' })
</script>
