"""取值规则测试：名称清理、耗材换算、电量分级与排序。"""
from __future__ import annotations

import pytest

from custom_components.home_maintenance.model import (
    KIND_STATUS,
    KIND_VALUE,
    LEVEL_BAD,
    LEVEL_NONE,
    LEVEL_OK,
    LEVEL_WARN,
    Report,
    battery_item,
    battery_label,
    build_card,
    consumable_item,
    consumable_label,
    sort_batteries,
    sort_cards,
    status_words,
)


@pytest.mark.parametrize(
    ("name", "device", "expected"),
    [
        ("初滤剩余百分比", "净水机", "初滤"),
        ("净水机 RO剩余百分比", "净水机", "RO"),
        ("主刷剩余时间", "G20S Ultra", "主刷"),
        ("过滤器剩余寿命", "G20S Ultra Dock", "过滤器"),
        ("软水盐不足", "洗碗机", "软水盐"),
        ("清水箱", "G20S Ultra Dock", "清水箱"),
        ("Filter time left", None, "Filter"),
        ("剩余", None, "剩余"),
    ],
)
def test_consumable_label(name, device, expected):
    assert consumable_label(name, device) == expected


def test_battery_label_prefers_device_name():
    assert battery_label("Battery", "电视柜温湿度计") == "电视柜温湿度计"
    assert battery_label("门锁 电量", None) == "门锁"
    assert battery_label("Hall Sensor Battery", None) == "Hall Sensor"


def test_status_words():
    assert status_words("软水盐不足") == ("充足", "不足")
    assert status_words("清水箱") == ("正常", "异常")


def test_binary_sensor_states():
    ok = consumable_item("软水盐", "binary_sensor", "off", original_name="软水盐不足")
    assert (ok.kind, ok.level, ok.note, ok.text) == (KIND_STATUS, LEVEL_OK, "充足", "check")
    bad = consumable_item("软水盐", "binary_sensor", "on", original_name="软水盐不足")
    assert (bad.level, bad.note, bad.text) == (LEVEL_BAD, "不足", "alert")
    assert consumable_item("x", "binary_sensor", "unavailable").level == LEVEL_NONE


@pytest.mark.parametrize(
    ("state", "unit", "level", "text"),
    [
        ("43", None, LEVEL_OK, "43%"),
        ("43", "%", LEVEL_OK, "43%"),
        ("20", "%", LEVEL_WARN, "20%"),
        ("0", "%", LEVEL_BAD, "到期"),
        ("unknown", "%", LEVEL_NONE, "—"),
    ],
)
def test_percent_sensor(state, unit, level, text):
    item = consumable_item("滤芯", "sensor", state, unit)
    assert (item.level, item.text) == (level, text)


def test_life_converts_to_percent():
    item = consumable_item("主刷", "sensor", "265.58", "h", "duration", life=300, life_unit="h")
    assert (item.text, item.note, item.level) == ("89%", "剩 266 h", LEVEL_OK)


def test_life_converts_minutes_to_hours():
    item = consumable_item("主刷", "sensor", "6000", "min", "duration", life=300, life_unit="h")
    assert (item.text, item.note) == ("33%", "剩 100 h")


def test_life_expired_shows_overdue():
    item = consumable_item("传感器", "sensor", "-6.09", "h", "duration", life=30, life_unit="h")
    assert (item.text, item.note, item.level, item.pct) == ("到期", "超 6.1 h", LEVEL_BAD, 0.0)


def test_life_count_unit_not_converted():
    item = consumable_item("基座过滤器", "sensor", "-282", "h", "duration", life=150, life_unit="次")
    assert item.note == "超 282 次"


def test_user_life_uses_entity_unit():
    item = consumable_item("滤芯", "sensor", "90", "d", None, life=180)
    assert (item.text, item.note, item.level) == ("50%", "剩 90 d", LEVEL_OK)


def test_value_without_life():
    item = consumable_item("滤芯", "sensor", "250", "h", "duration")
    assert (item.kind, item.text, item.level) == (KIND_VALUE, "250h", LEVEL_OK)
    overdue = consumable_item("滤芯", "sensor", "-3", "h", "duration")
    assert overdue.level == LEVEL_BAD


@pytest.mark.parametrize(
    ("state", "pct", "level"),
    [("34", 34, LEVEL_WARN), ("19.6", 20, LEVEL_WARN), ("19", 19, LEVEL_BAD), ("100", 100, LEVEL_OK), ("unknown", None, LEVEL_NONE)],
)
def test_battery_levels(state, pct, level):
    b = battery_item("门锁", "客厅", "lock", state)
    assert (b.pct, b.level) == (pct, level)


def test_battery_sort_unknown_last():
    items = [battery_item(n, None, "battery", s) for n, s in [("a", "80"), ("b", "unknown"), ("c", "5")]]
    assert [b.name for b in sort_batteries(items)] == ["c", "a", "b"]


def test_card_flags_only_when_numeric_present():
    flag = consumable_item("清水箱", "binary_sensor", "off")
    ring = consumable_item("主刷", "sensor", "50")
    mixed = build_card("扫地机", "客厅", "robot-vacuum", [("binary_sensor", flag), ("sensor", ring)])
    assert mixed.rings == (ring,) and mixed.flags == (flag,)
    only = build_card("洗碗机", "餐厨", "dishwasher", [("binary_sensor", flag)])
    assert only.rings == (flag,) and only.flags == ()


def test_cards_sorted_small_first_and_counts():
    big = build_card("扫地机", None, "x", [("sensor", consumable_item(str(i), "sensor", "0")) for i in range(3)])
    small = build_card("净水机", None, "x", [("sensor", consumable_item("初滤", "sensor", "15"))])
    cards = sort_cards([big, small])
    assert [c.name for c in cards] == ["净水机", "扫地机"]
    report = Report("t", cards, (battery_item("门锁", None, "lock", "30"),), True, "")
    assert report.counts() == (3, 2)
