import { ref } from 'vue'
import { defineStore } from 'pinia'

export type ThemeMode = 'light' | 'dark'

const STORAGE_KEY = 'nginxwebui:theme'

function readStored(): ThemeMode {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

function applyTheme(mode: ThemeMode) {
  if (typeof document === 'undefined') return
  document.documentElement.dataset.theme = mode
  document.documentElement.style.colorScheme = mode
}

/**
 * 浅色 / 深色模式：写入 <html data-theme="...">，样式集中在 styles/dark.scss。
 * 初始值在 index.html 的内联脚本里先落一次，避免深色刷新时闪白。
 */
export const useThemeStore = defineStore('theme', () => {
  const mode = ref<ThemeMode>(readStored())

  function setMode(next: ThemeMode) {
    mode.value = next
    applyTheme(next)
    try {
      localStorage.setItem(STORAGE_KEY, next)
    } catch {
      // 隐私模式下无法持久化时，仅本次会话生效
    }
  }

  function toggle() {
    setMode(mode.value === 'dark' ? 'light' : 'dark')
  }

  function init() {
    applyTheme(mode.value)
  }

  return { mode, setMode, toggle, init }
})
