"""用 Pillow 把维护清单画成 1280×720 的 JPEG（方案 B：上排家电圆环卡片，下排电量方块）。

按 2 倍尺寸绘制再缩小，圆角和圆环边缘更平滑。卡片数、耗材数、电量数都可变：
卡片放不下一排时分两排，电量方块放不下时只显示电量最低的若干个。
"""
from __future__ import annotations

import io
import json
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .model import (
    BATTERY_BAD_PCT,
    BATTERY_WARN_PCT,
    KIND_STATUS,
    KIND_VALUE,
    LEVEL_BAD,
    LEVEL_NONE,
    LEVEL_OK,
    LEVEL_WARN,
    Battery,
    Card,
    Item,
    Report,
)

FONT_DIR = Path(__file__).parent / "fonts"
FONT_REGULAR = FONT_DIR / "NotoSansSC-Regular-GB2312.otf"
FONT_BOLD = FONT_DIR / "NotoSansSC-Bold-GB2312.otf"
FONT_ICON = FONT_DIR / "materialdesignicons-webfont.ttf"
ICON_MAP = FONT_DIR / "mdi_map.json"

S = 2
W, H = 1280, 720
LEFT, RIGHT = 40, 1240
CONTENT_TOP, CONTENT_BOTTOM = 104, 676
GAP = 16
COLS = 7
TILE_GAP = 12
TILE_MAX_H, TILE_MIN_H = 110, 86

DARK = {
    "bg_top": (15, 23, 42), "bg_bottom": (30, 41, 59), "card": (30, 41, 59),
    "border": (51, 65, 85), "text": (241, 245, 249), "muted": (148, 163, 184),
    "track": (51, 65, 85), "accent": (56, 189, 248),
    LEVEL_OK: (52, 211, 153), LEVEL_WARN: (251, 191, 36), LEVEL_BAD: (248, 113, 113),
    LEVEL_NONE: (100, 116, 139),
}
LIGHT = {
    "bg_top": (241, 245, 249), "bg_bottom": (226, 232, 240), "card": (255, 255, 255),
    "border": (226, 232, 240), "text": (15, 23, 42), "muted": (100, 116, 139),
    "track": (226, 232, 240), "accent": (14, 165, 233),
    LEVEL_OK: (16, 185, 129), LEVEL_WARN: (245, 158, 11), LEVEL_BAD: (239, 68, 68),
    LEVEL_NONE: (148, 163, 184),
}


@lru_cache(maxsize=64)
def _font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), max(1, round(size * S)))


@lru_cache(maxsize=16)
def _icon_font(size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_ICON), max(1, round(size * S)))


@lru_cache(maxsize=1)
def _icon_map() -> dict[str, int]:
    return json.loads(ICON_MAP.read_text())


def preload() -> None:
    """在线程池里预先读取图标表和字体，避免第一次取图时在事件循环里读文件。"""
    _icon_map()
    for size in (14, 15, 16, 17, 18, 19, 20, 22, 26, 40):
        _font(size)
        _font(size, True)
    _icon_font(24)


def icon_exists(name: str | None) -> bool:
    return bool(name) and name.removeprefix("mdi:") in _icon_map()


def _glyph(name: str, fallback: str = "tools") -> str:
    icons = _icon_map()
    code = icons.get(name.removeprefix("mdi:")) or icons[fallback]
    return chr(code)


