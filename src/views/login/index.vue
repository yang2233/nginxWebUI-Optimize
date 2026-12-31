<template>
  <div class="auth-page">
    <div class="auth-orb auth-orb-a" aria-hidden="true" />
    <div class="auth-orb auth-orb-b" aria-hidden="true" />
    <div class="auth-orb auth-orb-c" aria-hidden="true" />
    <span
      v-for="(star, index) in stars"
      :key="index"
      class="auth-star"
      :style="{
        top: star.top,
        left: star.left,
        width: star.size + 'px',
        height: star.size + 'px',
        animationDelay: star.delay
      }"
      aria-hidden="true"
    />

    <main class="auth-wrap">
      <header class="auth-brand">
        <span class="auth-logo">N</span>
        <span class="auth-name">nginxWebUI</span>
      </header>

      <section class="auth-card">
        <div class="auth-head">
          <h1>{{ initMode ? '创建管理员' : '欢迎回来' }}</h1>
          <p>{{ initMode ? '首次启动，请设置管理员账号' : '登录以继续管理 nginx 配置' }}</p>
        </div>

        <p v-if="MOCK" class="auth-note">Mock 模式：任意账号密码可登录</p>
        <p v-else-if="testMode" class="auth-note test-note">测试模式：验证码已关闭，密码已填充</p>
        <p v-if="initMode && !MOCK" class="auth-note">首次启动，请创建管理员账号</p>

        <el-form
          v-if="initMode"
          ref="initRef"
          :model="initForm"
          :rules="initRules"
          label-position="top"
          size="large"
          @submit.prevent="submitInit"
        >
          <el-form-item label="管理员用户名（固定为 admin）" prop="name">
            <el-input ref="initNameRef" v-model="initForm.name" autocomplete="username" :prefix-icon="User" disabled />
          </el-form-item>
          <el-form-item label="密码" prop="pass">
            <el-input
              v-model="initForm.pass"
              type="password"
              show-password
              autocomplete="new-password"
              :prefix-icon="Lock"
            />
          </el-form-item>
          <el-form-item label="确认密码" prop="confirm">
            <el-input
              v-model="initForm.confirm"
              type="password"
              show-password
              autocomplete="new-password"
              :prefix-icon="Lock"
            />
          </el-form-item>
          <el-button type="primary" class="auth-submit" size="large" :loading="loading" native-type="submit">
            创建管理员并进入
          </el-button>
        </el-form>

        <el-form
          v-else
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          size="large"
          @submit.prevent="submit"
        >
          <el-form-item label="用户名" prop="name">
            <el-input
              ref="nameRef"
              v-model="form.name"
              name="username"
              autocomplete="username"
              :prefix-icon="User"
            />
          </el-form-item>

          <el-form-item label="密码" prop="pass">
            <el-input
              v-model="form.pass"
              type="password"
              name="password"
              show-password
              autocomplete="current-password"
              :prefix-icon="Lock"
            />
          </el-form-item>

          <el-form-item v-if="!testMode" label="验证码" prop="code">
            <div class="auth-captcha">
              <el-input v-model="form.code" :prefix-icon="Key" autocomplete="off" @keyup.enter="submit" />
              <img
                v-if="!MOCK"
                class="auth-captcha-img"
                :src="captchaUrl"
                alt="验证码"
                title="看不清？点击刷新"
                @click="refreshCaptcha"
              />
            </div>
          </el-form-item>

          <el-button type="primary" class="auth-submit" size="large" :loading="loading" native-type="submit">
            登录
          </el-button>
        </el-form>
      </section>

      <p class="auth-foot">nginxWebUI · 简洁 · 安全 · 高效</p>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Key, Lock, User } from '@element-plus/icons-vue'
import { MOCK, fetchWithTimeout } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const stars = [
  { top: '16%', left: '12%', size: 4, delay: '0s' },
  { top: '27%', left: '84%', size: 3, delay: '-1.4s' },
  { top: '42%', left: '7%', size: 3, delay: '-2.8s' },
  { top: '58%', left: '90%', size: 4, delay: '-0.7s' },
  { top: '72%', left: '17%', size: 3, delay: '-3.6s' },
  { top: '80%', left: '74%', size: 4, delay: '-2.1s' },
  { top: '9%', left: '56%', size: 3, delay: '-4.2s' },
  { top: '91%', left: '41%', size: 3, delay: '-1.9s' }
]
const loading = ref(false)
const formRef = ref<FormInstance>()
const nameRef = ref<{ focus: () => void }>()
const initNameRef = ref<{ focus: () => void }>()

const initMode = ref(false)
const initRef = ref<FormInstance>()
const initForm = reactive({ name: 'admin', pass: '', confirm: '' })

