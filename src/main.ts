import { createApp } from 'vue'
import { ElLoading, ElMessage } from 'element-plus'
import {
  ArrowDown,
  CircleClose,
  Connection,
  Document,
  Download,
  Expand,
  Files,
  Fold,
  Folder,
  FolderOpened,
  Grid,
  InfoFilled,
  Iphone,
  Key,
  List,
  Lock,
  Medal,
  Monitor,
  Notebook,
  Operation,
  Plus,
  Promotion,
  RefreshLeft,
  Search,
  SetUp,
  Setting,
  Share,
  Tickets,
  Tools,
  User
} from '@element-plus/icons-vue'
// 按需引入后，服务式组件（消息 / 确认框 / loading 指令）的样式单独引入
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/es/components/loading/style/css'
import '@/styles/index.scss'
import '@/styles/refine.scss'
import '@/styles/list.scss'
import '@/styles/switch.scss'
import '@/styles/dark.scss'

import App from './App.vue'
import router from './router'
import { pinia } from './stores'
import { useAuthStore } from './stores/auth'
import { useErrorsStore } from './stores/errors'
import { useThemeStore } from './stores/theme'

/**
 * 只注册用到的图标（而不是 Object.entries(全部图标)）。
 * 全量注册会把 200+ 个 SVG 组件打进主包，实测多出约 60 KB gzip。
 * 新增图标时在这里补一行即可；菜单里用 <component :is="'Files'" /> 按名字取。
 */
const icons = {
  ArrowDown,
  CircleClose,
  Connection,
  Document,
  Download,
  Expand,
  Files,
  Fold,
  Folder,
  FolderOpened,
  Grid,
  InfoFilled,
  Iphone,
  Key,
  List,
  Lock,
  Medal,
  Monitor,
  Notebook,
  Operation,
  Plus,
  Promotion,
  RefreshLeft,
  Search,
  SetUp,
  Setting,
  Share,
  Tickets,
  Tools,
  User
}

const app = createApp(App)

for (const [name, component] of Object.entries(icons)) {
  app.component(name, component)
}

app.use(pinia)
app.use(router)
// v-loading 指令在按需模式下需要手动注册
app.use(ElLoading)
// 应用已保存的浅色 / 深色主题（index.html 已提前写入 data-theme，避免首屏闪烁）
useThemeStore(pinia).init()

// 会话过期（任意接口 401）统一回登录页，并带回跳地址
window.addEventListener('app:unauthorized', () => {
  const current = router.currentRoute.value
  if (current.path === '/login') return
  const auth = useAuthStore(pinia)
  auth.admin = null
  void router.replace({
    path: '/login',
    query: current.fullPath && current.fullPath !== '/' ? { redirect: current.fullPath } : {}
  })
})

// 兜底：组件树之外的异常也给出可读提示，而不是只剩白屏
app.config.errorHandler = (error, _instance, info) => {
  console.error('[vue]', info, error)
  useErrorsStore(pinia).capture(error, `vue:${info}`)
  ElMessage.error((error as Error)?.message || '页面执行出错，请刷新重试')
}

window.addEventListener('unhandledrejection', (event) => {
  if ((event.reason as DOMException)?.name === 'AbortError') return
  useErrorsStore(pinia).capture(event.reason, 'promise')
})

app.mount('#app')