class _Canvas:
    def __init__(self, theme: dict) -> None:
        self.t = theme
        self.img = Image.new("RGB", (W * S, H * S), theme["bg_top"])
        self.d = ImageDraw.Draw(self.img)
        top, bottom = theme["bg_top"], theme["bg_bottom"]
        for y in range(H * S):
            k = y / (H * S - 1)
            self.d.line(
                [(0, y), (W * S, y)],
                fill=tuple(round(a + (b - a) * k) for a, b in zip(top, bottom)),
            )

    def tint(self, color, k=0.2):
        return tuple(round(c * k + b * (1 - k)) for c, b in zip(color, self.t["card"]))

    def rect(self, x0, y0, x1, y1, r, fill, outline=None, width=1.5):
        self.d.rounded_rectangle(
            [x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=fill,
            outline=outline, width=round(width * S) if outline else 0,
        )

    def tw(self, text, size, bold=False):
        return self.d.textlength(text, font=_font(size, bold)) / S

    def fit(self, text, size, max_w, bold=False, min_size=12):
        """返回 (文字, 字号)：先缩字号，最小字号还放不下就截断加省略号。"""
        while size > min_size and self.tw(text, size, bold) > max_w:
            size -= 1
        if self.tw(text, size, bold) <= max_w:
            return text, size
        while len(text) > 1 and self.tw(text + "…", size, bold) > max_w:
            text = text[:-1]
        return text + "…", size

    def text(self, x, y, text, size, color, bold=False, anchor="la"):
        self.d.text((x * S, y * S), text, font=_font(size, bold), fill=color, anchor=anchor)

    def text_fit(self, x, y, text, size, max_w, color, bold=False, anchor="la", min_size=12):
        text, size = self.fit(text, size, max_w, bold, min_size)
        self.text(x, y, text, size, color, bold, anchor)
        return size

    def icon(self, x, y, name, size, color, anchor="lm", fallback="tools"):
        self.d.text((x * S, y * S), _glyph(name, fallback), font=_icon_font(size), fill=color, anchor=anchor)

    def bar(self, x, y, w, h, pct, color):
        self.rect(x, y, x + w, y + h, h / 2, self.t["track"])
        if pct and pct > 0:
            self.rect(x, y, x + max(w * pct / 100, h), y + h, h / 2, color)

    def arc(self, cx, cy, r, width, start, end, color):
        box = [(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S]
        self.d.arc(box, start, end, fill=color, width=round(width * S))

    def pill(self, x, y, text, size, color, icon=None, h=None, right=False):
        h = h or size + 14
        pad = h * 0.4
        iw = size + 6 if icon else 0
        w = self.tw(text, size, True) + 2 * pad + iw
        if right:
            x -= w
        self.rect(x, y, x + w, y + h, h / 2, self.tint(color))
        cx = x + pad
        if icon:
            self.icon(cx, y + h / 2, icon, size, color)
            cx += iw
        self.text(cx, y + h / 2, text, size, color, True, anchor="lm")
        return w

    def pill_width(self, text, size, icon=True, h=None):
        h = h or size + 14
        return self.tw(text, size, True) + 2 * h * 0.4 + (size + 6 if icon else 0)

    def to_jpeg(self) -> bytes:
        buf = io.BytesIO()
        self.img.resize((W, H), Image.LANCZOS).save(buf, format="JPEG", quality=90)
        return buf.getvalue()


# ---------- 标题 ----------

def _header(c: _Canvas, report: Report) -> None:
    t = c.t
    bad, warn = report.counts()
    x = RIGHT
    if bad or warn:
        if warn:
            x -= c.pill(x, 44, f"{warn} 项关注", 20, t[LEVEL_WARN], "alert-circle-outline", right=True) + 12
        if bad:
            x -= c.pill(x, 44, f"{bad} 项待处理", 20, t[LEVEL_BAD], "alert-circle", right=True) + 12
    else:
        x -= c.pill(x, 44, "一切正常", 20, t[LEVEL_OK], "check-circle", right=True) + 12
    c.icon(LEFT, 62, "tools", 40, t["accent"])
    c.text_fit(LEFT + 52, 62, report.title, 40, x - LEFT - 64, t["text"], True, "lm", 24)


# ---------- 家电卡片 ----------

def _flag_text(item: Item) -> str:
    return f"{item.label}{item.note or '—'}"


def _card_min_width(c: _Canvas, card: Card) -> float:
    head = 62 + c.tw(card.name, 26, True) + 22
    if card.area:
        head += c.tw(card.area, 17) + 10
    head += sum(c.pill_width(_flag_text(f), 16, h=30) + 8 for f in card.flags)
    return max(len(card.rings) * 108 + 40, head, 220)


def _split_rows(widths: list[float], avail: float) -> list[list[int]]:
    """一排放得下就一排；否则分两排，让两排宽度尽量接近。"""
    total = sum(widths) + GAP * (len(widths) - 1)
    # 略超一点时整排等比缩小，比拆成两排好看
    if total <= avail * 1.08 or len(widths) == 1:
        return [list(range(len(widths)))]
    best, best_k = math.inf, 1
    for k in range(1, len(widths)):
        a = sum(widths[:k]) + GAP * (k - 1)
        b = sum(widths[k:]) + GAP * (len(widths) - k - 1)
        if max(a, b) < best:
            best, best_k = max(a, b), k
    return [list(range(best_k)), list(range(best_k, len(widths)))]


def _ring(c: _Canvas, cx, cy, r, item: Item, compact: bool) -> None:
    t = c.t
    color = t[item.level]
    width = max(6, r * 0.2)
    c.arc(cx, cy, r, width, 0, 360, t["track"])
    if item.kind == KIND_STATUS and item.level != LEVEL_NONE:
        c.arc(cx, cy, r, width, 0, 360, color)
        c.icon(cx, cy, item.text, r * 0.72, color, anchor="mm")
    elif item.level == LEVEL_BAD and not item.pct:
        c.arc(cx, cy, r, width, 0, 360, c.tint(color, 0.55))
        c.text(cx, cy, item.text, r * 0.44, color, True, anchor="mm")
    else:
        if item.pct:
            c.arc(cx, cy, r, width, -90, -90 + 360 * item.pct / 100, color)
        size = r * (0.36 if item.kind == KIND_VALUE else 0.5)
        c.text_fit(cx, cy, item.text, size, r * 1.5, color, True, "mm", 10)
    label_size, note_size = (17, 14) if compact else (19, 15)
    slot = r * 2 + 40
    c.text_fit(cx, cy + r + 20, item.label, label_size, slot, t["text"], anchor="mm")
    if item.note:
        c.text_fit(cx, cy + r + 20 + label_size + 6, item.note, note_size, slot, t["muted"], anchor="mm")


def _card(c: _Canvas, card: Card, x, y, w, h, compact: bool) -> None:
    t = c.t
    c.rect(x, y, x + w, y + h, 22, t["card"], t["border"])
    hy = y + 34
    flags_w = sum(c.pill_width(_flag_text(f), 16, h=30) + 8 for f in card.flags)
    fx = x + w - 22
    for flag in reversed(card.flags):
        fx -= c.pill(fx, hy - 15, _flag_text(flag), 16, t[flag.level],
                     "check-circle" if flag.level == LEVEL_OK else "alert-circle", h=30, right=True) + 8
    c.icon(x + 22, hy, card.icon, 30, t["text"])
    name_max = w - 84 - flags_w
    size = c.text_fit(x + 62, hy, card.name, 26, name_max, t["text"], True, "lm", 16)
    if card.area:
        ax = x + 62 + c.tw(c.fit(card.name, 26, name_max, True, 16)[0], size, True) + 10
        if ax + c.tw(card.area, 17) <= x + w - 22 - flags_w:
            c.text(ax, hy + 2, card.area, 17, t["muted"], anchor="lm")

    n = max(len(card.rings), 1)
    slot_w = (w - 40) / n
    below = 50 if compact else 58
    r = max(22, min(46, slot_w * 0.34, (h - 64 - below) / 2 - 2))
    cy = y + 60 + (h - 60 - below) / 2
    for i, item in enumerate(card.rings):
        _ring(c, x + 20 + slot_w * (i + 0.5), cy, r, item, compact)


def _cards(c: _Canvas, cards: tuple[Card, ...], top: float, bottom: float) -> float:
    """画家电卡片，返回占用到的 y。"""
    avail = RIGHT - LEFT
    widths = [_card_min_width(c, card) for card in cards]
    rows = _split_rows(widths, avail)
    compact = len(rows) > 1
    row_h = min(288, (bottom - top - GAP * (len(rows) - 1)) / len(rows))
    y = top
    for row in rows:
        mins = [widths[i] for i in row]
        scale = (avail - GAP * (len(row) - 1)) / sum(mins)
        x = LEFT
        for i, base in zip(row, mins):
            w = base * scale
            _card(c, cards[i], x, y, w, row_h, compact)
            x += w + GAP
        y += row_h + GAP
    return y - GAP


# ---------- 电量方块 ----------

def _tile(c: _Canvas, b: Battery, x, y, w, h) -> None:
    t = c.t
    color = t[b.level]
    c.rect(x, y, x + w, y + h, 18, t["card"], t["border"])
    c.icon(x + 16, y + 26, b.icon, 24, t["muted"], fallback="battery")
    pct = "—" if b.pct is None else f"{b.pct}%"
    c.text(x + w - 16, y + 27, pct, 26, color, True, anchor="rm")
    k = h / TILE_MAX_H
    c.text_fit(x + 16, y + 62 * k, b.name, 18, w - 32, t["text"], anchor="lm", min_size=13)
    if b.area:
        c.text_fit(x + 16, y + 84 * k, b.area, 14, w - 32, t["muted"], anchor="lm")
    c.bar(x + 16, y + h - 14, w - 32, 6, b.pct or 0, color)


def _legend(c: _Canvas, x, y, w, h, more: list[Battery]) -> None:
    t = c.t
    if more:
        c.rect(x, y, x + w, y + h, 18, t["card"], t["border"])
        c.text(x + 16, y + h * 0.4, f"另有 {len(more)} 项", 20, t["text"], True, anchor="lm")
        low = min((b.pct for b in more if b.pct is not None), default=None)
        if low is not None:
            c.text(x + 16, y + h * 0.7, f"电量均 ≥{low}%", 15, t["muted"], anchor="lm")
        return
    rows = [
        (f"≥{BATTERY_WARN_PCT}% 正常", t[LEVEL_OK]),
        (f"{BATTERY_BAD_PCT}~{BATTERY_WARN_PCT}% 关注", t[LEVEL_WARN]),
        (f"<{BATTERY_BAD_PCT}% 待处理", t[LEVEL_BAD]),
    ]
    step = min(33, h / 3.3)
    for j, (text, color) in enumerate(rows):
        yy = y + h / 2 + (j - 1) * step
        c.rect(x + 18, yy - 6, x + 30, yy + 6, 6, color)
        c.text_fit(x + 40, yy, text, 15, w - 44, t["muted"], anchor="lm")


def _batteries(c: _Canvas, batteries: tuple[Battery, ...], top: float) -> None:
    t = c.t
    c.text(LEFT, top + 14, "设备电量", 22, t["muted"], True, anchor="lm")
    c.text(LEFT + c.tw("设备电量", 22, True) + 12, top + 16, "从低到高", 18, t["muted"], anchor="lm")
    grid_top = top + 40
    avail = CONTENT_BOTTOM - grid_top
    tile_w = (RIGHT - LEFT - (COLS - 1) * TILE_GAP) / COLS
    rows = math.ceil((len(batteries) + 1) / COLS)
    tile_h = min(TILE_MAX_H, (avail - TILE_GAP * (rows - 1)) / rows)
    if tile_h < TILE_MIN_H:
        rows = max(1, int((avail + TILE_GAP) // (TILE_MIN_H + TILE_GAP)))
        tile_h = min(TILE_MAX_H, (avail - TILE_GAP * (rows - 1)) / rows)
    capacity = rows * COLS
    if len(batteries) + 1 <= capacity:
        shown, more = list(batteries), []
    else:
        shown, more = list(batteries[: capacity - 1]), list(batteries[capacity - 1:])
    for i, b in enumerate(shown):
        r, k = divmod(i, COLS)
        _tile(c, b, LEFT + k * (tile_w + TILE_GAP), grid_top + r * (tile_h + TILE_GAP), tile_w, tile_h)
    r, k = divmod(len(shown), COLS)
    if r < rows:
        _legend(c, LEFT + k * (tile_w + TILE_GAP), grid_top + r * (tile_h + TILE_GAP), tile_w, tile_h, more)


def render_report(report: Report) -> bytes:
    """画出维护清单，返回 JPEG 字节。"""
    c = _Canvas(DARK if report.dark else LIGHT)
    t = c.t
    _header(c, report)
    y = CONTENT_TOP
    if report.cards:
        bottom = CONTENT_BOTTOM if not report.batteries else CONTENT_BOTTOM - 40 - TILE_MAX_H - 12
        y = _cards(c, report.cards, y, bottom) + 18
    if report.batteries:
        _batteries(c, report.batteries, y)
    if not report.cards and not report.batteries:
        c.text(W / 2, H / 2, "还没有选择实体，请在集成选项里添加", 26, t["muted"], anchor="mm")
    c.text(RIGHT, 700, report.footer, 15, t["muted"], anchor="rm")
    return c.to_jpeg()
