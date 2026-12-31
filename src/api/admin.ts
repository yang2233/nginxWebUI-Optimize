import { api } from './client'

/** 单管理员模式：只保留当前登录 admin 修改自己的密码。 */
export function changeOwnPassword(oldPass: string, newPass: string) {
  return api.post('/adminPage/admin/changePassword', { oldPass, newPass })
}
