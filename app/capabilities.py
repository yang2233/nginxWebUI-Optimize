"""当前运行环境的 nginx 能力判断。

nginx/Windows 不支持 UDP（见 https://nginx.org/en/docs/windows.html ），源码里
``listen ... udp`` 也被 ``#if !(NGX_WIN32)`` 排除。管理台与 nginx 通常在同一台
机器上，因此按当前主机的系统判断。
"""

from __future__ import annotations

import os


def is_windows() -> bool:
    return os.name == "nt"


def stream_udp_supported() -> bool:
    """当前平台上的 nginx 是否支持 stream UDP。"""
    return not is_windows()
