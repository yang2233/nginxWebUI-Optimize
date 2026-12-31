<template>
  <MergedPage
    :tabs="[
      { label: '用户名单', value: 'password', path: '/access/password' },
      { label: 'IP 名单', value: 'deny-allow', path: '/access/deny-allow' }
    ]"
    aria-label="访问控制类型"
  />
</template>

<script setup lang="ts">
import MergedPage from '@/components/MergedPage.vue'
</script>
