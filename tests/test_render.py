"""绘图冒烟测试：各种数量下都能画出 1280×720 的 JPEG。"""
from __future__ import annotations

import io

import pytest
from PIL import Image

from custom_components.home_maintenance.model import (
    Report,
    battery_item,
    build_card,
    consumable_item,
    sort_batteries,
    sort_cards,
)
from custom_components.home_maintenance.render import icon_exists, render_report


def _cards(n_cards: int, n_items: int):
    cards = []
    for c in range(n_cards):
        items = [("sensor", consumable_item(f"滤芯{i}", "sensor", str(i * 13 % 101))) for i in range(n_items)]
        items.append(("binary_sensor", consumable_item("水箱", "binary_sensor", "on" if c % 2 else "off")))
        cards.append(build_card(f"一台名字很长很长的家电设备{c}", "客厅", "robot-vacuum", items))
    return sort_cards(cards)


def _batteries(n: int):
    return sort_batteries([battery_item(f"传感器{i}", "书房", "door-closed", str(i * 7 % 101)) for i in range(n)])


def _size(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize(
    ("n_cards", "n_items", "n_batteries"),
    [(0, 0, 0), (3, 2, 13), (1, 1, 0), (0, 0, 40), (6, 4, 30), (2, 8, 1)],
)
def test_render_sizes(dark, n_cards, n_items, n_batteries):
    report = Report("家庭维护清单", _cards(n_cards, n_items), _batteries(n_batteries), dark, "更新于 2026-12-12 21:30")
    assert _size(render_report(report)) == (1280, 720)


def test_unknown_icon_falls_back():
    card = build_card("设备", None, "not-a-real-icon", [("sensor", consumable_item("x", "sensor", "50"))])
    battery = battery_item("门", None, "also-missing", "50")
    report = Report("t", (card,), (battery,), True, "")
    assert _size(render_report(report)) == (1280, 720)


def test_icon_exists():
    assert icon_exists("mdi:robot-vacuum")
    assert icon_exists("lock")
    assert not icon_exists("mdi:not-a-real-icon")
    assert not icon_exists(None)
