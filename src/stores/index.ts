import { createPinia } from 'pinia'

/**
 * 单例 pinia：main.ts 与 router 守卫都要用同一个实例，
 * 所以在这里创建后导出，而不是在 main.ts 内联。
 */
export const pinia = createPinia()

export * from './auth'
export * from './app'
export * from './theme'
