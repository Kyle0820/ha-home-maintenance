"""报表数据模型与取值规则（不依赖 Home Assistant，便于测试）。"""
from __future__ import annotations

from dataclasses import dataclass

LEVEL_OK = "ok"
LEVEL_WARN = "warn"
LEVEL_BAD = "bad"
LEVEL_NONE = "none"

KIND_PCT = "pct"
KIND_STATUS = "status"
KIND_VALUE = "value"

# 耗材剩余 ≤ 该百分比时提示关注
CONSUMABLE_WARN_PCT = 20
# 电量 < BAD 为待处理，< WARN 为关注
BATTERY_BAD_PCT = 20
BATTERY_WARN_PCT = 40

UNAVAILABLE = ("", "unknown", "unavailable", "none", "None")

# 名称里出现这些词时，二值传感器用「充足/不足」，否则用「正常/异常」
_SHORTAGE_WORDS = ("不足", "缺", "用完", "耗尽", "empty", "low", "shortage")
# 从实体名里去掉的后缀，越长的放越前面
_LABEL_SUFFIXES = (
    "剩余百分比", "剩余寿命", "剩余时间", "剩余天数", "剩余量", "剩余",
    "百分比", "不足", "寿命", "到期",
    " time left", " remaining", " life", " left", " level",
)
_BATTERY_WORDS = (" battery level", " battery", " 电池电量", " 电量", " 电池", "battery", "电量", "电池")

# 时间单位换算成小时
_HOURS_PER_UNIT = {"h": 1, "min": 1 / 60, "s": 1 / 3600, "d": 24, "w": 168}


@dataclass(frozen=True)
class Item:
    """一项耗材。"""

    label: str
    kind: str
    pct: float | None
    text: str
    note: str | None
    level: str


@dataclass(frozen=True)
class Card:
    """一台家电（或合并后的一组设备）。"""

    name: str
    area: str | None
    icon: str
    rings: tuple[Item, ...]
    flags: tuple[Item, ...]


@dataclass(frozen=True)
class Battery:
    """一个设备的电量。"""

    name: str
    area: str | None
    icon: str
    pct: int | None
    level: str


@dataclass(frozen=True)
class Report:
    title: str
    cards: tuple[Card, ...]
    batteries: tuple[Battery, ...]
    dark: bool
    footer: str

    def counts(self) -> tuple[int, int]:
        """(待处理, 关注) 项数。"""
        levels = [i.level for c in self.cards for i in (*c.rings, *c.flags)]
        levels += [b.level for b in self.batteries]
        return levels.count(LEVEL_BAD), levels.count(LEVEL_WARN)


def _strip_prefix(name: str, prefix: str | None) -> str:
    if prefix and name.startswith(prefix) and len(name) > len(prefix):
        return name[len(prefix):].strip(" ·-_:：")
    return name.strip()


def consumable_label(name: str, device_name: str | None) -> str:
    """实体名去掉设备名前缀和「剩余时间」之类的后缀，如「主刷剩余时间」→「主刷」。"""
    label = _strip_prefix(name, device_name)
    lower = label.lower()
    for suffix in _LABEL_SUFFIXES:
        if lower.endswith(suffix) and len(label) > len(suffix):
            label = label[: -len(suffix)].strip()
            break
    return label or name.strip()


def battery_label(name: str, device_name: str | None) -> str:
    """电量的显示名：优先用设备名，否则去掉实体名里的「电量/Battery」。"""
    if device_name:
        return device_name.strip()
    label = name.strip()
    lower = label.lower()
    for word in _BATTERY_WORDS:
        if lower.endswith(word) and len(label) > len(word):
            return label[: -len(word)].strip()
    return label


def _fmt(value: float) -> str:
    return f"{value:.0f}" if abs(value) >= 10 or value == int(value) else f"{value:.1f}"


def _to_float(state: str | None) -> float | None:
    if state is None or str(state).strip() in UNAVAILABLE:
        return None
    try:
        return float(state)
    except (TypeError, ValueError):
        return None


def _pct_level(pct: float) -> str:
    if pct <= 0:
        return LEVEL_BAD
    if pct <= CONSUMABLE_WARN_PCT:
        return LEVEL_WARN
    return LEVEL_OK


