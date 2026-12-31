import { ref } from 'vue'
import { defineStore } from 'pinia'
import { fetchNginxStatus } from '@/api/conf'
import { fetchHealth } from '@/api/system'

/**
 * nginx 运行状态的唯一来源。
 *
 * 顶栏、配置上线页、关于页共用这一份状态：
 * - 统一轮询，避免各页面定时器不同步；
 * - 启停后用 waitFor() 主动等进程出现/消失，而不是等下一次轮询。
 */
export const useNginxStatusStore = defineStore('nginx-status', () => {
  const running = ref(false)
  /** 是否已经成功拿到过一次状态，避免页面刚打开时闪一下 stop */
  const known = ref(false)
  const error = ref(false)
  /** 高权限容器直连宿主机模式：自动发现并管理宿主 nginx 进程 */
  const hostMode = ref(false)

  let timer: ReturnType<typeof setInterval> | undefined
  let inFlight: Promise<boolean | null> | null = null
  let healthLoaded = false
  let healthInFlight: Promise<void> | null = null

  async function ensureHealth(): Promise<void> {
    if (healthLoaded) return
    if (!healthInFlight) {
      healthInFlight = fetchHealth()
        .then((health) => {
          hostMode.value = Boolean(health.hostMode)
          healthLoaded = true
        })
        .catch(() => {
          // 健康检查失败时下次刷新重试，不阻塞 nginx 状态显示
        })
        .finally(() => {
          healthInFlight = null
        })
    }
    return healthInFlight
  }

  async function fetchOnce(): Promise<boolean | null> {
    try {
      const text = String(await fetchNginxStatus())
      running.value = text.includes('运行中') || text.includes('green')
      known.value = true
      error.value = false
      return running.value
    } catch {
      error.value = true
      known.value = true
      return null
    }
  }

  /** 同一时刻只发一个状态请求，顶栏和页面同时刷新时合并 */
  function refresh(): Promise<boolean | null> {
    void ensureHealth()
    if (!inFlight) {
      inFlight = fetchOnce().finally(() => {
        inFlight = null
      })
    }
    return inFlight
  }

  /**
   * 启停命令返回后，nginx 进程可能需要一两百毫秒才出现在 tasklist 里。
   * 轮询到预期状态或超时为止，解决“点了启动但右上角还是 stop”的问题。
   */
  async function waitFor(expected: boolean, timeout = 5000): Promise<boolean> {
    const deadline = Date.now() + timeout
    let value = await refresh()
    while (value !== expected && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 300))
      value = await refresh()
    }
    return value === expected
  }

  function startPolling(interval = 3000) {
    stopPolling()
    timer = setInterval(() => {
      // 后台标签页不轮询，切回来时由 focus/visibilitychange 立即刷新
      if (document.visibilityState === 'visible') void refresh()
    }, interval)
  }

  function stopPolling() {
    if (timer) clearInterval(timer)
    timer = undefined
  }

  return {
    running,
    known,
    error,
    hostMode,
    ensureHealth,
    refresh,
    waitFor,
    startPolling,
    stopPolling
  }
})
