import { fileURLToPath, URL } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import ElementPlus from 'unplugin-element-plus/vite'

/**
 * 开发：npm run dev        （代理到本机已运行的 nginxWebUI，默认 8080）
 * 开发：npm run dev:mock   （不依赖后端，用内置假数据）
 * 打包：npm run build      （产物直接输出到 app/static/ui/，由 Python 后端托管）
 */
export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const backend = env.VITE_BACKEND || 'http://127.0.0.1:8080'

  return {
    // 生产挂在 /ui/ 下，与旧页面 /adminPage/** 并存
    base: command === 'build' ? '/ui/' : '/',
    plugins: [
      vue(),
      // Element Plus 按需引入：模板里的 <el-*> 自动 import，样式跟着组件走
      Components({
        resolvers: [ElementPlusResolver({ importStyle: 'css' })],
        dts: 'src/components.d.ts'
      }),
      // 手动 import 的 ElMessage / ElMessageBox / ElLoading 也补上样式
      ElementPlus({ useSource: false })
    ],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
    },
    server: {
      port: 5173,
      proxy: {
        '/adminPage': { target: backend, changeOrigin: true },
        '/api': { target: backend, changeOrigin: true }
      }
    },
    build: {
      // 直接产出到后端的静态目录，`python run.py` 时自动可用
      outDir: 'app/static/ui',
      emptyOutDir: true,
      chunkSizeWarningLimit: 900,
      rollupOptions: {
        output: {
          // 框架运行时单独成块；Element Plus 按需引入后由 Rollup 自动拆分
          manualChunks: {
            vue: ['vue', 'vue-router', 'pinia']
          }
        }
      }
    }
  }
})