def status_words(original_name: str) -> tuple[str, str]:
    """二值传感器 (正常时文字, 异常时文字)。"""
    lower = original_name.lower()
    if any(word in lower for word in _SHORTAGE_WORDS):
        return "充足", "不足"
    return "正常", "异常"


def consumable_item(
    label: str,
    domain: str,
    state: str | None,
    unit: str | None = None,
    device_class: str | None = None,
    original_name: str = "",
    life: float | None = None,
    life_unit: str | None = None,
) -> Item:
    """把一个耗材实体的状态换算成显示项。

    - binary_sensor：on 为异常（不足），off 为正常（充足）。
    - 有总寿命：剩余量 / 总寿命 得百分比，≤0 为已到期。时间单位不同会先换算成小时。
    - 单位为 % 或无单位且在 0~100 之间：直接当百分比。
    - 其他数值：只显示数值，≤0 的时长视为到期。
    """
    if domain == "binary_sensor":
        if state not in ("on", "off"):
            return Item(label, KIND_STATUS, None, "—", None, LEVEL_NONE)
        good, bad = status_words(original_name or label)
        if state == "on":
            return Item(label, KIND_STATUS, 100.0, "alert", bad, LEVEL_BAD)
        return Item(label, KIND_STATUS, 100.0, "check", good, LEVEL_OK)

    value = _to_float(state)
    if value is None:
        return Item(label, KIND_PCT, None, "—", None, LEVEL_NONE)

    if life and life > 0:
        left = value
        shown_unit = life_unit or unit or ""
        hours = _HOURS_PER_UNIT.get(unit or "")
        if life_unit == "h" and hours is not None:
            left = value * hours
        pct = max(0.0, min(100.0, left / life * 100))
        if left <= 0:
            note = f"超 {_fmt(-left)} {shown_unit}".strip() if left < 0 else None
            return Item(label, KIND_PCT, 0.0, "到期", note, LEVEL_BAD)
        note = f"剩 {_fmt(left)} {shown_unit}".strip()
        return Item(label, KIND_PCT, pct, f"{pct:.0f}%", note, _pct_level(pct))

    if unit == "%" or (not unit and 0 <= value <= 100):
        pct = max(0.0, min(100.0, value))
        if pct <= 0:
            return Item(label, KIND_PCT, 0.0, "到期", None, LEVEL_BAD)
        return Item(label, KIND_PCT, pct, f"{pct:.0f}%", None, _pct_level(pct))

    text = f"{_fmt(value)}{unit or ''}"
    if device_class == "duration" and value <= 0:
        return Item(label, KIND_VALUE, 0.0, "到期", text, LEVEL_BAD)
    return Item(label, KIND_VALUE, None, text, None, LEVEL_OK)


def battery_item(name: str, area: str | None, icon: str, state: str | None) -> Battery:
    value = _to_float(state)
    if value is None:
        return Battery(name, area, icon, None, LEVEL_NONE)
    pct = int(round(max(0.0, min(100.0, value))))
    if pct < BATTERY_BAD_PCT:
        level = LEVEL_BAD
    elif pct < BATTERY_WARN_PCT:
        level = LEVEL_WARN
    else:
        level = LEVEL_OK
    return Battery(name, area, icon, pct, level)


def sort_batteries(items: list[Battery]) -> tuple[Battery, ...]:
    """按电量从低到高，未知电量排最后。"""
    return tuple(sorted(items, key=lambda b: (b.pct is None, b.pct or 0, b.name)))


def build_card(
    name: str, area: str | None, icon: str, items: list[tuple[str, Item]]
) -> Card:
    """items 为 (domain, Item)。同时有数值项时，二值项放到标题栏做状态标签。"""
    numeric = [i for d, i in items if d != "binary_sensor"]
    binary = [i for d, i in items if d == "binary_sensor"]
    if numeric:
        return Card(name, area, icon, tuple(numeric), tuple(binary))
    return Card(name, area, icon, tuple(binary), ())


def sort_cards(cards: list[Card]) -> tuple[Card, ...]:
    """项目少的卡片在前，大卡片排在右边。"""
    return tuple(sorted(cards, key=lambda c: (len(c.rings), c.name)))
