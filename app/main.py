"""FastAPI 入口：会话登录 + 配置生成 + SPA 静态托管。

接口契约与 Java 版保持一致：
- 请求：``application/x-www-form-urlencoded``（前端统一用这个）
- 响应：``{"success": bool, "status": ..., "msg": ..., "obj": ...}``
- 会话 Cookie 名沿用 ``SOLONID``，兼容旧版 Cookie 与跨节点脚本
"""

from __future__ import annotations

import base64
import logging
import secrets
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from . import capabilities
from . import captcha as captcha_service
from .api import admin as api_admin
from .api import backup as api_backup
from .api import cert as api_cert
from .api import conf as api_conf
from .api import config as api_config
from .api import export as api_export
from .api import forward as api_forward
from .api import log as api_log
from .api import misc as api_misc
from .api import monitor as api_monitor
from .api import operation as api_operation
from .api import server as api_server
from .api import template as api_template
from .api import upstream as api_upstream
from .api import upload as api_upload
from .api.deps import NoPermission, NotLoggedIn
from .api.response import err, ok
from .bootstrap import apply_env_settings, encode_pass, ensure_admin, ensure_defaults
from .config import Settings
from .db import Database
from .middleware import OperationLogMiddleware
from .repo import Repo
from .services import cert as cert_service
from .services import settings as settings_service
from .services import admin as admin_service
from .services import host_env
from .services import host_paths
from .services import monitor as monitor_service
from .services import www as www_service
from .services.conf import ensure_nginx_files
from . import tables as T

# 与 Java 版 messages.properties 对齐
MSG_CAPTCHA = "验证码不正确"
MSG_LOGIN = "用户名密码错误"

logger = logging.getLogger("nginxwebui")
MSG_TOO_LONG = "参数过长"
MSG_NOT_LOGIN = "请先登录"


def _decode_twice(value: str) -> str:
    """前端对用户名/密码/验证码做了两次 Base64（兼容 Java 版）。"""
    if not value:
        return value
    try:
        return base64.b64decode(base64.b64decode(value)).decode("utf-8")
    except Exception:
        return value


def _admin_public(row: dict) -> dict:
    """只暴露前端需要的字段，避免把 pass / token 发到浏览器。"""
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "descr": row.get("descr") or "",
        "type": int(row.get("type") or 0),
    }


