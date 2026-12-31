export interface MenuItem {
  path: string
  title: string
  /** 菜单图标名（见 components/MenuIcon.vue 的统一线性图标集） */
  icon: string
  /** 已按新框架实现则为 true，否则走占位页 */
  ready?: boolean
  /** 菜单右侧的小状态标记 */
  badge?: string
  /** 仅超级管理员可见（后端另有权限校验兜底） */
  superOnly?: boolean
}

export interface MenuGroup {
  title: string
  /** 主菜单（可折叠分组）的图标 */
  icon: string
  items: MenuItem[]
}

/**
 * 菜单即路由表：新增页面只需在这里加一行 + 建一个 view。
 *
 * 按用途分成 4 个可折叠的主菜单。
 */
export const menu: MenuGroup[] = [
  {
    title: '服务配置',
    icon: 'Operation',
    items: [
      { path: '/monitor', title: '概览', icon: 'monitor', ready: true },
      { path: '/params', title: '全局参数', icon: 'params', ready: true },
      { path: '/upstream', title: '负载均衡', icon: 'balance', ready: true },
      { path: '/proxy', title: '代理转发', icon: 'route', ready: true }
    ]
  },
  {
    title: '站点与安全',
    icon: 'FolderOpened',
    items: [
      { path: '/www', title: '静态站点', icon: 'site', ready: true },
      { path: '/template', title: '参数模板', icon: 'template', ready: true },
      { path: '/access', title: '访问控制', icon: 'shield', ready: true },
      { path: '/cert', title: '证书管理', icon: 'certificate', ready: true }
    ]
  },
  {
    title: '配置与运维',
    icon: 'SetUp',
    items: [
      { path: '/conf', title: '配置上线', icon: 'deploy', ready: true },
      { path: '/log', title: '日志追踪', icon: 'terminal', ready: true },
      { path: '/backup', title: '备份恢复', icon: 'archive', ready: true }
    ]
  },
  {
    title: '系统',
    icon: 'Setting',
    items: [
      { path: '/operation', title: '操作记录', icon: 'history', ready: true, superOnly: true },
      { path: '/about', title: '关于', icon: 'info', ready: true }
    ]
  }
]

export const flatMenu = menu.flatMap((group) => group.items)

function matches(path: string, itemPath: string) {
  return path === itemPath || path.startsWith(`${itemPath}/`)
}

export function findMenu(path: string): MenuItem | undefined {
  return flatMenu.find((item) => matches(path, item.path))
}

/** 某个路由属于哪个主菜单 */
export function findGroup(path: string): MenuGroup | undefined {
  return menu.find((group) => group.items.some((item) => matches(path, item.path)))
}
