<template>
  <MergedPage
    :tabs="[
      { label: '反向代理', value: 'server', path: '/proxy/server' },
      { label: '正向代理', value: 'forward', path: '/proxy/forward' },
      { label: '四层代理', value: 'tcp', path: '/proxy/tcp' }
    ]"
    aria-label="代理类型"
  />
</template>

<script setup lang="ts">
import MergedPage from '@/components/MergedPage.vue'
</script>