def create_app(settings: Settings | None = None, *, init_admin: str | None = None, init_pass: str | None = None) -> FastAPI:
    settings = settings or Settings.load()
    settings.ensure_dirs()
    db = Database.from_settings(settings)
    logger.info("数据库: %s", db.label)
    db.init_schema()
    with db.connect() as conn:
        ensure_defaults(conn)
        apply_env_settings(conn)
        admin_state = ensure_admin(conn, init_admin, init_pass)
        removed = admin_service.ensure_only_admin(conn)
        nginx_path = str(settings_service.get(conn, "nginxPath") or "")
        migrated = host_paths.migrate_container_paths(conn, settings)
        www_service.normalize_dirs(conn, settings)

    if removed:
        logger.warning("已删除 %s 个历史管理员账号，系统只保留 admin", removed)
    if host_env.enabled(settings):
        if not host_env.host_data_dir(settings):
            logger.warning(
                "宿主机直连模式未识别到数据目录的宿主机挂载源；上传证书与静态站点将保留容器路径，"
                "如宿主机 nginx 需要读取，请设置 NGINXWEBUI_HOST_DATA_DIR 为宿主机数据目录"
            )
        elif migrated:
            logger.info("已将 %s 条历史容器路径记录迁移为宿主机可见路径", migrated)

    if admin_state == "created":
        logger.info("已创建初始管理员 %s", init_admin)
    elif admin_state == "exists":
        logger.warning(
            "管理员已存在，忽略 --init.admin/--init.pass（不会覆盖已有账号或数据）；"
            "忘记密码请清空 admin 表后重新初始化"
        )
    ensure_nginx_files(settings, nginx_path)
    cert_service.ensure_acme(settings)

    def _auto_renew_worker(stop: threading.Event) -> None:
        # 启动 1 分钟后首巡，之后每小时巡检一次开启自动续签且临近到期的证书
        if stop.wait(60):
            return
        while not stop.wait(3600):
            try:
                with db.connect() as conn:
                    results = cert_service.auto_renew_tick(conn, settings)
                for domain, ok, message in results:
                    if ok:
                        logger.info("自动续签成功：%s", domain)
                    else:
                        logger.warning("自动续签失败：%s：%s", domain, message)
            except Exception:  # noqa: BLE001
                logger.exception("自动续签巡检异常")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop = threading.Event()
        worker = threading.Thread(target=_auto_renew_worker, args=(stop,), daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            db.close()

    app = FastAPI(title="nginxWebUI", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.monitor_cache = monitor_service.MonitorCache(ttl=30)
    # 先加操作记录、再加 Session：Session 在外层，记录中间件才能读到登录账号
    app.add_middleware(OperationLogMiddleware, db=db)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie="SOLONID",
        max_age=7200,
        same_site="lax",
    )

    @app.exception_handler(NotLoggedIn)
    def _not_logged_in(_request: Request, _exc: NotLoggedIn) -> JSONResponse:
        return err(MSG_NOT_LOGIN, "401")

    @app.exception_handler(NoPermission)
    def _no_permission(_request: Request, _exc: NoPermission) -> JSONResponse:
        return err("需要超级管理员权限", "403")

    app.include_router(api_server.router)
    app.include_router(api_forward.router)
    app.include_router(api_upstream.router)
    app.include_router(api_config.router)
    app.include_router(api_template.router)
    app.include_router(api_misc.router)
    app.include_router(api_admin.router)
    app.include_router(api_operation.router)
    app.include_router(api_upload.router)
    app.include_router(api_conf.router)
    app.include_router(api_backup.router)
    app.include_router(api_log.router)
    app.include_router(api_monitor.router)
    app.include_router(api_cert.router)
    app.include_router(api_export.router)

    # ---------------------------------------------------------------- 静态前端
    if settings.static_ui.is_dir():
        app.mount("/ui", StaticFiles(directory=str(settings.static_ui), html=True), name="ui")

    static_root = settings.static_root

    @app.get("/favicon.ico")
    def favicon() -> Response:
        path = static_root / "favicon.ico"
        if not path.is_file():
            return Response(status_code=404)
        return FileResponse(path, media_type="image/x-icon")

    @app.get("/robots.txt")
    def robots() -> Response:
        path = static_root / "robots.txt"
        if not path.is_file():
            return Response(status_code=404)
        return FileResponse(path, media_type="text/plain")

    @app.get("/")
    def root() -> RedirectResponse:
        return RedirectResponse("/ui/index.html")

    @app.get("/ui")
    def ui_redirect() -> RedirectResponse:
        return RedirectResponse("/ui/index.html")

    @app.get("/adminPage")
    @app.get("/adminPage/")
    def admin_root() -> RedirectResponse:
        return RedirectResponse("/ui/index.html#/server")

    # ---------------------------------------------------------------- 登录
    @app.get("/adminPage/login/getCode")
    def get_code(request: Request, t: str = "") -> Response:
        settings = request.app.state.settings
        code = settings.test_captcha or captcha_service.new_code()
        # 用前端传来的随机 id 关联验证码，避免多标签页 / 并发刷新互相覆盖
        captcha_id = (t or "").strip()[:80] or secrets.token_urlsafe(12)
        captcha_service.remember(captcha_id, code)
        # 兼容旧前端：仍同步写一份 session
        request.session["captcha"] = code.lower()
        return Response(
            captcha_service.render(code),
            media_type="image/png",
            headers={
                "Pragma": "no-cache",
                "Cache-Control": "no-store, no-cache, must-revalidate",
                "Expires": "0",
                "X-Captcha-Id": captcha_id,
            },
        )

    @app.post("/adminPage/login/login")
    def login(
        request: Request,
        name: str = Form(""),
        password: str = Form("", alias="pass"),
        code: str = Form(""),
        captcha_id: str = Form("", alias="captchaId"),
    ) -> JSONResponse:
        if max(len(name), len(password), len(code), len(captcha_id)) > 1000:
            return err(MSG_TOO_LONG)

        name = _decode_twice(name)
        password = _decode_twice(password)
        code = _decode_twice(code)

        # 单管理员模式：系统只允许 admin 登录
        if name.strip() != "admin":
            return err(MSG_LOGIN)

        session_code = request.session.pop("captcha", None)
        # 新前端带 captchaId：只认这个 id，避免退回到 session 里别的标签页的验证码；
        # 旧前端不带 id 时仍用 session 兜底。
        expected = captcha_service.consume(captcha_id) if captcha_id else session_code
        if not request.app.state.settings.test_mode:
            if not expected or code.strip().lower() != str(expected).lower():
                return err(MSG_CAPTCHA)

        with db.connect() as conn:
            admin = Repo(conn).first(T.admin, T.admin.c.name == name)

        if admin is None or admin.get("pass") != encode_pass(password):
            return err(MSG_LOGIN)

        request.session["isLogin"] = True
        request.session["admin"] = _admin_public(admin)
        return ok(_admin_public(admin))

    @app.post("/adminPage/login/autoLogin")
    def auto_login(request: Request, auto_key: str = Form("", alias="autoKey")) -> JSONResponse:
        with db.connect() as conn:
            admin = Repo(conn).first(T.admin, T.admin.c.auto_key == auto_key) if auto_key else None

        if admin is None or str(admin.get("name")) != "admin":
            return err(MSG_LOGIN)

        request.session["isLogin"] = True
        request.session["admin"] = _admin_public(admin)
        return ok(_admin_public(admin))

    @app.post("/adminPage/login/whoAmI")
    @app.get("/adminPage/login/whoAmI")
    def who_am_i(request: Request) -> JSONResponse:
        admin = request.session.get("admin")
        if not admin:
            return err(MSG_NOT_LOGIN, "401")
        return ok(admin)

    @app.post("/adminPage/login/loginOut")
    def login_out(request: Request) -> JSONResponse:
        request.session.clear()
        return ok()

    @app.post("/adminPage/login/getAdminCount")
    def get_admin_count() -> JSONResponse:
        from sqlalchemy import func, select

        with db.connect() as conn:
            count = conn.execute(
                select(func.count()).select_from(T.admin).where(T.admin.c.name == "admin")
            ).scalar_one()
        return ok(count)

    @app.post("/adminPage/login/addAdmin")
    def add_admin(request: Request, name: str = Form(""), password: str = Form("", alias="pass")) -> JSONResponse:
        """首次启动初始化唯一 admin；已有 admin 时拒绝。"""
        from sqlalchemy import func, select

        from . import dbops

        name = name.strip()
        if name != "admin":
            return err("系统只支持 admin 一个管理员")

        with db.connect() as conn:
            count = conn.execute(
                select(func.count()).select_from(T.admin).where(T.admin.c.name == "admin")
            ).scalar_one()
            if count > 0:
                return err("admin 已初始化, 不能再初始化")

            if not (
                password
                and any(char.isupper() for char in password)
                and any(char.islower() for char in password)
                and any(char.isdigit() for char in password)
                and 8 <= len(password) <= 100
            ):
                return err("密码至少8位，包含大小写字母和数字")

            dbops.insert_row(
                conn,
                T.admin,
                {"name": "admin", "pass": encode_pass(password), "auth": "false", "api": "false", "type": "0"},
            )
            # 空库初始化时清理历史遗留的其它账号（正常不会有）
            admin_service.ensure_only_admin(conn)
            admin = Repo(conn).first(T.admin, T.admin.c.name == "admin")

        if admin is None:
            return err("创建管理员失败")
        request.session["isLogin"] = True
        request.session["admin"] = _admin_public(admin)
        return ok(_admin_public(admin))

    @app.post("/adminPage/login/changeLang")
    def change_lang(request: Request, lang: str = Form("")) -> JSONResponse:
        with db.connect() as conn:
            settings_service.set_value(conn, "lang", "" if lang == "zh" else lang)
        return ok()

    @app.get("/adminPage/about/health")
    def health(request: Request) -> dict:
        return {
            "success": True,
            "version": __version__,
            "testMode": bool(request.app.state.settings.test_mode),
            "streamUdp": capabilities.stream_udp_supported(),
            "hostMode": bool(request.app.state.settings.host_mode),
        }

    return app


def main() -> None:
    import sys

    import uvicorn

    from .config import _parse_args

    args = _parse_args(sys.argv[1:])
    settings = Settings.load()
    application = create_app(
        settings,
        init_admin=args.get("init.admin"),
        init_pass=args.get("init.pass"),
    )
    logger.info("数据目录: %s", settings.home.resolve())
    logger.info("访问地址: http://127.0.0.1:%s/ui/", settings.port)
    if settings.test_mode:
        logger.warning("测试模式：验证码已关闭，登录页会预填测试密码；正式环境不要设置 NGINXWEBUI_TEST_MODE")
    uvicorn.run(application, host="0.0.0.0", port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
