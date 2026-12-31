"""主键生成。

Java 版用雪花算法生成字符串 id，并且**所有查询默认按 id 数值倒序**，
所以新 id 必须是「时间递增的纯数字」，否则新数据会排到旧数据后面。

这里用毫秒时间戳 + 进程内自增序号，19 位数字，长度与雪花 id 一致。
"""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_last_ms = 0
_seq = 0


def next_id() -> str:
    global _last_ms, _seq
    with _lock:
        now = int(time.time() * 1000)
        if now == _last_ms:
            _seq += 1
        else:
            _last_ms = now
            _seq = 0
        # 毫秒时间戳(13 位) * 10^6 + 序号，保证单调递增且不超过 19 位
        return str(now * 1_000_000 + _seq)
