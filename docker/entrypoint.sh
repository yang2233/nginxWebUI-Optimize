#!/bin/sh
set -eu

# 支持 `docker run image sh` / `docker compose exec ...` 这类覆盖命令；
# 不传参数（或传 app）时只启动管理台控制台。nginx 进程由宿主机提供，不在这里启动；
# 高权限直连模式下控制台通过 nsenter 直接管理宿主机 nginx 进程与配置。
if [ "${1:-app}" != "app" ]; then
    exec "$@"
fi
shift

DATA_HOME="${NGINXWEBUI_HOME:-/app/data}"
PORT="${NGINXWEBUI_PORT:-8080}"

mkdir -p "$DATA_HOME"

set -- --project.home="$DATA_HOME" --server.port="$PORT" "$@"
if [ -n "${NGINXWEBUI_INIT_ADMIN:-}" ] && [ -n "${NGINXWEBUI_INIT_PASS:-}" ]; then
    set -- "$@" --init.admin="$NGINXWEBUI_INIT_ADMIN" --init.pass="$NGINXWEBUI_INIT_PASS"
fi

cd /app
exec python run.py "$@"
