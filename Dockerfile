# 只运行 nginxWebUI 控制台，不安装 nginx；compose 以高权限直连宿主机：
# 挂载宿主机根文件系统到 /host，并通过 nsenter 进入宿主机命名空间管理宿主机 nginx 进程与配置。
# 默认使用国内镜像源构建；可通过 --build-arg 或 docker compose 环境变量覆盖。
ARG BASE_IMAGE=docker.m.daocloud.io/library/python:3.12-slim-trixie
FROM ${BASE_IMAGE}

ARG APT_MIRROR=mirrors.aliyun.com
ARG PIP_INDEX_URL=https://repo.huaweicloud.com/repository/pypi/simple/

ENV TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NGINXWEBUI_HOME=/app/data \
    NGINXWEBUI_PORT=8080 \
    NGINXWEBUI_HOST_MODE=1 \
    PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# 1) Debian apt 换国内源
# 2) 只安装控制台运行/证书申请所需工具，不安装 nginx
RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        sed -i -E "s#https?://(deb|security)\.debian\.org#https://${APT_MIRROR}#g" /etc/apt/sources.list.d/debian.sources; \
    fi; \
    if [ -f /etc/apt/sources.list ]; then \
        sed -i -E "s#https?://(deb|security)\.debian\.org#https://${APT_MIRROR}#g" /etc/apt/sources.list; \
    fi; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        openssl \
        procps \
        tzdata \
        util-linux; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 依赖单独一层，利用构建缓存；pip 使用国内镜像
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" -r requirements.txt

# 前端使用仓库内已构建好的 app/static/ui，镜像构建无需 npm
COPY app ./app
COPY run.py ./
COPY docker/entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /app/data

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${NGINXWEBUI_PORT:-8080}/adminPage/about/health" || exit 1

VOLUME ["/app/data"]

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["app"]
STOPSIGNAL SIGTERM
