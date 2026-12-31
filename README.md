# nginxWebUI

本地运行的 nginx 配置管理台：把反向代理、正向代理、四层代理、负载均衡、全局参数、站点与证书等配置存进数据库，在网页上编辑，由后端生成 `nginx.conf`，再执行 `nginx -t` / `nginx -s reload` 完成校验和上线。

- **后端**：Python 3.10+ · FastAPI · SQLAlchemy
- **前端**：Vue 3 · TypeScript · Element Plus · Vite；构建产物已随仓库提供，直接启动即可使用
- **存储**：默认 SQLite（`data/sqlite.db`），可选远程 MySQL 5.7+ / 8.0（PyMySQL，`utf8mb4`）
- **界面**：响应式侧栏 · 浅色 / 深色主题 · 实时配置预览

> **安全提醒**：本系统需要 root 权限执行 nginx 命令。请使用强密码，只在内网或 VPN 中访问，不要直接暴露到公网。

<a id="toc"></a>
## 目录

- [功能速览](#overview)
- [界面预览](#screenshots)
- [快速开始](#quick-start)
- [界面与交互](#ui)
- [功能说明](#features)
  - [反向代理](#proxy) · [正向代理](#forward) · [四层代理（TCP/UDP）](#tcp) · [负载均衡](#upstream)
  - [全局参数与建议配置](#params) · [IP 名单与访问控制](#access) · [静态站点](#www) · [配置上线](#conf)
  - [备份恢复](#backup) · [证书](#cert) · [日志与概览](#logs) · [账号与操作记录](#account)
- [远程 MySQL](#mysql)
- [数据目录](#data)
- [前端开发](#frontend)
- [测试与开发约定](#test)
- [生产部署](#deploy)
- [目录结构](#layout)
- [忘记密码](#forgot-password)
- [开源协议](#license)

<a id="overview"></a>
## 功能速览

| 模块 | 能力 |
|---|---|
| 代理转发 | 同一页面切换反向代理 / 正向代理 / 四层（TCP·UDP）；多监听绑定；批量设置证书；实时预览、克隆、启停、端口检测、从配置导入 |
| 配置上线 | 自动探测 nginx 目录；生成或读取配置；按域名拆分 `conf.d`；校验 → 上线并重载；上线前预检证书文件；在线文件与临时编辑；`Ctrl+S` |
| 负载均衡 | 上游节点增删改、权重 / 超时 / 失败次数 / 连接数 / 备用与停用状态；行内编辑、克隆、整组启停 |
| 全局参数 | 基础 / HTTP / Stream 参数；建议配置；配置片段预览；`map` 等配置块；模板与配置导入；排序、搜索、启停 |
| 访问控制 | 用户名单（Basic Auth）与 IP 名单；名单复用与应用区域展示；反向代理 / 正向代理 / 四层代理按需引用 |
| 站点与证书 | 静态站点包上传与路径安全检查；acme.sh 申请 / 续签 / 自动续签；上传 PEM / KEY；服务器本地证书路径；证书文件健康检查 |
| 备份与恢复 | 线上 nginx 配置与整库配置分别备份、恢复、下载、导入；恢复前自动备份；默认保留最近 30 份 |
| 日志与概览 | access / error 日志实时追踪、历史查询、跨轮转文件按日期筛选；资产统计（代理 / 负载均衡 / 站点 / 证书 / 访问控制等）；CPU / 内存 / 磁盘 / 证书状态监控 |
| 账号与审计 | 登录验证码、单一 `admin` 超级管理员、首次启动引导、修改密码；操作记录保留 30 天 |
| 界面体验 | 浅色 / 深色主题切换、统一单卡片列表、胶囊标签、行选中底纹、响应式抽屉侧栏、无障碍焦点样式 |

<a id="screenshots"></a>
## 界面预览

> 截图仅用于展示界面：除「编辑反向代理与实时预览」外，其余均来自隔离演示环境与虚构域名（`*.example.com`）；该图已对背景中的真实域名及预览中的证书路径做脱敏处理。

| 概览（浅色主题） | 概览（深色主题） |
|:---:|:---:|
| [![概览：运行状态、资产统计、证书到期与 CPU / 内存趋势](docs/screenshots/overview-light.png)](docs/screenshots/overview-light.png) | [![深色主题概览](docs/screenshots/overview-dark.png)](docs/screenshots/overview-dark.png) |

**编辑反向代理与实时预览（分屏视图）**

[![编辑反向代理与实时预览](docs/screenshots/proxy-edit-split.png)](docs/screenshots/proxy-edit-split.png)

| 反向代理 | 配置上线（校验通过） |
|:---:|:---:|
| [![反向代理列表](docs/screenshots/reverse-proxy.png)](docs/screenshots/reverse-proxy.png) | [![配置上线](docs/screenshots/config-deploy.png)](docs/screenshots/config-deploy.png) |
| **证书管理** | **负载均衡** |
| [![证书管理](docs/screenshots/certificates.png)](docs/screenshots/certificates.png) | [![负载均衡](docs/screenshots/upstream.png)](docs/screenshots/upstream.png) |

<a id="quick-start"></a>
## 快速开始

### 环境要求

- Python 3.10+（推荐 3.12）
- nginx（可选；控制台可独立启动，校验 / 上线并重载 / 启停时才会执行 nginx，路径在页面中配置）
- MySQL 5.7+ / 8.0（可选，仅使用远程 MySQL 时需要；已在 8.0.36 验证）
- Node.js 18+（仅前端开发需要）
- Docker 24+ / Docker Compose v2（可选，Docker 部署时使用；镜像只含控制台，通过高权限直连管理宿主机已有 nginx）

### 安装依赖

在仓库根目录执行。依赖会安装到当前 Python 用户目录，不需要 venv：

```powershell
python -m pip install --user -r requirements.txt
```

Linux / macOS：

```bash
python3 -m pip install --user -r requirements.txt
```

如果提示权限不足，可在管理员终端去掉 `--user` 再安装。

### 启动

```powershell
python run.py --server.port=8080
```

打开 <http://localhost:8080/ui/>。

首次启动且管理员表为空时，页面会引导创建唯一管理员 `admin`，创建后自动登录。

也可以在启动时预置管理员，适合自动化部署：

```powershell
python run.py --server.port=8080 --init.admin=admin --init.pass=Admin123456
```

`--init.admin` 只支持 `admin`；`--init.admin` / `--init.pass` 仅在 admin 不存在时生效，已有 admin 时不会修改密码或覆盖业务数据。

### 本地测试模式

仅限本地调试，正式环境不要开启：

```powershell
$env:NGINXWEBUI_TEST_MODE='1'
python run.py --server.port=8080
```

开启后登录页隐藏验证码，并预填 `admin / Admin123456`。也可以只设置 `NGINXWEBUI_TEST_CAPTCHA=1234`，固定验证码但不关闭校验。

### 启动参数

| 参数 | 说明 |
|---|---|
| `--project.home=./data` | 项目数据目录，默认 `./data` |
| `--server.port=8080` | HTTP 监听端口 |
| `--init.admin=admin` | 空库时创建的管理员用户名（固定 admin） |
| `--init.pass=...` | 空库时创建的管理员密码 |
| `--project.database.url=...` | 完整 SQLAlchemy URL，优先级最高 |
| `--project.database.host=...` | MySQL 主机；填写后使用远程 MySQL |
| `--project.database.port=3306` | MySQL 端口 |
| `--project.database.name=...` | MySQL 数据库名 |
| `--project.database.username=...` | MySQL 用户名 |
| `--project.database.password=...` | MySQL 密码（建议用 `NGINXWEBUI_DB_PASSWORD`） |
| `--project.database.charset=utf8mb4` | MySQL 字符集 |
| `--project.database.ssl=true` | 启用 MySQL SSL（不校验证书时配合 `ssl-verify-cert=false`） |
| `--project.database.ssl-ca/ssl-cert/ssl-key=...` | MySQL 客户端 SSL 证书 |
| `--project.database.pool-size/max-overflow/pool-recycle=...` | MySQL 连接池参数 |

更多参数见 `python run.py --help`；数据库参数也可用环境变量（见[远程 MySQL](#mysql)）。

<a id="ui"></a>
## 界面与交互

### 浅色 / 深色主题

- 顶栏右上角、字母头像左侧提供 **月亮 / 太阳按钮**：浅色模式显示月亮（点击进入深色），深色模式显示太阳（点击回到浅色）。
- 右上角账号字母头像随主题反转：**浅色模式黑底白字，深色模式白底黑字**，保证在两种顶栏背景下都醒目。
- 深色模式采用柔和蓝灰底而非纯黑（主画布 `#0e141f`、卡片 `#18202d`、主文字 `#dbe2ea`，低饱和强调色），覆盖布局、列表、筛选、表格、分页、弹窗、表单、日志终端、概览图表与登录页。
- 配置上线页的代码编辑器在深色模式下使用独立的深色语法高亮，切换主题时实时换肤。
- 主题偏好保存在浏览器本地，刷新后保持；首屏渲染前即应用主题，避免深色刷新时闪白。登录页同样跟随主题。

### 列表页

- 筛选/工具栏、表格与分页合并为**一张大卡片**，减少碎片空白；页面切换使用弱化胶囊页签，不抢主操作按钮视觉。
- 状态列统一命名为「状态」；勾选行后整行保留**与悬停一致的浅灰底纹**（含固定勾选列与操作列），取消勾选恢复。
- 数据标签统一为**胶囊**，并按语义着色：
  - 反向代理类型：`动态` 蓝、`静态` 紫、`负载均衡` 靛蓝、`重定向` 琥珀、`空白` 灰；
  - 协议与安全：`HTTPS` 绿色低危胶囊，`TCP` 蓝、`UDP` 紫，`CONNECT`、`自动续签` 绿，`认证` 蓝；
  - `原始配置` / `历史路径` 等提示型标签保留琥珀色；
  - 路径、目标、上游节点、DNS、端口等数据型标签使用中性灰 / 淡灰胶囊。
- 列表支持列显隐、行密度、分页与多选批量操作；点击行进入编辑，开关、勾选框等控件不会误触发行点击。
- 窄屏下侧栏变为抽屉，顶栏按钮自动收紧；提供跳转主内容链接与 `:focus-visible` 键盘焦点样式。

### 监听绑定与编辑弹窗

- 反向代理、正向代理、四层代理的监听改为**多行监听绑定**：每行独立填写监听 IP、端口与协议。
  - 反向代理：每行可选 HTTP / HTTPS，同一代理可混排不同 IP、端口与协议；
  - 正向代理：可配置多个监听 IP / 端口；
  - 四层代理：每行可选 TCP / UDP，可混排；Windows 等不支持 UDP 的环境会禁用 UDP 选项。
- 旧数据按原有 `listen` / `ssl` / `proxy_type` 字段自动推导绑定，升级后无需手工迁移；保存时会同步回旧字段以兼容日志命名与历史逻辑。
- 反向代理、正向代理、四层代理、负载均衡等编辑弹窗采用固定高度与可切换视图：**配置视图 / 分屏视图 / 预览视图**；预览视图实时显示将写入的 nginx 配置。

<a id="features"></a>
## 功能说明

<a id="proxy"></a>
### 反向代理

新建反向代理后填写域名、备注，并在「监听绑定」中添加监听行（每行：协议 HTTP/HTTPS、监听 IP、端口；IP 留空监听所有地址，IPv6 使用 `[::]`）。支持：

- 多个监听行混排 HTTP 与 HTTPS，分别生成对应的 `listen`；HTTPS 行配合 SSL 证书与 TLS 协议版本；
- 选择已有证书、上传 PEM / KEY、或直接引用证书目录中的文件；SSL 协议版本按 TLSv1 / 1.1 / 1.2 / 1.3 勾选，默认 TLS 1.2 / 1.3；
- 代理路径支持动态代理、静态目录、负载均衡、重定向与空白（保留空白 location）；每个 location 可配置独立参数、`if` 等配置块；
- 从一份或多份 `.conf` 文件导入 server 块；
- 勾选多条代理后可使用「批量设置证书」统一替换证书引用：只更新已开启 HTTPS 的反向代理，未开启 HTTPS 的自动跳过；证书文件缺失或无效时不可应用，其他配置保持不变；
- 实时预览、克隆、删除、启用 / 停用、复制域名、端口占用检测；
- 在「代理路径」预览中按 `动态 / 静态 / 负载均衡 / 重定向` 分色展示；列表支持端口占用检测、启用切换等。

反向代理的 HTTPS 监听在列表中显示为绿色胶囊；HTTP 为灰色胶囊；带「跳转到 HTTPS」的监听会显示跳转图标。

<a id="forward"></a>
### 正向代理

用于让内网客户端通过本机 nginx 访问外部网站：

- 填写名称、监听绑定（支持多监听 IP / 端口，如 `3128`、`0.0.0.0:3128`、`[::]:3128`）、DNS 解析服务器、DNS 缓存时间与超时；
- 可选 `reuseport`、IP 名单、Basic 认证（名单与密码分别来自「IP 名单」「用户名单」页面）；
- 可选 CONNECT 隧道：允许端口、连接超时、数据传输超时；**默认关闭**；
- 支持 SSL Server Name（SNI）、HTTP 版本、重试条件 / 次数 / 超时，以及代理访问日志与错误日志（文件名自动加监听端口前缀，避免不同代理共用日志）；
- 编辑弹窗支持「配置视图 / 分屏视图 / 预览视图」，实时预览将写入的 server；列表支持克隆、启停、删除与端口检测；
- 名称仅用于列表展示和搜索，不写入生成的配置；拆分配置时文件名固定为 `forward.<监听地址>.conf`（如 `forward.3128.conf`）；
- nginx 官方不建议将 nginx 作为正向代理使用，默认也不支持 HTTPS 的 CONNECT 转发；启用 CONNECT 前必须确认已编译 `ngx_http_proxy_connect_module` 等模块。

客户端把 HTTP 代理指向该监听地址即可，例如：

```bash
curl -x http://192.168.1.10:3128 http://example.com/
```

<a id="tcp"></a>
### 四层代理（TCP/UDP）

- 目标必须选择「TCP/UDP」类型的负载均衡（Stream 上游）；支持 IP 访问控制、PROXY protocol 和 Server 级参数；
- **每个监听绑定独立选择 TCP / UDP**，可混排多个端口与协议；旧的 UDP 数据按 `proxy_type=2` 自动推导；
- Windows 版 nginx 不支持 UDP：UDP 选项禁用，保存接口也会拒绝含 UDP 的配置；
- UDP 不支持 PROXY protocol：只要存在 UDP 监听，开启 PROXY protocol 保存会被拒绝；
- 名称 / 备注会作为注释写入 stream server 配置；IP 访问控制生成 `allow` / `deny` 指令（依赖 nginx 编译 stream access 模块）；
- 支持端口占用检测（仅检测四层代理监听端口）；
- 日志在编辑弹窗「日志」中配置，默认参考：访问日志 `logs/<监听端口>_tcp_access.log nginxwebui_stream buffer=32k flush=5s`、错误日志 `logs/<监听端口>_tcp_error.log warn`（UDP 使用 `_udp`）；文件名按监听端口和协议区分，不写全局 Stream 日志，日志页会自动列出这些文件；
- 日志格式使用 `log_format nginxwebui_stream`，默认由后端自动定义；可在「全局参数 → Stream → 建议配置」中应用 `log_format` 后统一修改字段与表达式（已定义同名格式时不再重复生成）；
- 切换监听端口 / 协议时默认日志文件名会自动跟随；清空保存恢复默认；访问日志可填 `off`；多个监听端口时取首个端口作为文件名前缀；在 Server 级参数中手动添加 `access_log` / `error_log` 时以参数表为准（弹窗内会提示覆盖）；
- 监听支持「端口复用 reuseport」开关：新建代理默认开启，旧数据未保存该字段时保持关闭；多 worker 时建议开启，UDP 尤其需要；Windows 等不支持平台自动忽略；
- 新建四层代理不再预填 Server 级参数；未填写的超时、缓冲、`tcp_nodelay` 等继承「全局参数 → Stream」（未设置时按 nginx 默认值）；
- UDP 常用参数：`proxy_timeout`（会话空闲超时，建议按业务调短，如 10s–60s）、`proxy_buffer_size`（单报文最大接收缓冲，默认 16k，大报文按需调大）、`proxy_responses`（期望的响应报文数，弹窗里的「响应报文数」会写入该项）；
- `proxy_connect_timeout` 与 `tcp_nodelay` 对 UDP 不生效（UDP 无握手；`TCP_NODELAY` 只作用于 TCP）；切回纯 TCP 后「响应报文数」输入项会隐藏，如不再需要 `proxy_responses`，请在 Server 级参数中手动删除。

<a id="upstream"></a>
### 负载均衡

- 支持 HTTP 与四层（TCP/UDP）两种上游组类型；添加节点并配置地址、端口、权重、失败等待、最大失败次数、最大连接数、备用 / 停用状态与自定义参数；
- 弹窗内可展开节点行内编辑、拖动调整节点顺序（节点顺序即生成配置中 `server` 行的顺序）、整组启用 / 停用；
- 至少需要保留一个启用且非备用（`backup`）的节点；未启用节点不会写入生成配置；
- 列表以摘要形式展示节点与参数，支持克隆、编辑、删除、整组启停；勾选多条后可用「删除所选」批量删除上游组及其节点（逐条执行并汇总成功 / 失败明细）；
- 列表中类型标签按 HTTP / 四层分色；节点地址与参数使用中性灰底纹，「备用」状态以琥珀色提示，不抢主操作视觉。

<a id="params"></a>
### 全局参数与建议配置

全局参数页切换基础 / HTTP / Stream 参数；首次启动为空，不默认预填；可在页面「建议配置」或手动添加。支持：

- 建议配置平铺展示、不按类别拆分：
  - 基础参数：worker 进程、文件句柄、优雅退出与 events 连接数；
  - HTTP 参数：以当前 HTTP 参数表为模板，排除 `map`、`include`、`server_names_hash_bucket_size` 与 `limit_req_*` 后的常用项（日志、上传、超时、Gzip 等）；
  - Stream 参数：`log_format`（TCP/UDP 统一日志格式 `nginxwebui_stream`）、连接超时、代理缓冲、`tcp_nodelay`、日志文件缓存等（不写全局 `access_log`，访问/错误日志由每个代理单独生成）；
- 建议项可逐行修改、增删或取消勾选后合并应用：同名单值指令更新原值，`add_header` 追加，已存在相同值的行自动跳过；
- 支持 `map` 等配置块、按 nginx.conf 导入、参数模板复用、按指令 / 值搜索、拖动排序、启用 / 停用、分页；
- 参数表底部提供「添加参数」「添加原始参数」与更多（模板 / 导入配置）菜单；原始参数以 `原始配置` 胶囊标识。
- **配置预览**：工具栏「建议配置」旁的「预览」按钮，会按当前页类型生成并展示**当前已启用参数**的 nginx 配置片段（基础参数为 nginx.conf 顶层指令，HTTP / Stream 参数包裹在对应 `http { }` / `stream { }` 块中，包含 `原始配置` 块）；不包含站点、代理、负载均衡与自动生成项，支持一键复制，浅色 / 深色主题均可查看。

<a id="access"></a>
### IP 名单与访问控制

名单页维护可复用的 IP / CIDR 集合，一行一个地址，保存时做 IPv4 / IPv6 / CIDR 校验并去重：

- 新增 / 编辑名单时选择 **HTTP 全局**、**Stream 全局** 的应用方式（不使用 / 黑名单 / 白名单），保存后自动写入全局访问控制；
- 反向代理、正向代理、四层代理的编辑弹窗用「IP 访问控制」开关启用，默认关闭；开启后选择访问模式与对应名单；
- 同一份名单 + 同一访问模式在 `conf.d` 中只生成一份 `acl.*.conf`，多个引用它的 server 共用；旧版按 server 生成的多份 `deny_*.conf` 在下次上线时清理；
- 列表「应用区域」列显示名单当前被哪些 HTTP / Stream 全局、反向代理、正向代理或四层代理使用；区域类型以彩色胶囊区分；
- 模式为黑名单时生成 `deny ...; allow all;`，白名单时生成 `allow ...; deny all;`；同时使用白名单和黑名单时先生效白名单再拒绝黑名单；引用中的名单不能删除。

注意：

- nginx 看到的是 TCP 连接来源 IP；如果前面还有 CDN、负载均衡或反向代理，需要先配置 `real_ip` / `set_real_ip_from`，否则名单匹配到的是代理 IP；
- `stream` 的 `allow/deny` 依赖 nginx 编译 stream access 模块，保存后先执行「校验」确认 `nginx -t` 通过。

<a id="www"></a>
### 静态站点

- 维护静态站点目录、备注；上传站点包 zip 时做路径穿越、符号链接与大小检查，只允许清理受管理的目录；
- 站点列表显示站点包状态（已上传 / 未上传 / 已清空）与「历史路径」提示；支持目录预览、站点包上传与备份恢复（最多保留最近 10 份备份）；
- 静态根目录与日志等路径可配置为宿主机直连模式下的宿主路径；上传的站点与目录会转换为宿主机可见路径，生成配置时直接写入 `root` / `alias`。

<a id="conf"></a>
### 配置上线

配置上线页按「生成 / 读取 → 校验 → 上线并重载」执行：

1. 填写并自动探测 nginx 安装目录（Docker 宿主机直连模式填写宿主机路径，同样使用「自动检测」识别可执行文件与 nginx.conf）；
2. 选择「生成配置」或「磁盘文件」；生成配置可按域名拆分为 `conf.d/<域名>.conf`；
3. 先点击「校验」，校验通过后「上线并重载」才可用；配置内容或 nginx 路径变化后，上次校验结果自动失效，需要重新校验；
4. 只读预览下可切换到「临时编辑」手动修改当前 `nginx.conf` 与 `conf.d`；临时编辑上线后仅临时生效，下次从其它配置页保存时会按数据库重新生成并覆盖；
5. 校验 / 上线前会先检查生成配置里引用的 `ssl_certificate` / `ssl_certificate_key` 文件是否存在且可读；发现证书文件缺失会直接给出具体路径并停止校验 / 上线，不必等 `nginx -t` 报错；
6. 保存前自动备份；支持文件切换与 `Ctrl+S` 快捷保存；输出区展示校验 / 重载结果。

<a id="backup"></a>
### 备份恢复

备份分两类，互不混用：

- **线上配置**：每次「上线并重载」前自动读取当前 nginxPath 指向的 `nginx.conf` 和同级 `conf.d`，保存为文件备份；恢复只覆盖线上文件，不修改数据库，恢复前会先备份当前文件；
- **数据库配置**：手动备份或导入整库配置（反向代理、正向代理、负载均衡、全局参数、模板、证书等）；恢复只替换数据库配置，不自动写 nginx。

数据库恢复完成后需要到「配置上线」重新上线并重载。两类备份默认都保留最近 30 份，不提供内容 diff 或字段级对比。

<a id="cert"></a>
### 证书

- Linux 下通过 acme.sh 申请、续签与定时自动续签；
- 支持上传 PEM / KEY；
- 支持直接引用服务器上已有的证书路径；
- 证书列表显示类型（上传证书 / 指定路径 / DNS 验证 / 自动签发）、到期时间与「自动续签」绿色胶囊；编辑弹窗内展示证书有效期胶囊（剩余天数）；
- 证书到期时间会在概览页汇总与告警。
- **证书文件健康检查**：列表会校验证书与私钥文件是否真实存在且为同一套；文件被移除或损坏时，到期时间列改为红色「证书文件缺失 / 证书文件无效」胶囊（悬停可查看具体原因），不再显示正常到期状态；
- 代理编辑弹窗的证书选择器会自动禁用文件缺失 / 无效的证书；若当前代理已引用失效证书，会显示红色状态胶囊并在保存时拦截。后端保存接口与证书列表使用同一套健康检查，无法绕过界面继续引用失效证书。
- 批量导入大量代理后，可在反向代理列表勾选记录并使用「批量设置证书」，从可用证书中一次性替换多条代理的证书引用。

<a id="logs"></a>
### 日志与概览

日志默认读取 nginx 安装目录下 `logs/` 中的文件；四层独立日志（如 `13306_tcp_access.log`）、正向代理日志（如 `3128_proxy_access.log`）与全局 HTTP 日志都会自动列出。日志目录可在页面底部编辑，也可恢复默认目录。支持：

- **实时日志**：按游标增量读取，自动处理日志轮转与截断；可暂停、清空、下载；
- **历史查询**：选择文件后查询，支持日期 / 时间范围；日期范围会跨轮转文件读取（`.1`、`.2.gz`、按日期归档等），结果带「来源」列并在底部提示跨 N 个轮转文件；
- 关键词 / 正则筛选（默认正则）、仅看错误、自动换行、行号显示；

原「监控」菜单与页面已更名为「概览」，访问地址仍为 `#/monitor`，既有书签不受影响。

- **资产统计**：在概览页顶部按卡片汇总系统已接入的资产：反向代理、正向代理、四层代理（TCP / UDP）、负载均衡（HTTP / 四层数量与上游节点数）、静态站点、证书（含自动续签数）、参数模板与访问控制名单（IP 名单 / 用户名单）；代理与负载均衡同时显示已启用数量，点击卡片可直达对应模块，配置保存后数量即时更新；
- **运行状态**：CPU、内存、磁盘、证书剩余天数与到期分布、nginx 状态与告警列表；资产卡片与图表均随浅色 / 深色主题适配，窄屏自动切换为两列 / 单列。

<a id="account"></a>
### 账号与操作记录

- 登录验证码；单一 `admin` 超级管理员；首次启动且管理员表为空时引导创建；
- 修改密码需验证旧密码；系统不提供多账号与角色管理；
- 操作记录仅超级管理员可见，记录登录与状态变更操作（账号、模块、操作、结果、IP、耗时），默认保留 30 天；
- 会话过期（任意接口 401）统一跳转登录页并带回跳地址。

<a id="mysql"></a>
## 使用远程 MySQL

不配置数据库相关参数时仍使用本地 SQLite。要改用远程 MySQL，先在数据库服务器上创建库和账号（建议 utf8mb4）：

```sql
CREATE DATABASE nginxwebui DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
CREATE USER 'nginxwebui'@'%' IDENTIFIED BY '请替换为强密码';
GRANT ALL PRIVILEGES ON nginxwebui.* TO 'nginxwebui'@'%';
FLUSH PRIVILEGES;
```

> 账号至少需要目标库的 `SELECT / INSERT / UPDATE / DELETE / CREATE / ALTER / INDEX` 权限；表由系统首次启动时自动创建。

### 方式一：分项参数

```powershell
python run.py `
  --project.home=./data `
  --project.database.host=10.0.0.10 `
  --project.database.port=3306 `
  --project.database.name=nginxwebui `
  --project.database.username=nginxwebui `
  --project.database.password=请替换为强密码
```

Linux / macOS 用 `\` 换行。密码会出现在进程命令行里，生产环境建议改用环境变量：

```powershell
$env:NGINXWEBUI_DB_HOST='10.0.0.10'
$env:NGINXWEBUI_DB_NAME='nginxwebui'
$env:NGINXWEBUI_DB_USER='nginxwebui'
$env:NGINXWEBUI_DB_PASSWORD='请替换为强密码'
python run.py --project.home=./data
```

### 方式二：完整 URL

`--project.database.url` 优先级最高，适合已经有连接串的场景：

```powershell
python run.py --project.database.url="mysql+pymysql://nginxwebui:密码@10.0.0.10:3306/nginxwebui?charset=utf8mb4"
```

也可以设置 `NGINXWEBUI_DB_URL`。如果写成 `mysql://...`，程序会自动改用 `mysql+pymysql` 驱动；密码里的 `@ : / ?` 等字符需要做 URL 编码，嫌麻烦时用方式一或环境变量。

### 可选：SSL 与连接池

```text
--project.database.ssl=true
--project.database.ssl-ca=/etc/mysql/ca.pem
--project.database.ssl-cert=/etc/mysql/client-cert.pem
--project.database.ssl-key=/etc/mysql/client-key.pem
--project.database.ssl-verify-cert=true
--project.database.ssl-verify-identity=false
--project.database.connect-timeout=10
--project.database.read-timeout=60
--project.database.write-timeout=60
--project.database.pool-size=10
--project.database.max-overflow=20
--project.database.pool-recycle=3600
```

只要求加密、不校验证书时，设置 `--project.database.ssl=true`、`--project.database.ssl-verify-cert=false` 即可；使用自签证书时把 CA 文件通过 `--project.database.ssl-ca` 传进来。

对应环境变量为 `NGINXWEBUI_DB_SSL`、`NGINXWEBUI_DB_SSL_CA`、`NGINXWEBUI_DB_SSL_CERT`、`NGINXWEBUI_DB_SSL_KEY`、`NGINXWEBUI_DB_SSL_VERIFY_CERT`、`NGINXWEBUI_DB_SSL_VERIFY_IDENTITY`、`NGINXWEBUI_DB_CONNECT_TIMEOUT`、`NGINXWEBUI_DB_READ_TIMEOUT`、`NGINXWEBUI_DB_WRITE_TIMEOUT`、`NGINXWEBUI_DB_POOL_SIZE`、`NGINXWEBUI_DB_MAX_OVERFLOW`、`NGINXWEBUI_DB_POOL_TIMEOUT`、`NGINXWEBUI_DB_POOL_RECYCLE`。

连接池已开启 `pool_pre_ping`，远程 MySQL 空闲断连后会自动重连；`pool_recycle` 默认 1 小时，避免被 MySQL `wait_timeout` 断开。

### 从 SQLite 切换

MySQL 库为空时首次启动会自动建表；全局参数不再默认预填，可在页面用「建议配置」或手动添加。管理员按首次启动流程创建（或启动时用 `--init.admin` / `--init.pass` 预置）。

已有 SQLite 数据可以整体迁移（保留主键、时间戳和关联关系）：

```powershell
$env:NGINXWEBUI_DB_URL='mysql+pymysql://nginxwebui:密码@10.0.0.10:3306/nginxwebui?charset=utf8mb4'

# 先预览要写入的行数，不修改目标库
python -m app.db_migrate --source ./data/sqlite.db --dry-run

# 确认后清空目标库并导入
python -m app.db_migrate --source ./data/sqlite.db --truncate
```

迁移前建议备份 `data/sqlite.db` 和目标库；目标已有数据时脚本会拒绝，必须显式加 `--truncate`。如果只想迁移部分配置，也可以使用「备份恢复」页的数据库备份 JSON 方式；该方式不包含管理员、系统设置、备份记录和操作日志。

> 注意：MySQL 下备份表的 `content` / `data` 等大字段使用 `LONGTEXT`，避免 nginx 配置超过 `TEXT` 的 64KB 上限。如果使用已经存在的 MySQL 库且这些列还是 `TEXT`，请先手动改为 `LONGTEXT`。

<a id="data"></a>
## 数据目录

默认 `./data/`：

```text
data/
├── sqlite.db       # SQLite 数据库（仅 SQLite 模式；MySQL 模式不生成）
├── nginx.conf      # 生成或接管的主配置
├── conf.d/         # 按域名拆分的子配置
├── cert/           # SSL 证书
├── .acme.sh/       # acme.sh 运行时
├── www/            # 静态站点
├── log/            # 应用日志
└── temp/           # 校验临时文件
```

数据库默认使用 SQLite；如需远程 MySQL，按上面的「使用远程 MySQL」配置即可。数据文件（`nginx.conf`、证书、静态站点、日志）仍保存在 `--project.home` 指定的本地目录。

<a id="frontend"></a>
## 前端开发

修改前端源码时才需要 Node.js：

```bash
npm install
npm run dev        # 开发服务器，代理到 127.0.0.1:8080
npm run dev:mock   # 使用内置假数据，不依赖后端
npm run build      # 构建到 app/static/ui/
npm run typecheck  # vue-tsc
npm run verify     # typecheck + 生产构建
```

- 开发服务器默认代理到 `127.0.0.1:8080`；可用 `VITE_BACKEND=http://127.0.0.1:<port>` 指向其他后端；
- 构建完成后直接刷新 <http://localhost:8080/ui/>，不需要重启后端；
- 前端改动请先在本地预览确认，再执行 `npm run verify` 更新正式产物（构建产物 `app/static/ui/` 随仓库跟踪）。

<a id="test"></a>
## 测试与开发约定

```bash
# 后端：当前 303 个用例
python -m pytest tests -p no:cacheprovider --basetemp=.tmp/pytest-run -q

npm run typecheck            # 前端类型检查
npm run verify               # typecheck + 生产构建
```

后端测试覆盖：金样本配置逐字比对、监听绑定解析与按端口配置、逐绑定 UDP 生成、全局参数不预填、建议配置合并、全局参数配置片段预览、管理员初始化、配置预览、参数导入、带引号的 map / server 导入、备份恢复、证书文件健康检查与上线证书预检、反向代理批量设置证书及跳过/拦截规则、宿主机直连模式路径自动检测与进程控制、宿主机旧版 ps 兼容探测与自定义路径启动、宿主机证书与静态站点路径映射及迁移、日志与轮转日期筛选、概览资产统计、正向代理生成与增删改查、四层代理等。

开发约定（详见 [AGENTS.md](AGENTS.md)）：

- 一次性脚本、验证数据、截图、导出文件统一放在 `.tmp/`（已在 `.gitignore` 中忽略），用完自行清理；
- pytest 统一带 `--basetemp`，避免在根目录生成 `pytest-of-*`；
- 前端改动先隔离预览并确认，再写入正式构建产物。

<a id="deploy"></a>
## 生产部署

### Docker 部署（高权限直连宿主机 nginx）

镜像只运行 nginxWebUI 控制台，**不安装 nginx**；compose 以高权限直连宿主机，路径设置与普通模式一致（填写宿主机 nginx 安装目录后使用「自动检测」），进程状态、校验、上线与启停直接作用于宿主机。**不需要通过环境变量注入宿主机 nginx 目录/路径参数**。

```bash
docker compose up -d --build
```

打开 `http://<宿主机>:8080/ui/`（`network_mode: host`，端口直接监听在宿主机；与宿主 nginx 冲突时改 `.env` 中的 `NGINXWEBUI_PORT`）。首次启动且未预置管理员时，会按页面引导创建 admin。

工作机制：

- compose 开启 `pid: host`、`network_mode: host`、`privileged: true`，并把宿主机根文件系统挂载到 `/host`；镜像内提供 `nsenter`（util-linux）；
- 宿主机 nginx 路径**不再自动发现或自动回填**：请在「配置上线 → 路径设置」中填写宿主机 nginx 安装目录（或直接填写完整路径），再点「自动检测」识别可执行文件与 `nginx.conf`，保存后生效；填写的必须是**宿主机路径**（不是容器内 `/host/...` 路径）；
- 宿主机 nginx 进程信息（master PID、worker 数、版本、运行状态）仍由宿主机命名空间中的 `ps` 与 nginx 进程信息发现，用于状态展示、重载与启停；路径校验与 `nginx -t` 使用路径设置中保存的宿主机可执行文件与配置；
- 校验、上线并重载、启停、状态检测均直接作用于宿主机进程：校验在宿主机 `/tmp/nginxwebui-check-*` 写入待校验配置与 conf.d 后调用宿主机 `nginx -t` 并清理；上线并重载会写入宿主机 `nginx.conf` 与 `conf.d`（写入前备份到数据目录）再向宿主机 master 发送 `SIGHUP`；启动 / 停止优先调用 `systemctl start/stop nginx` 或 `service nginx start/stop`，失败时回退为直接执行发现到的 nginx / 发送 `SIGTERM`；运行状态与资源信息通过宿主机 `ps`、nginx 版本与进程信息展示；
- 证书与静态站点路径自动适配宿主机：上传或签发的证书、上传的静态站点保存在容器数据目录，控制台通过 `/proc/self/mountinfo` 识别数据卷在宿主机上的挂载源，把宿主机可见路径写入证书记录、静态站点目录、反向代理引用（`ssl_certificate` 与 `root` / `alias`）与生成的 nginx 配置；升级后首次启动会把历史 `/app/data/...` 与 `/host/...` 路径引用自动迁移为宿主机路径。若自动识别不到挂载源，可在 `.env` 中设置 `NGINXWEBUI_HOST_DATA_DIR` 为宿主机数据目录；
- 「磁盘文件」直接读取宿主机当前 `nginx.conf` 与同目录 `conf.d`；「生成配置」按数据库生成后可「校验 → 上线并重载」；
- 宿主机有多套 nginx 或特殊布局时，请在路径设置中手动填写宿主机路径；若自动检测未找到可执行文件或 `nginx.conf`，请对照宿主机实际安装位置补全后保存；若 nginx 实际运行在另一个容器内（宿主机上没有对应可执行文件），请将 nginx 运行在宿主机或提供宿主机可用的 nginx 路径。

**安全警告（务必阅读）**

- `privileged: true` + `/:/host` + `pid: host` + `network_mode: host` 等同于把宿主机 root 权限交给该容器；仅可在受信任宿主机使用。不要把 8080 管理端口暴露到公网，建议限制来源或放在 HTTPS 认证之后；
- 面向 Linux 宿主机；Docker Desktop 的“宿主机”通常是 Linux VM，不能直接管理 Windows / macOS 本机上的 nginx；宿主机需已安装 nginx（systemd 服务或可执行文件）；
- 宿主机使用自定义服务名（如 openresty）或特殊启动参数时，启动优先走 `systemctl start nginx`，失败后会回退直接执行发现的 nginx；如需严格跟随宿主服务管理，请改用 Linux 手动 / systemd 部署；
- 上传或签发的证书、通过「静态站点」上传的站点包会自动转换为宿主机可见的数据目录路径，反向代理的静态目录与生成配置会同步使用宿主机路径；日志等其它路径请在日志页或站点配置中填写宿主机可访问路径；日志页优先读取根据 nginx 路径配置推导的 `logs/`，其他宿主日志可在日志页手工登记宿主机路径；
- 重载依赖向宿主机 master PID 发送 `SIGHUP`，停止 / 启动在系统服务不可用时也会回退为直接信号 / 命令；若宿主机 `ps` 无法识别 master 进程，请检查容器权限或改用非容器部署。

数据与配置：

- **数据目录与备份**：compose 把 `${NGINXWEBUI_DATA_DIR:-./data}` 映射到容器 `/app/data`；SQLite、证书、静态站点、`.acme.sh`、应用内备份都在这里，直接备份宿主机 `./data` 即可（`docker compose down` 不会删除它）；
- **预置管理员（可选）**：复制 `.env.example` 为 `.env` 并填写 `NGINXWEBUI_INIT_PASS`，或启动时临时传入：

  ```bash
  NGINXWEBUI_INIT_PASS='ChangeMe123456' docker compose up -d
  ```

- **构建源**：默认使用 `docker.m.daocloud.io/library/python:3.12-slim-trixie`、Debian apt `mirrors.aliyun.com`、PyPI `https://repo.huaweicloud.com/repository/pypi/simple/`；如不可用或速度慢，可在 `.env` 中替换（如腾讯云 `https://mirrors.cloud.tencent.com/pypi/simple/`、清华 `https://pypi.tuna.tsinghua.edu.cn/simple/`、官方 `https://pypi.org/simple/`；`BASE_IMAGE` 需保持为 Debian 系、带 Python 3.12 的镜像）：

  ```dotenv
  BASE_IMAGE=docker.1ms.run/library/python:3.12-slim-trixie
  APT_MIRROR=mirrors.tuna.tsinghua.edu.cn
  PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple/
  ```

  如果本地 `.env` 已显式指定旧的阿里云 PyPI 地址，请同步修改或删除该行。也可以直接 `docker build --build-arg BASE_IMAGE=... --build-arg APT_MIRROR=... --build-arg PIP_INDEX_URL=... -t nginxwebui:console .`；
- **前端**：镜像直接使用仓库里已经构建好的 `app/static/ui`，构建时不执行 npm；修改前端后先在宿主机运行 `npm run build`，再重新构建镜像；
- **远程 MySQL**：取消 `docker-compose.yml` 中 `NGINXWEBUI_DB_*` 的注释并填写，或写入 `.env`；SQLite 模式的数据同样保存在数据目录；
- **健康检查与日志**：`curl http://127.0.0.1:8080/adminPage/about/health`；`docker compose logs -f`。镜像内已配置 HEALTHCHECK。

### Linux 手动部署（systemd）

控制台本身可以直接启动，**不依赖 nginx**；nginx 是被管理的目标，其路径在控制台启动后到「配置上线」里配置。只有执行校验、上线并重载、启停 nginx 时，才需要控制台所在机器能执行该 nginx 命令（常规部署即 nginx 在宿主机本机）。

**1. 准备环境**

本流程不安装 nginx；使用宿主机已有 nginx，或者先不装 nginx 只启动控制台都可以。

```bash
python3 --version   # 需要 3.10+（推荐 3.12）

# 已有 nginx 时可先确认；没有也可以跳过，之后再配
command -v nginx
nginx -t
```

- 控制台需要 Python 3.10+（推荐 3.12）；宿主机没有时单独安装 Python，例如 `sudo apt-get install -y python3 python3-venv`；
- 如果现有 nginx 需要做 TCP/UDP 代理，确认它带 stream 模块（`nginx -V 2>&1 | grep -- --with-stream`）；正向代理 HTTPS/CONNECT 需要现有 nginx 带 `ngx_http_proxy_connect_module`，这些取决于宿主机 nginx；
- MySQL 5.7+ / 8.0 可选；默认使用数据目录里的 SQLite。Node.js 仅改前端时需要，仓库已带构建好的 `app/static/ui`。

**2. 放置代码并安装依赖**

```bash
sudo mkdir -p /opt/nginxWebUI /var/lib/nginxwebui
# 把仓库代码放到 /opt/nginxWebUI（git clone、rsync 或 scp 均可）
cd /opt/nginxWebUI
sudo python3 -m venv .venv
sudo .venv/bin/pip install --no-cache-dir -r requirements.txt
```

数据目录单独放在 `/var/lib/nginxwebui`，便于备份；也可以换成其他目录，同步修改下面的 `--project.home`。

**3. 配置环境变量**

创建 `/etc/nginxwebui.env`（权限 600），只放数据库等运行配置；nginx 路径不在这里配置，启动后在页面里设置：

```bash
sudo install -m 600 /dev/null /etc/nginxwebui.env
```

```dotenv
TZ=Asia/Shanghai

# 远程 MySQL（使用 SQLite 则整段不写）
NGINXWEBUI_DB_HOST=10.0.0.10
NGINXWEBUI_DB_PORT=3306
NGINXWEBUI_DB_NAME=nginxwebui
NGINXWEBUI_DB_USER=nginxwebui
NGINXWEBUI_DB_PASSWORD=请替换为强密码
```

- 数据库在首次启动时自动建表。使用 MySQL 时先创建库和账号（字符集 `utf8mb4`）；已有旧表时注意备份表大字段需为 `LONGTEXT`。

**4. 配置 systemd**

`/etc/systemd/system/nginxwebui.service`：

```ini
[Unit]
Description=nginxWebUI
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/nginxWebUI
EnvironmentFile=/etc/nginxwebui.env
ExecStart=/opt/nginxWebUI/.venv/bin/python /opt/nginxWebUI/run.py --project.home=/var/lib/nginxwebui --server.port=8080
Restart=always

[Install]
WantedBy=multi-user.target
```

- 控制台自身不要求 root；这里用 `User=root` 是为了后续在页面里写 nginx 配置并执行 `nginx -t` / `nginx -s reload`。如果只当纯控制台用，可换成低权限用户；若要执行 nginx，需授予 nginx 配置目录写权限和 nginx 命令执行权限。

**5. 初始化管理员并启动**

可选：首次启动前预置管理员（已有 admin 时会忽略，不会覆盖密码）：

```bash
sudo /opt/nginxWebUI/.venv/bin/python /opt/nginxWebUI/run.py \
  --project.home=/var/lib/nginxwebui --init.admin=admin --init.pass='请替换为强密码'
```

也可以不执行这一步，启动后首次打开页面创建 `admin`。然后：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now nginxwebui
sudo systemctl status nginxwebui
curl http://127.0.0.1:8080/adminPage/about/health
```

打开 `http://<服务器>:8080/ui/`，登录后按需配置 nginx：

1. 进入「配置上线」→ 点击路径设置，填写 / 探测 nginx 安装目录、`nginx.conf`、可执行文件（标准安装可用「自动检测」）；保存后路径会写入数据库，后续可随时修改；
2. 确认宿主机 nginx 正在运行（例如 `sudo systemctl status nginx`；没有 nginx 时可以先不执行这一步，控制台仍可编辑和预览配置）；
3. 点击「校验」，通过后点击「上线并重载」；上线前会自动备份当前 nginx 配置；
4. 部署反向代理 / 正向代理 / 四层等配置后，再次校验并上线重载。

> 如果现有 nginx 是 Debian/Ubuntu 的动态模块版（stream 为动态模块）或使用非默认 worker 用户，可在页面「基础参数」里按现有 nginx 添加 `include /etc/nginx/modules-enabled/*.conf;` / `user` 等参数；这些不是控制台启动前提。

**6. 备份与升级**

- 备份：数据目录 `/var/lib/nginxwebui`（SQLite、证书、静态站点、应用内备份等）+ 宿主机 `/etc/nginx`（nginx 配置）；使用 MySQL 时另备份数据库；
- 升级：备份后替换 `/opt/nginxWebUI` 代码，执行 `.venv/bin/pip install -r requirements.txt`，再 `sudo systemctl restart nginxwebui`；首次启动会自动建表并补齐内置新增列（已有 MySQL 旧表的大字段变更见上文说明）；
- Windows 可用任务计划程序或 NSSM 把 `python run.py ...` 注册为服务，nginx 换成宿主机 Windows 版路径；其余配置方式相同。

### 安全建议

- 不要把 8080 端口直接暴露到公网；
- 正向代理务必配置 IP 名单或 Basic 认证，避免成为公开代理；
- 使用强管理员密码；
- 在前面加一层 HTTPS 反向代理；
- 仅授予执行 nginx 命令所需的最小权限；
- 定期备份 `data/` 目录或使用内置导出功能。

<a id="layout"></a>
## 目录结构

```text
app/
  api/              REST 路由
  services/         业务逻辑（配置、备份、证书、日志、概览等）
  nginx/            nginx 解析器、AST、生成器、导入器
  listen.py         监听绑定解析、旧字段兼容与校验
  static/ui/        构建后的前端产物
  resources/        默认配置、acme / conf 资源
  db_migrate.py     SQLite -> MySQL 数据迁移工具
src/
  views/            页面
  components/       通用组件（ProTable、ParamTable、MenuIcon、MetaChip 等）
  layouts/          布局（顶栏、侧栏、主题切换）
  stores/           Pinia 状态（含 theme）
  api/              前端 API 封装
  styles/           全局样式（dark.scss 为深色主题）
tests/              pytest 测试与金样本 fixtures
docs/               原型演示与设计记录
index.html          前端入口（含主题首屏预置脚本）
run.py              启动入口
requirements.txt    后端依赖
Dockerfile              控制台镜像构建（不安装 nginx；含 nsenter）
docker/entrypoint.sh    管理台容器入口
docker-compose.yml      高权限直连宿主机 nginx + 数据目录/宿主根挂载
```

<a id="forgot-password"></a>
## 忘记密码

SQLite：

```bash
sqlite3 ./data/sqlite.db "delete from admin;"
python run.py --project.home=./data --init.admin=admin --init.pass=新密码
```

MySQL：

```sql
DELETE FROM admin;
```

然后在启动参数里带 `--init.admin` / `--init.pass` 重启服务即可重新创建管理员。

<a id="license"></a>
## 开源协议

[LICENSE](LICENSE)
