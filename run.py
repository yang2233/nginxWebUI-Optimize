"""启动入口（根目录直接运行，不需要虚拟环境）。

    python -m pip install --user -r requirements.txt
    python run.py --project.home=./data --server.port=8080 \
        --init.admin=admin --init.pass=Admin123456

依赖默认装到当前用户的 site-packages，不需要 venv；如果缺少依赖，
下面会打印当前解释器和对应的安装命令。
"""

from __future__ import annotations

import sys
from pathlib import Path

_USAGE = """nginxWebUI（Python 本地版）

用法:
  python run.py [--project.home=./data] [--server.port=8080] \\
      [--init.admin=admin] [--init.pass=你的密码]

参数:
  --project.home   数据目录，默认 ./data（sqlite.db / nginx.conf / cert / log）
  --server.port    监听端口，默认 8080

远程 MySQL（二选一）:
  --project.database.url=mysql+pymysql://用户:密码@主机:3306/库名?charset=utf8mb4
  或分项填写:
  --project.database.host=10.0.0.10
  --project.database.port=3306
  --project.database.name=nginxwebui
  --project.database.username=nginxwebui
  --project.database.password=***
  可选: --project.database.charset=utf8mb4
        --project.database.ssl=true
        --project.database.ssl-ca=/etc/mysql/ca.pem
        --project.database.ssl-cert=/etc/mysql/client-cert.pem
        --project.database.ssl-key=/etc/mysql/client-key.pem
        --project.database.ssl-verify-cert=true
        --project.database.ssl-verify-identity=false
        --project.database.pool-size=10
        --project.database.max-overflow=20
        --project.database.pool-recycle=3600
  对应环境变量: NGINXWEBUI_DB_URL / NGINXWEBUI_DB_HOST / NGINXWEBUI_DB_PORT /
  NGINXWEBUI_DB_NAME / NGINXWEBUI_DB_USER / NGINXWEBUI_DB_PASSWORD /
  NGINXWEBUI_DB_SSL / NGINXWEBUI_DB_SSL_CA 等。生产环境建议用环境变量传密码，
  避免出现在进程命令行。

管理员初始化:
  --init.admin / --init.pass  只在管理员表为空时创建管理员。
  已有管理员时这两个参数会被忽略，不会覆盖密码或任何业务数据。
  忘记密码：停止服务，清空 admin 表后再带 --init.* 启动，例如
      sqlite3 data/sqlite.db "delete from admin;"
      python run.py --init.admin=admin --init.pass=新密码
  MySQL 下等价于: DELETE FROM admin;
"""

#: 导入 app.main 之前必须可用的第三方包（模块名）
_REQUIRED = [
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pydantic",
    "PIL",
    "psutil",
    "cryptography",
    "jsonpath_ng",
    "itsdangerous",
    "httpx",
]


def _preflight() -> None:
    missing: list[str] = []
    for module in _REQUIRED:
        try:
            __import__(module)
        except ModuleNotFoundError:
            missing.append(module)

    if not missing:
        return

    root = Path(__file__).resolve().parent
    requirements = root / "requirements.txt"
    python = sys.executable

    sys.stderr.write("\n启动失败：缺少 Python 依赖 " + ", ".join(missing) + "\n")
    sys.stderr.write(f"当前解释器：{python}\n\n")
    sys.stderr.write("安装依赖（用户级，不需要 venv）：\n")
    sys.stderr.write(f'  "{python}" -m pip install --user -r "{requirements}"\n\n')
    sys.stderr.write("如果 pip 提示没有权限，可以改用系统级安装（需要管理员终端）：\n")
    sys.stderr.write(f'  "{python}" -m pip install -r "{requirements}"\n')
    raise SystemExit(2)


if any(arg in {"-h", "--help"} for arg in sys.argv[1:]):
    print(_USAGE)
    raise SystemExit(0)

_preflight()

from app.main import main  # noqa: E402

if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as exc:
        # 数据库连接参数缺项、端口非法、数据库连不上等启动错误，只输出一行提示
        sys.stderr.write(f"\n启动失败：{exc}\n")
        raise SystemExit(2) from None
