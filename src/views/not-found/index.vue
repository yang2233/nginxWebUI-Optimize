<template>
  <div class="page nf-page">
    <section class="nf-card">
      <pre class="nf-code" aria-label="nginx 配置：404"><span class="c"># 这个地址没有对应的页面</span>
location <span class="p">{{ displayPath }}</span> {
    return <span class="n">404</span>;
}</pre>

      <div class="nf-body">
        <p class="nf-eyebrow">404 · Not Found</p>
        <h2>链接可能过期，或者地址拼错了</h2>
        <p class="muted">
          当前地址 <code>{{ displayPath }}</code> 不在菜单里。可以回到反向代理继续操作，或返回上一页。
        </p>

        <div class="nf-actions">
          <el-button type="primary" @click="router.push('/server')">回到反向代理</el-button>
          <el-button @click="router.back()">返回上一页</el-button>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const displayPath = computed(() => {
  const path = route.path || '/'
  return path.length > 60 ? `${path.slice(0, 57)}…` : path
})
</script>

<style scoped lang="scss">
.nf-page {
  align-items: center;
  justify-content: center;
}

.nf-card {
  display: grid;
  grid-template-columns: minmax(280px, 420px) minmax(280px, 1fr);
  gap: 24px;
  align-items: center;
  width: 100%;
  max-width: 920px;
  padding: 28px;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);
  box-shadow: var(--shadow-card);
}

.nf-code {
  padding: 18px;
  margin: 0;
  overflow: auto;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.8;
  color: #cdd6e4;
  white-space: pre-wrap;
  word-break: break-all;
  background: #0f141c;
  border: 1px solid #1f2a3a;
  border-radius: var(--radius-md);

  .c {
    color: #8ba0b8;
  }

  .p {
    color: #7dd3fc;
  }

  .n {
    color: #fcd34d;
  }
}

.nf-body {
  min-width: 0;

  h2 {
    margin: 6px 0 10px;
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }

  p {
    margin: 0 0 16px;
    font-size: 13px;
    line-height: 1.7;
  }

  code {
    padding: 1px 5px;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    color: var(--primary);
    background: var(--primary-soft);
    border-radius: 4px;
  }
}

.nf-eyebrow {
  margin: 0 !important;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px !important;
  color: var(--app-text-3);
  letter-spacing: 0.04em;
}

.nf-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (max-width: 720px) {
  .nf-card {
    grid-template-columns: 1fr;
    gap: 18px;
    padding: 20px;
  }

  .nf-body h2 {
    font-size: 16px;
  }
}
</style>
