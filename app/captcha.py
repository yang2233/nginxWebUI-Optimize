"""图片验证码：生成与校验。

- 5 位字符（去掉 0/O/1/I/L 等易混字符），带随机旋转、波浪扭曲、干扰线
  和背景噪点，比原来的纯文字图片更难自动识别。
- 校验码按「验证码 id」保存在进程内字典中，登录时按 id 取用后立即失效。
  不再依赖 session 里的单个值，避免多个标签页 / 并发刷新时图片与校验值
  不是同一张、从而总是提示「验证码不正确」。
"""

from __future__ import annotations

import math
import random
import secrets
import threading
import time
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

#: 去掉容易看错的字符
CODE_CHARS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 5
CAPTCHA_TTL = 300.0
WIDTH, HEIGHT = 170, 60

_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("C:/Windows/Fonts/segoeuib.ttf"),
    Path("C:/Windows/Fonts/calibrib.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
)

_store: dict[str, tuple[str, float]] = {}
_lock = threading.Lock()


def new_code(length: int = CODE_LENGTH) -> str:
    return "".join(secrets.choice(CODE_CHARS) for _ in range(length))


def remember(captcha_id: str, code: str) -> None:
    now = time.time()
    with _lock:
        _purge_locked(now)
        _store[captcha_id] = (code.upper(), now + CAPTCHA_TTL)


def consume(captcha_id: str) -> str | None:
    """取出并作废一个验证码；不存在或已过期返回 None。"""
    if not captcha_id:
        return None
    with _lock:
        _purge_locked(time.time())
        item = _store.pop(captcha_id, None)
    return item[0] if item else None


def _purge_locked(now: float) -> None:
    expired = [key for key, (_code, deadline) in _store.items() if deadline < now]
    for key in expired:
        _store.pop(key, None)


def _font(size: int) -> ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        if not path.is_file():
            continue
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _wave(image: Image.Image, amplitude: int = 4, period: float = 26.0, phase: float = 0.0) -> Image.Image:
    """按列做正弦位移，让字符边缘呈现波浪形。"""
    out = Image.new("RGBA", image.size, (0, 0, 0, 0))
    for x in range(image.width):
        offset = int(round(amplitude * math.sin(2 * math.pi * x / period + phase)))
        out.paste(image.crop((x, 0, x + 1, image.height)), (x, offset))
    return out


def render(code: str) -> bytes:
    rnd = random.Random()
    image = Image.new("RGB", (WIDTH, HEIGHT), (247, 248, 252))
    draw = ImageDraw.Draw(image)

    # 背景色块 + 噪点
    for _ in range(5):
        x, y = rnd.randrange(WIDTH), rnd.randrange(HEIGHT)
        radius = rnd.randrange(10, 26)
        color = (rnd.randrange(225, 245), rnd.randrange(228, 246), rnd.randrange(238, 253))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
    for _ in range(260):
        draw.point(
            (rnd.randrange(WIDTH), rnd.randrange(HEIGHT)),
            fill=(rnd.randrange(180, 225), rnd.randrange(185, 228), rnd.randrange(200, 240)),
        )

    # 逐个字符随机旋转、错位
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    font = _font(rnd.randrange(31, 35))
    x = 9
    for char in code:
        glyph = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
        glyph_draw = ImageDraw.Draw(glyph)
        glyph_draw.text(
            (4, 0),
            char,
            font=font,
            fill=(rnd.randrange(20, 80), rnd.randrange(20, 80), rnd.randrange(70, 140), 255),
        )
        glyph = glyph.rotate(rnd.uniform(-28, 28), resample=Image.BICUBIC, expand=False)
        layer.alpha_composite(glyph, (x, rnd.randrange(4, 12)))
        x += 28 + rnd.randrange(0, 5)

    layer = _wave(layer, amplitude=rnd.randrange(2, 5), phase=rnd.uniform(0, 6.28))
    image = Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")
    draw = ImageDraw.Draw(image)

    # 干扰曲线
    for _ in range(3):
        amplitude = rnd.randrange(3, 9)
        phase = rnd.uniform(0, 6.28)
        base_y = rnd.randrange(12, HEIGHT - 12)
        points = [(x, base_y + amplitude * math.sin(x / 17 + phase)) for x in range(0, WIDTH, 4)]
        draw.line(points, fill=(rnd.randrange(90, 170), rnd.randrange(90, 170), rnd.randrange(120, 190)), width=1)

    # 压在前景上的小噪点
    for _ in range(90):
        draw.point(
            (rnd.randrange(WIDTH), rnd.randrange(HEIGHT)),
            fill=(rnd.randrange(120, 200), rnd.randrange(120, 200), rnd.randrange(150, 220)),
        )

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
