"""操作记录：记录管理端的状态变更操作，默认保留 30 天。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..serialize import row_to_json

#: 默认保留天数；超过的旧记录在写入/查询时顺手清理
RETENTION_DAYS = 30

MODULE_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/adminPage/server", "反向代理"),
    ("/adminPage/forward", "正向代理"),
    ("/adminPage/upstream", "负载均衡"),
    ("/adminPage/basic", "基础参数"),
    ("/adminPage/http", "HTTP 参数"),
    ("/adminPage/stream", "TCP/UDP 参数"),
    ("/adminPage/template", "参数模板"),
    ("/adminPage/cert", "证书管理"),
    ("/adminPage/password", "用户名单"),
    ("/adminPage/deny-allow", "IP 名单"),
    ("/adminPage/denyAllow", "IP 名单"),
    ("/adminPage/www", "静态站点"),
    ("/adminPage/conf", "配置上线"),
    ("/adminPage/backup", "备份恢复"),
    ("/adminPage/export", "日志导出"),
    ("/adminPage/admin", "管理员"),
    ("/adminPage/operation", "操作记录"),
    ("/adminPage/login", "登录"),
    ("/adminPage/monitor", "概览"),
    ("/adminPage/log", "日志追踪"),
    ("/api/server", "反向代理"),
    ("/api/forward", "正向代理"),
    ("/api/upstream", "负载均衡"),
    ("/api/basic", "基础参数"),
    ("/api/http", "HTTP 参数"),
    ("/api/stream", "TCP/UDP 参数"),
    ("/api/template", "参数模板"),
    ("/api/cert", "证书管理"),
    ("/api/password", "用户名单"),
    ("/api/deny-allow", "IP 名单"),
    ("/api/denyAllow", "IP 名单"),
    ("/api/www", "静态站点"),
)

#: 只读接口，不写操作记录（轮询接口尤其不能记）
READ_SUFFIXES = (
    "/getPage",
    "/getCode",
    "/getKey",
    "/getAdminCount",
    "/getLastCmd",
    "/getView",
    "/getFile",
    "/getLog",
    "/getConf",
    "/getTree",
    "/whoAmI",
    "/nginxStatus",
    "/health",
    "/detail",
    "/content",
    "/scanDir",
    "/checkPort",
    "/check",
    "/load",
    "/summary",
    "/network",
)


def classify(path: str) -> tuple[str, str]:
    """把请求路径映射成「模块 / 操作」两个中文标签。"""
    module = "其他"
    for prefix, label in MODULE_PREFIXES:
        if path.startswith(prefix):
            module = label
            break

    if path.endswith("/login/loginOut"):
        return module, "退出登录"
    if path.endswith("/login/login"):
        return module, "登录"
    if path.endswith("/login/initAdmin"):
        return module, "初始化管理员"

    # 长后缀放前面，避免 /delAll 命中 /del、/saveCmd 命中 /save
    action_rules = (
        ("/batchCert", "批量设置证书"),
        ("/delAll", "清空"),
        ("/del", "删除"),
        ("/addOver", "保存"),
        ("/applyPreset", "应用建议配置"),
        ("/saveCmd", "保存路径"),
        ("/dataImport", "导入数据"),
        ("/replace", "回滚"),
        ("/runCmd", "执行 nginx 命令"),
        ("/upload", "上传"),
        ("/apply", "申请证书"),
        ("/renew", "续签证书"),
        ("/changePassword", "修改密码"),
        ("/decompose", "切换配置模式"),
        ("/import", "导入"),
        ("/save", "保存"),
        ("/start", "启动 nginx"),
        ("/stop", "停止 nginx"),
        ("/reload", "重载 nginx"),
    )
    for suffix, label in action_rules:
        if path.endswith(suffix):
            return module, label
    return module, "操作"


def should_record(path: str) -> bool:
    """只记录 POST 的状态变更类接口。"""
    if not path.startswith(("/adminPage/", "/api/")):
        return False
    if path.startswith("/adminPage/operation/"):
        return False
    return not path.endswith(READ_SUFFIXES)


def _now() -> datetime:
    return datetime.now()


def _format(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def trim(conn: Connection, *, days: int = RETENTION_DAYS) -> int:
    cutoff = _format(_now() - timedelta(days=max(1, days)))
    result = conn.execute(delete(T.operation_log).where(T.operation_log.c.time < cutoff))
    return int(result.rowcount or 0)


def record(
    db,
    *,
    admin_id: str,
    admin_name: str,
    ip: str,
    path: str,
    status: int,
    success: bool,
    message: str,
    duration_ms: int,
) -> None:
    module, action = classify(path)
    with db.connect() as conn:
        trim(conn)
        dbops.insert_row(
            conn,
            T.operation_log,
            {
                "time": _format(_now()),
                "admin_id": admin_id,
                "admin_name": admin_name,
                "ip": ip,
                "method": "POST",
                "path": path,
                "module": module,
                "action": action,
                "result": "成功" if success else "失败",
                "status": str(status),
                "duration_ms": str(max(0, duration_ms)),
                "message": (message or "")[:300],
            },
        )


def page(conn: Connection, curr: int, limit: int, keywords: str = "") -> dict:
    trim(conn)
    keyword = (keywords or "").strip()
    condition = None
    if keyword:
        like = f"%{keyword}%"
        condition = or_(
            T.operation_log.c.admin_name.like(like),
            T.operation_log.c.module.like(like),
            T.operation_log.c.action.like(like),
            T.operation_log.c.ip.like(like),
            T.operation_log.c.path.like(like),
            T.operation_log.c.result.like(like),
        )

    count_stmt = select(func.count()).select_from(T.operation_log)
    stmt = select(T.operation_log)
    if condition is not None:
        count_stmt = count_stmt.where(condition)
        stmt = stmt.where(condition)

    total = conn.execute(count_stmt).scalar_one()
    stmt = (
        stmt.order_by(T.operation_log.c.time.desc(), T.operation_log.c.id.desc())
        .limit(limit)
        .offset(max(0, curr - 1) * limit)
    )
    records = [
        row_to_json("operation_log", row)
        for row in conn.execute(stmt).mappings()
    ]
    return {"count": total, "curr": curr, "limit": limit, "records": records}
