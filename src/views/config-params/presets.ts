import type { FormField } from '@/components/ModalForm.vue'
import { basicApi, httpApi, streamApi, type ConfigApi } from '@/api/config'
import type { ParamImportContext } from '@/api/conf'

export interface ParamPreset {
  title: string
  api: ConfigApi
  fields: FormField[]
  /** 列表里是否显示"启用"列（只有 http 参数有 enable） */
  showEnable: boolean
  /** 是否显示建议配置向导 */
  showWizard: boolean
  /** 配置导入解析的上下文 */
  context: ParamImportContext
}

/**
 * 三组参数的形状一致（指令 + 值），所以共用同一个页面组件。
 * 这里就是"配置即页面"的注册表：新增一组参数，加一条即可。
 */
export const presets: Record<string, ParamPreset> = {
  basic: {
    title: '基础参数',
    api: basicApi,
    showEnable: true,
    showWizard: true,
    context: 'basic',
    fields: [
      { prop: 'name', label: '指令', placeholder: 'worker_processes', required: true },
      { prop: 'value', label: '值', type: 'textarea', rows: 6, placeholder: 'auto' }
    ]
  },
  http: {
    title: 'HTTP 参数',
    api: httpApi,
    showEnable: true,
    showWizard: true,
    context: 'http',
    fields: [
      { prop: 'name', label: '指令', placeholder: 'client_max_body_size', required: true },
      { prop: 'value', label: '值', type: 'textarea', rows: 6, placeholder: '100m' }
    ]
  },
  stream: {
    title: 'Stream 参数',
    api: streamApi,
    showEnable: true,
    showWizard: true,
    context: 'stream',
    fields: [
      { prop: 'name', label: '指令', placeholder: 'worker_connections', required: true },
      { prop: 'value', label: '值', type: 'textarea', rows: 6, placeholder: '1024' }
    ]
  }
}

export type PresetKey = keyof typeof presets
