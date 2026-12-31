import { api } from './client'
import type { ParamRow } from '@/components/ParamTable.vue'

/** com.cym.model.Template：参数模板（一组可复用的 nginx 指令） */
export interface TemplateRow {
  id?: string
  name: string
  /** 适用位置："" / server / server1 / server2 / location / upstream */
  def?: string
  /** 保存时：是否设为对应位置的默认模板 */
  isDefault?: boolean
  /** 列表返回：当前是否被标记为 server / location 默认 */
  defaultServer?: boolean
  defaultLocation?: boolean
  /** 列表预览用：模板内参数 */
  paramList?: ParamRow[]
}

export interface TemplateDetail {
  template: TemplateRow
  count: number
  paramList: ParamRow[]
}

/** 默认模板（带模板内参数），新建反向代理时直接展开 */
export interface TemplateDefault {
  id: string
  name: string
  def?: string
  paramList: ParamRow[]
}

export interface TemplateDefaults {
  server: TemplateDefault[]
  location: TemplateDefault[]
}

/** 适用位置下拉项 */
export const TEMPLATE_DEFS = [
  { label: '通用（不限位置）', value: 'none' },
  { label: 'server 块', value: 'server' },
  { label: 'server（TCP）', value: 'server1' },
  { label: 'server（UDP）', value: 'server2' },
  { label: 'location 块', value: 'location' },
  { label: 'upstream 块', value: 'upstream' }
]

export function listTemplates(signal?: AbortSignal) {
  return api.post<TemplateRow[]>('/adminPage/template/getTemplate', undefined, { signal })
}

export function fetchTemplateDetail(id: string) {
  return api.post<TemplateDetail>('/adminPage/template/detail', { id })
}

export function fetchTemplateDefaults() {
  return api.post<TemplateDefaults>('/adminPage/template/defaults')
}

/** 只切换模板的默认标记，不重写模板参数 */
export function setTemplateDefault(id: string, isDefault: boolean) {
  return api.post('/adminPage/template/setDefault', { id, isDefault: isDefault ? '1' : '0' })
}

/** 后端签名是 addOver(Template template, String paramJson)，所以参数是平铺的 */
export function saveTemplate(template: TemplateRow, params: ParamRow[]) {
  return api.post('/adminPage/template/addOver', {
    id: template.id,
    name: template.name,
    def: template.def === 'none' ? '' : (template.def ?? ''),
    isDefault: template.isDefault ? '1' : '0',
    paramJson: JSON.stringify(params)
  })
}

export function deleteTemplate(id: string) {
  return api.post('/adminPage/template/del', { id })
}