const form = reactive({ name: 'admin', pass: '', code: '' })
const testMode = ref(false)

const rules = computed<FormRules>(() => ({
  name: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  pass: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  ...(testMode.value ? {} : { code: [{ required: true, message: '请输入验证码', trigger: 'blur' }] })
}))

function passwordRule(_rule: unknown, value: string, callback: (error?: Error) => void) {
  if (!value || value.length < 8 || !/[A-Z]/.test(value) || !/[a-z]/.test(value) || !/[0-9]/.test(value)) {
    callback(new Error('至少 8 位，且包含大小写字母和数字'))
    return
  }
  callback()
}

const initRules: FormRules = {
  name: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  pass: [{ validator: passwordRule, trigger: 'blur' }],
  confirm: [
    {
      validator: (_rule: unknown, value: string, callback: (error?: Error) => void) => {
        if (value !== initForm.pass) callback(new Error('两次输入的密码不一致'))
        else callback()
      },
      trigger: 'blur'
    }
  ]
}

onMounted(async () => {
  if (!MOCK) {
    try {
      const res = await fetchWithTimeout('/adminPage/about/health', { credentials: 'include' })
      const info = (await res.json()) as { testMode?: boolean }
      testMode.value = Boolean(info.testMode)
      if (testMode.value && !form.pass) form.pass = 'Admin123456'
    } catch {
      // 健康检查失败时按正式模式处理
    }
    const count = await auth.adminCount()
    initMode.value = count === 0
  }
  await nextTick()
  if (initMode.value) initNameRef.value?.focus()
  else nameRef.value?.focus()
})

const captchaSeed = ref(newCaptchaId())
const captchaUrl = computed(() => `/adminPage/login/getCode?t=${encodeURIComponent(captchaSeed.value)}`)

function newCaptchaId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function refreshCaptcha() {
  captchaSeed.value = newCaptchaId()
  // 浏览器可能恢复上一次输入的验证码；换图时一并清空，避免和新图对不上
  form.code = ''
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    await auth.login({ ...form, captchaId: captchaSeed.value })
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/server'
    router.push(redirect)
  } catch (error) {
    ElMessage.error((error as Error).message || '登录失败')
    form.code = ''
    refreshCaptcha()
  } finally {
    loading.value = false
  }
}

