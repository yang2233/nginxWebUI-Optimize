<template>
  <div class="layout">
    <a class="skip-link" href="#main-content">跳到主内容</a>

    <!-- 侧边栏（≤1024px 变抽屉） -->
    <aside
      id="app-sidebar"
      class="side"
      :class="{ collapsed: app.collapsed, open: drawerOpen }"
      :aria-hidden="compact && !drawerOpen ? 'true' : undefined"
      :inert="compact && !drawerOpen"
    >
      <div class="brand">
        <div class="logo" aria-hidden="true">N</div>
        <div class="brand-text">
          <div class="brand-line">
            <div class="name">nginxWebUI</div>
          </div>
        </div>
      </div>

      <nav class="menu-wrap" aria-label="主导航">
        <el-menu
          class="menu"
          :collapse="app.collapsed && !compact"
          :collapse-transition="false"
          @select="go"
        >
          <el-menu-item-group v-for="group in visibleMenu" :key="group.title" :title="group.title">
            <el-menu-item
              v-for="item in group.items"
              :key="item.path"
              :index="item.path"
              :class="{ 'is-current': route.path === item.path || route.path.startsWith(item.path + '/') }"
            >
              <el-icon><MenuIcon :name="item.icon" /></el-icon>
              <template #title>
                <span class="menu-label">{{ item.title }}</span>
                <span
                  v-if="item.badge"
                  class="menu-badge"
                  :class="{ 'is-warn': item.badge === '待完善' }"
                >
                  {{ item.badge }}
                </span>
              </template>
            </el-menu-item>
          </el-menu-item-group>
        </el-menu>
      </nav>

      <div class="side-foot">
        <span class="foot-ver">v{{ version }}</span>
      </div>
    </aside>

    <div v-if="drawerOpen" class="side-mask" @click="closeDrawer" />

    <!-- 主区 -->
    <div class="main" :class="{ collapsed: app.collapsed && !compact }">
      <header class="header">
        <h1 class="sr-only">{{ currentTitle }}</h1>

        <button
          ref="sideToggle"
          class="icon-btn"
          type="button"
          :aria-label="compact ? (drawerOpen ? '关闭菜单' : '打开菜单') : app.collapsed ? '展开菜单' : '收起菜单'"
          :aria-expanded="compact ? drawerOpen : !app.collapsed"
          aria-controls="app-sidebar"
          :title="compact ? (drawerOpen ? '关闭菜单' : '打开菜单') : app.collapsed ? '展开菜单' : '收起菜单'"
          @click="toggleSide"
        >
          <el-icon><Fold v-if="!compact && !app.collapsed" /><Expand v-else /></el-icon>
        </button>

        <div class="crumb" aria-hidden="true">
          <b>{{ currentTitle }}</b>
          <span v-if="MOCK" class="mock-badge">MOCK</span>
        </div>

        <div class="grow" />

        <el-dropdown trigger="click" @command="onNginxCommand">
          <button
            class="status-pill"
            type="button"
            :class="{ off: nginxKnown && !nginxRunning, loading: nginxBusy || !nginxKnown }"
            aria-haspopup="menu"
            :aria-label="`Nginx Web Server：${statusText}。点击管理校验、重载、启停`"
          >
            <span class="dot" aria-hidden="true" />
            <span class="status-name">Nginx Web Server：</span>
            <span class="status-value" aria-live="polite">{{ statusText }}</span>
            <el-icon class="caret" aria-hidden="true"><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="refresh">刷新状态</el-dropdown-item>
              <el-dropdown-item command="check">校验配置（nginx -t）</el-dropdown-item>
              <el-dropdown-item command="reload">重载配置</el-dropdown-item>
              <el-dropdown-item command="start" :disabled="nginxRunning" divided>启动 nginx</el-dropdown-item>
              <el-dropdown-item command="stop" :disabled="!nginxRunning">停止 nginx</el-dropdown-item>
              <el-dropdown-item command="conf" divided>打开配置上线页</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>

        <button
          class="icon-btn theme-toggle"
          type="button"
          :aria-label="theme.mode === 'dark' ? '切换到浅色模式' : '切换到深色模式'"
          :title="theme.mode === 'dark' ? '切换到浅色模式' : '切换到深色模式'"
          @click="theme.toggle()"
        >
          <el-icon><Sunny v-if="theme.mode === 'dark'" /><Moon v-else /></el-icon>
        </button>

        <el-dropdown trigger="click" @command="onUserCommand">
          <button class="user" type="button" aria-haspopup="menu" :aria-label="`账号菜单：${auth.admin?.name ?? '未登录'}`">
            <el-avatar :size="26" class="avatar" aria-hidden="true">{{ initial }}</el-avatar>
            <span class="user-name">{{ auth.admin?.name ?? '未登录' }}</span>
            <el-icon class="caret" aria-hidden="true"><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="changePass">修改密码</el-dropdown-item>
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </header>

      <!-- 内容 -->
      <main id="main-content" class="content" tabindex="-1">
        <div v-if="renderError" class="page-error" role="alert">
          <div class="pe-code">location / { return 500; }</div>
          <h2>这个页面没能渲染出来</h2>
          <p class="muted">{{ renderError }}</p>
          <el-button type="primary" @click="reloadPage">重新加载</el-button>
        </div>
        <router-view v-else v-slot="{ Component }">
          <keep-alive :max="24">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </main>
    </div>

    <!-- 修改当前登录账号的密码：需要验证旧密码 -->
    <ModalForm
      ref="passFormRef"
      title="修改密码"
      :fields="passFields"
      :submit="savePassword"
      width="460px"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onErrorCaptured, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, Expand, Fold, Moon, Sunny } from '@element-plus/icons-vue'
