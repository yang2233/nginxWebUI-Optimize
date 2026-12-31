<template>
  <MergedPage
    :tabs="[
      { label: '基础参数', value: 'basic', path: '/params/basic' },
      { label: 'HTTP 参数', value: 'http', path: '/params/http' },
      { label: 'Stream 参数', value: 'stream', path: '/params/stream' }
    ]"
    aria-label="全局参数类型"
  />
</template>

<script setup lang="ts">
import MergedPage from '@/components/MergedPage.vue'
</script>