async function submitInit() {
  if (!initRef.value) return
  const valid = await initRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    await auth.initAdmin({ name: initForm.name.trim(), pass: initForm.pass })
    ElMessage.success('管理员已创建')
    router.push('/server')
  } catch (error) {
    ElMessage.error((error as Error).message || '创建管理员失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
.auth-page {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 40px 20px;
  overflow: hidden;
  color: #0f172a;
  background:
    radial-gradient(circle at 18% 8%, rgba(255, 255, 255, 0.96), transparent 38%),
    radial-gradient(circle at 84% 92%, rgba(191, 219, 254, 0.42), transparent 38%),
    linear-gradient(180deg, #f7fafc 0%, #eef1f5 100%);

  &::before {
    position: absolute;
    inset: 0;
    z-index: 0;
    pointer-events: none;
    content: "";
    background-image:
      linear-gradient(rgba(14, 116, 144, 0.055) 1px, transparent 1px),
      linear-gradient(90deg, rgba(14, 116, 144, 0.055) 1px, transparent 1px);
    background-size: 44px 44px;
    mask-image: radial-gradient(ellipse at center, #000 18%, transparent 78%);
    -webkit-mask-image: radial-gradient(ellipse at center, #000 18%, transparent 78%);
  }
}

.auth-orb {
  position: absolute;
  z-index: 0;
  border-radius: 50%;
  filter: blur(80px);
  pointer-events: none;
  animation: auth-float 20s ease-in-out infinite alternate;
}

.auth-orb-a {
  top: -180px;
  left: -140px;
  width: 460px;
  height: 460px;
  background: rgba(255, 255, 255, 0.88);
  animation-duration: 22s;
}

.auth-orb-b {
  right: -160px;
  bottom: -180px;
  width: 480px;
  height: 480px;
  background: rgba(147, 197, 253, 0.3);
  animation-delay: -7s;
  animation-duration: 26s;
}

.auth-orb-c {
  top: 38%;
  left: 16%;
  width: 260px;
  height: 260px;
  background: rgba(224, 242, 254, 0.72);
  animation-delay: -12s;
  animation-duration: 18s;
}

.auth-star {
  position: absolute;
  z-index: 0;
  pointer-events: none;
  background: rgba(125, 211, 252, 0.75);
  border-radius: 50%;
  box-shadow: 0 0 9px rgba(125, 211, 252, 0.55);
  animation: auth-twinkle 5.5s ease-in-out infinite;
}

.auth-wrap {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 440px;
  margin: auto;
}

.auth-brand {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  margin-bottom: 22px;
  animation: auth-fade-up 0.6s ease-out both;
}

.auth-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  margin-right: 2px;
  font-size: 21px;
  font-weight: 800;
  color: #fff;
  background: linear-gradient(135deg, #6366f1 0%, #a855f7 100%);
  border-radius: 14px;
  box-shadow: 0 10px 22px -8px rgba(99, 102, 241, 0.65);
}

.auth-name {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: #1e293b;
}

.auth-card {
  position: relative;
  padding: 34px 34px 30px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.82);
  border-radius: 28px;
  box-shadow:
    0 28px 70px -28px rgba(79, 70, 229, 0.34),
    0 8px 24px -16px rgba(15, 23, 42, 0.12);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  animation: auth-fade-up 0.6s 0.07s ease-out both;
}

.auth-head {
  margin-bottom: 24px;
  text-align: center;
  animation: auth-fade-up 0.6s 0.12s ease-out both;

  h1 {
    margin: 0 0 7px;
    font-size: 28px;
    font-weight: 800;
    line-height: 1.2;
    letter-spacing: -0.035em;
    color: #0f172a;
  }

  p {
    margin: 0;
    font-size: 13px;
    line-height: 1.6;
    color: #64748b;
  }
}

.auth-note {
  padding: 8px 11px;
  margin: -6px 0 18px;
  font-size: 11px;
  line-height: 1.6;
  color: #6d5a2b;
  background: rgba(255, 248, 230, 0.9);
  border: 1px solid #f2e2b4;
  border-radius: 9px;
}

.auth-note.test-note {
  color: #8a5a12;
  background: rgba(255, 247, 232, 0.92);
  border-color: #f5d9a8;
}

:deep(.el-form-item) {
  margin-bottom: 18px;
}

:deep(.el-form-item__label) {
  padding-bottom: 7px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: #475569;
}

:deep(.el-input__wrapper) {
  min-height: 44px;
  padding: 1px 13px;
  background: rgba(248, 250, 252, 0.82);
  border-radius: 12px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
  transition:
    background 0.2s ease,
    box-shadow 0.2s ease;
}

:deep(.el-input__wrapper:hover) {
  background: #fff;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
}

:deep(.el-input__wrapper.is-focus) {
  background: #fff;
  box-shadow:
    0 0 0 1px #6366f1 inset,
    0 0 0 3px rgba(99, 102, 241, 0.16);
}

:deep(.el-input__inner) {
  font-size: 14px;
  color: #0f172a;
}

:deep(.el-input__inner::placeholder) {
  color: #94a3b8;
}

:deep(.el-input__prefix) {
  color: #94a3b8;
}

.auth-submit {
  width: 100%;
  height: 46px;
  margin-top: 5px;
  font-size: 14px;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%);
  border: 0;
  border-radius: 12px;
  box-shadow:
    0 10px 24px -8px rgba(99, 102, 241, 0.58),
    0 4px 12px -5px rgba(99, 102, 241, 0.35);
  transition:
    transform 0.2s ease,
    box-shadow 0.25s ease,
    filter 0.2s ease;

  &:hover {
    color: #fff;
    background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%);
    box-shadow:
      0 16px 30px -9px rgba(99, 102, 241, 0.7),
      0 7px 18px -6px rgba(99, 102, 241, 0.48);
    transform: translateY(-2px);
  }

  &:active {
    transform: translateY(0);
  }
}

.auth-captcha {
  display: flex;
  gap: 10px;
  width: 100%;

  :deep(.el-input) {
    flex: 1;
  }
}

.auth-captcha-img {
  width: 150px;
  height: 52px;
  cursor: pointer;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  object-fit: contain;
}

.auth-foot {
  margin: 24px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: #94a3b8;
  text-align: center;
  animation: auth-fade-up 0.6s 0.2s ease-out both;
}

@keyframes auth-float {
  0% {
    transform: translate3d(0, 0, 0) scale(1);
  }

  50% {
    transform: translate3d(18px, -22px, 0) scale(1.06);
  }

  100% {
    transform: translate3d(-14px, 16px, 0) scale(0.96);
  }
}

@keyframes auth-twinkle {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.85);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

@keyframes auth-fade-up {
  from {
    opacity: 0;
    transform: translateY(16px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 520px) {
  .auth-page {
    align-items: flex-start;
    padding: 28px 14px;
  }

  .auth-card {
    padding: 26px 20px 22px;
    border-radius: 22px;
  }

  .auth-head h1 {
    font-size: 25px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .auth-brand,
  .auth-head,
  .auth-card,
  .auth-foot {
    animation: none;
  }

  .auth-orb,
  .auth-star {
    animation: none;
  }
}
</style>