import { MOCK } from '@/api/client'
import { checkBaseConf, reloadNginx, runNginxCmd } from '@/api/conf'
import { changeOwnPassword } from '@/api/admin'
import ModalForm, { type FormField } from '@/components/ModalForm.vue'
import MenuIcon from '@/components/MenuIcon.vue'
import { menu, findMenu } from '@/router/menu'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import { useErrorsStore } from '@/stores/errors'
import { useNginxStatusStore } from '@/stores/nginx'
import { useThemeStore } from '@/stores/theme'

const app = useAppStore()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const nginx = useNginxStatusStore()
const theme = useThemeStore()
const errors = useErrorsStore()
const { running: nginxRunning, known: nginxKnown } = storeToRefs(nginx)

/** 受限账号隐藏仅超级管理员可见的菜单（后端接口另有权限校验） */
const visibleMenu = computed(() =>
  menu
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => !item.superOnly || auth.isSuper)
    }))
    .filter((group) => group.items.length > 0)
)

const version = '1.0'
const nginxBusy = ref(false)
const drawerOpen = ref(false)
const compact = ref(false)
const sideToggle = ref<HTMLButtonElement>()
const renderError = ref('')
const passFormRef = ref<{ open: () => void }>()

/** 修改密码：旧密码 + 新密码，新密码沿用管理员创建时的强度要求 */
function validateNewPassword(value: unknown): string | null {
  const text = String(value ?? '')
  if (!text) return '请填写新密码'
  if (text.length < 8) return '密码至少 8 位'
  if (!/[A-Z]/.test(text) || !/[a-z]/.test(text) || !/[0-9]/.test(text)) {
    return '密码需包含大小写字母和数字'
  }
  return null
}

const passFields: FormField[] = [
  {
    prop: 'oldPass',
    label: '原密码',
    type: 'password',
    required: true,
    placeholder: '请输入当前登录账号的原密码'
  },
  {
    prop: 'newPass',
    label: '新密码',
    type: 'password',
    required: true,
    placeholder: '至少 8 位，包含大小写字母和数字',
    validator: validateNewPassword
  },
  {
    prop: 'confirmPass',
    label: '确认新密码',
    type: 'password',
    required: true,
    placeholder: '再次输入新密码',
    validator: (value, values) => {
      const text = String(value ?? '')
      if (!text) return '请再次输入新密码'
      return text === String(values.newPass ?? '') ? null : '两次输入的新密码不一致'
    }
  }
]

async function savePassword(values: Record<string, unknown>) {
  await changeOwnPassword(String(values.oldPass ?? ''), String(values.newPass ?? ''))
  ElMessage.success('密码已修改')
}

/** 页面组件抛错时显示可读的兜底，而不是整块白屏 */
onErrorCaptured((error) => {
  renderError.value = (error as Error)?.message || '未知错误'
  errors.capture(error, 'render')
  console.error('[page]', error)
  return false
})

function reloadPage() {
  window.location.reload()
}

/** 屏幕阅读器读到的状态文本，与视觉文案保持一致 */
const statusText = computed(() => (nginxBusy.value || !nginxKnown.value ? '检测中' : nginxRunning.value ? '运行中' : '已停止'))

let media: MediaQueryList | undefined

function syncCompact(event: MediaQueryList | MediaQueryListEvent) {
  compact.value = event.matches
  if (!event.matches) drawerOpen.value = false
}

function toggleSide() {
  if (compact.value) {
    drawerOpen.value = !drawerOpen.value
    return
  }
  app.toggleCollapse()
}

function closeDrawer() {
  if (!drawerOpen.value) return
  drawerOpen.value = false
  // 关闭后把焦点还给汉堡键，键盘用户不会"丢焦点"
  sideToggle.value?.focus()
}

