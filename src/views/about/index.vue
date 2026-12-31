<template>
  <div class="page about-page">
    <section class="about-card">
      <header class="card-head">
        <div class="logo">N</div>
        <div>
          <div class="title">nginxWebUI</div>
          <div class="subtitle">nginx 图形化管理与配置生成工具</div>
        </div>
        <div class="grow" />
        <MetaChip>v{{ version }}</MetaChip>
      </header>

      <div class="section">
        <h3>系统简介</h3>
        <p>
          通过浏览器管理 nginx：维护反向代理、正向代理、负载均衡、HTTP / TCP 参数、静态站点、证书、
          用户名单与黑白名单，保存后生成 nginx 配置并支持校验、上线、重载与备份恢复。
        </p>
        <ul class="points">
          <li>配置以结构化表单维护，生成 nginx.conf 与 conf.d 拆分文件，不要求手写配置语法。</li>
          <li>支持多管理员、超级管理员 / 受限用户两种角色，以及操作记录审计。</li>
          <li>数据库可直接读取 Java 版 nginxWebUI 的 sqlite.db，无需迁移历史数据。</li>
        </ul>
      </div>
    </section>

    <section class="about-card">
      <div class="section">
        <h3>版本说明</h3>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="当前版本">v{{ version }}</el-descriptions-item>
          <el-descriptions-item label="技术路线">Python 重写版</el-descriptions-item>
          <el-descriptions-item label="数据兼容" :span="2">
            兼容 Java 版 nginxWebUI 的 SQLite 表结构，可直接打开旧库
          </el-descriptions-item>
          <el-descriptions-item label="本版内容" :span="2">
            nginx 配置管理全流程、证书管理、备份恢复、管理员与操作记录
          </el-descriptions-item>
        </el-descriptions>
      </div>
    </section>

    <section class="about-card">
      <div class="section">
        <h3>代码说明</h3>
        <p>
          前端 Vue 3 + TypeScript + Element Plus，构建产物由后端直接托管；后端 FastAPI + SQLAlchemy，
          nginx 配置通过语法树生成，避免字符串拼接导致的格式错误。
        </p>
        <ul class="points">
          <li><code>app/</code>：FastAPI 应用、接口、服务、数据库与 nginx 配置生成。</li>
          <li><code>src/</code>：Vue 页面、组件、路由与 API 封装。</li>
          <li><code>tests/</code>：后端接口与配置生成测试，覆盖主要业务流程。</li>
        </ul>
        <p class="muted">
          基于
          <a href="https://gitee.com/cym1102/nginxWebUI" target="_blank" rel="noreferrer">gitee.com/cym1102/nginxWebUI</a>
          与
          <a href="https://github.com/cym1102/nginxWebUI" target="_blank" rel="noreferrer">github.com/cym1102/nginxWebUI</a>
          重写。
        </p>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchWithTimeout } from '@/api/client'
import MetaChip from '@/components/MetaChip.vue'

const version = ref('1.0')

onMounted(async () => {
  try {
    // 后端是 GET，且直接返回 {success, version}，没有统一包的 obj
    const res = await fetchWithTimeout('/adminPage/about/health', { credentials: 'include' })
    const info = (await res.json()) as { success?: boolean; version?: string }
    if (info?.version) version.value = info.version
  } catch {
    // 版本接口失败时保留默认值
  }
})
</script>

<style scoped lang="scss">
.about-page {
  max-width: 880px;
}

.about-card {
  padding: 20px 22px;
  background: var(--app-card);
  border: 1px solid var(--app-line);
  border-radius: var(--radius);
}

.card-head {
  display: flex;
  gap: 12px;
  align-items: center;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--app-line);

  .logo {
    display: flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    font-size: 20px;
    font-weight: 700;
    color: #fff;
    background: linear-gradient(135deg, #0e7490, #22a6b3);
    border-radius: 12px;
    box-shadow: 0 6px 18px rgba(14, 116, 144, 0.26);
  }

  .title {
    font-size: 16px;
    font-weight: 650;
  }

  .subtitle {
    margin-top: 2px;
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.section {
  padding-top: 16px;

  h3 {
    margin: 0 0 10px;
    font-size: 13px;
    font-weight: 650;
    color: var(--app-text);
  }

  p {
    margin: 0 0 8px;
    font-size: 13px;
    line-height: 1.8;
    color: var(--app-text-2);
  }

  a {
    color: var(--el-color-primary);
  }
}

.points {
  padding-left: 18px;
  margin: 8px 0;

  li {
    margin: 4px 0;
    font-size: 13px;
    line-height: 1.7;
    color: var(--app-text-2);
  }

  code {
    padding: 1px 4px;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    background: var(--app-subtle);
    border-radius: 4px;
  }
}

.muted {
  color: var(--app-text-3);
}
</style>
