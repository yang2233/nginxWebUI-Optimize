<template>
  <el-config-provider :locale="zhCn">
    <router-view v-slot="{ Component }">
      <component :is="Component" />
    </router-view>
  </el-config-provider>
</template>

<script setup lang="ts">
// 应用根组件：挂载路由出口 + Element Plus 全局中文语言包。
import zhCn from 'element-plus/es/locale/lang/zh-cn'
</script>