/** 抽屉打开时把焦点移进菜单，Esc 可关闭 */
watch(drawerOpen, async (open) => {
  if (!open) return
  await nextTick()
  const first = document.querySelector<HTMLElement>('.side .el-menu-item')
  if (!first) return
  // Element 的菜单项默认不在 Tab 序列里，补 -1 才能用代码聚焦（不改变 Tab 顺序）
  first.setAttribute('tabindex', '-1')
  first.focus()
})

function onEscape(event: KeyboardEvent) {
  if (event.key === 'Escape' && drawerOpen.value) closeDrawer()
}

async function refreshStatus(showMessage = false) {
  const value = await nginx.refresh()
  if (!showMessage) return
  if (value === null) ElMessage.warning('无法获取 nginx 状态，请先在「配置上线」页设置路径')
  else ElMessage.success(value ? 'nginx 正在运行' : 'nginx 未运行')
}

function plain(text: string) {
  return String(text ?? '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .trim()
}

async function onNginxCommand(command: string) {
  if (command === 'conf') {
    router.push('/conf')
    return
  }
  if (command === 'refresh') {
    await refreshStatus(true)
    return
  }

  if (command === 'stop') {
    const confirmed = await ElMessageBox.confirm('停止后所有由本机 nginx 承载的站点都会不可用，确认停止？', '停止 nginx', {
      type: 'warning',
      confirmButtonText: '停止',
      cancelButtonText: '取消'
    }).catch(() => false)
    if (!confirmed) return
  }

  nginxBusy.value = true
  try {
    let text = ''
    if (command === 'check') text = await checkBaseConf()
    else if (command === 'reload') text = await reloadNginx({})
    else if (command === 'start') text = await runNginxCmd('startNormal')
    else if (command === 'stop') text = await runNginxCmd('stopNormal')

    const failed = /失败|错误|error/i.test(plain(text))
    if (failed) {
      ElMessage.error(plain(text).split('\n').slice(-3).join('\n') || '执行失败')
    } else if (command === 'start' || command === 'stop') {
      // 进程刚启动/退出时 tasklist 还没更新，等它真正出现/消失再提示
      const stateOk = await nginx.waitFor(command === 'start')
      if (stateOk) {
        ElMessage.success(command === 'start' ? 'nginx 已启动' : 'nginx 已停止')
      } else {
        ElMessage.warning(
          command === 'start'
            ? '启动命令已执行，但未检测到 nginx 进程，请查看 logs/error.log'
            : '停止命令已执行，但 nginx 进程仍在运行'
        )
      }
    } else {
      ElMessage.success(command === 'check' ? '配置校验通过' : '操作已完成')
      await nginx.refresh()
    }
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败，请先在「配置上线」页设置 nginx 路径')
  } finally {
    nginxBusy.value = false
  }
}

function onWindowActive() {
  if (document.visibilityState === 'hidden') return
  void nginx.refresh()
}

onMounted(() => {
  media = window.matchMedia('(max-width: 1024px)')
  syncCompact(media)
  media.addEventListener('change', syncCompact)
  window.addEventListener('keydown', onEscape)

  void refreshStatus()
  nginx.startPolling(3000)
  window.addEventListener('focus', onWindowActive)
  document.addEventListener('visibilitychange', onWindowActive)
})

onBeforeUnmount(() => {
  media?.removeEventListener('change', syncCompact)
  window.removeEventListener('keydown', onEscape)
  nginx.stopPolling()
  window.removeEventListener('focus', onWindowActive)
  document.removeEventListener('visibilitychange', onWindowActive)
})

const currentTitle = computed(() => (route.meta.title as string) || findMenu(route.path)?.title || '')
const initial = computed(() => (auth.admin?.name ?? 'A').slice(0, 1).toUpperCase())

/** 路由变化：关闭移动端菜单、清空渲染错误 */
watch(
  () => route.path,
  () => {
    closeDrawer()
    renderError.value = ''
  },
  { immediate: true }
)

function go(path: string) {
  closeDrawer()
  if (route.path !== path) router.push(path)
}

async function onUserCommand(command: string) {
  if (command === 'changePass') {
    passFormRef.value?.open()
    return
  }
  if (command === 'logout') {
    await auth.logout()
    router.push('/login')
  }
}
</script>

<style scoped lang="scss">
/* 功能未完成标记：侧栏里用琥珀色，和页面顶部的「待完善」提示保持一致 */
.side .menu .menu-badge.is-warn {
  color: #b45309;
  background: rgba(245, 158, 11, 0.12);
  border-color: rgba(245, 158, 11, 0.3);
}

</style>
