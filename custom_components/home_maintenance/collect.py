"""从 Home Assistant 的状态与注册表收集数据，生成 Report。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.util import dt as dt_util

from .const import (
    CARD_PREFIX,
    CONF_ALIAS,
    CONF_BATTERIES,
    CONF_CONSUMABLES,
    CONF_CUSTOM,
    CONF_GROUP,
    CONF_ICON,
    CONF_LIFE,
    CONF_THEME,
    CONF_USE_ALIAS,
    GROUP_AUTO,
    KNOWN_LIFE,
    THEME_DARK,
    THEME_LIGHT,
)
from .model import (
    Report,
    battery_item,
    battery_label,
    build_card,
    consumable_item,
    consumable_label,
    sort_batteries,
    sort_cards,
)
from .render import icon_exists

# 家电卡片图标：名称/型号关键词 → 图标，越具体的放越前面
CARD_ICON_WORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("空气净化", "air purifier"), "air-purifier"),
    (("净水", "water purifier"), "cup-water"),
    (("洗碗", "dishwasher"), "dishwasher"),
    (("干衣", "烘干", "dryer"), "tumble-dryer"),
    (("洗衣", "washer", "washing"), "washing-machine"),
    (("扫地", "扫拖", "vacuum", "roborock"), "robot-vacuum"),
    (("除湿", "dehumidifier"), "water-percent"),
    (("加湿", "humidifier"), "air-humidifier"),
    (("热水器", "water heater"), "water-boiler"),
    (("冰箱", "fridge", "refrigerator"), "fridge-outline"),
    (("油烟机", "range hood"), "stove"),
    (("新风", "fresh air"), "air-filter"),
    (("空调", "air condition"), "air-conditioner"),
    (("鱼缸", "aquarium"), "fishbowl-outline"),
)
CARD_ICON_DOMAINS = {
    "vacuum": "robot-vacuum",
    "water_heater": "water-boiler",
    "humidifier": "air-humidifier",
    "climate": "air-conditioner",
    "fan": "fan",
}

# 电量方块图标：设备名关键词 → 图标
BATTERY_ICON_WORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("窗帘", "curtain", "blind"), "curtains"),
    (("锁", "lock"), "lock"),
    (("开关", "按钮", "按键", "遥控", "switch", "button", "remote"), "gesture-tap-button"),
    (("人体", "人在", "存在", "motion", "presence", "occupancy"), "motion-sensor"),
    (("水浸", "漏水", "leak", "flood"), "water-alert"),
    (("烟", "smoke"), "smoke-detector-variant"),
    (("温湿度", "温度", "湿度", "thermo", "temperature", "humidity"), "thermometer"),
    (("窗", "window"), "window-closed-variant"),
    (("门", "door"), "door-closed"),
    (("扫地", "vacuum"), "robot-vacuum"),
    (("手机", "phone"), "cellphone"),
    (("平板", "ipad", "tablet"), "tablet"),
)
# 设备里其他实体的 device_class → 图标（名称没有命中关键词时使用）
BATTERY_ICON_CLASSES = {
    "door": "door-closed", "garage_door": "door-closed", "opening": "door-closed",
    "window": "window-closed-variant",
    "motion": "motion-sensor", "occupancy": "motion-sensor", "presence": "motion-sensor",
    "moisture": "water-alert", "smoke": "smoke-detector-variant",
    "temperature": "thermometer", "humidity": "thermometer",
}
BATTERY_ICON_DOMAINS = {"lock": "lock", "cover": "curtains", "event": "gesture-tap-button", "vacuum": "robot-vacuum"}

_MERGE_SEPARATORS = (" ", "-", "_", "·")


@dataclass
class EntityMeta:
    """一个被选中实体的名称、设备、区域等信息。"""

    entity_id: str
    domain: str
    name: str
    device_id: str | None
    device_name: str | None
    device_model: str | None
    area: str | None
    platform: str | None
    translation_key: str | None


@dataclass
class CardMeta:
    key: str
    default_name: str
    device_ids: list[str]
    area: str | None
    entity_ids: list[str]


def custom_for(options: Mapping[str, Any], key: str) -> dict[str, Any]:
    return dict(options.get(CONF_CUSTOM, {}).get(key, {}))


def alias_of(options: Mapping[str, Any], key: str) -> str | None:
    custom = custom_for(options, key)
    alias = str(custom.get(CONF_ALIAS) or "").strip()
    return alias if custom.get(CONF_USE_ALIAS) and alias else None


def entity_meta(hass: HomeAssistant, entity_id: str) -> EntityMeta:
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)
    entry = ent_reg.async_get(entity_id)
    state = hass.states.get(entity_id)
    device = dev_reg.async_get(entry.device_id) if entry and entry.device_id else None
    device_name = (device.name_by_user or device.name) if device else None

    name = None
    if entry:
        name = entry.name or entry.original_name
    if not name and state:
        name = state.attributes.get("friendly_name")
    name = str(name or entity_id)

    area_id = (entry.area_id if entry else None) or (device.area_id if device else None)
    area = area_reg.async_get_area(area_id) if area_id else None
    return EntityMeta(
        entity_id=entity_id,
        domain=entity_id.split(".", 1)[0],
        name=name,
        device_id=device.id if device else None,
        device_name=device_name,
        device_model=device.model if device else None,
        area=area.name if area else None,
        platform=entry.platform if entry else None,
        translation_key=entry.translation_key if entry else None,
    )


def default_consumable_label(meta: EntityMeta) -> str:
    return consumable_label(meta.name, meta.device_name)


def default_battery_label(meta: EntityMeta) -> str:
    return battery_label(meta.name, meta.device_name)


def known_life(meta: EntityMeta) -> tuple[float, str] | None:
    return KNOWN_LIFE.get((meta.platform or "", meta.translation_key or ""))


def card_metas(hass: HomeAssistant, options: Mapping[str, Any]) -> list[CardMeta]:
    """把耗材实体按设备分成卡片。

    名称以另一台设备名开头（如「G20S Ultra Dock」与「G20S Ultra」）的设备合并成一张卡片；
    实体也可以在选项里手动指定归入哪张卡片。
    """
    metas = [entity_meta(hass, eid) for eid in options.get(CONF_CONSUMABLES, [])]
    names: dict[str, str] = {}
    for meta in metas:
        key = meta.device_id or meta.entity_id
        names.setdefault(key, meta.device_name or meta.name)

    # 设备名前缀合并：短名字的设备作为卡片主体
    parent: dict[str, str] = {}
    by_length = sorted(names, key=lambda k: len(names[k]))
    for i, key in enumerate(by_length):
        for base in by_length[:i]:
            rest = names[key][len(names[base]):]
            if names[key].startswith(names[base]) and rest[:1] in _MERGE_SEPARATORS:
                parent[key] = parent.get(base, base)
                break

    cards: dict[str, CardMeta] = {}
    areas = {meta.device_id or meta.entity_id: meta.area for meta in metas}
    for meta in metas:
        own = meta.device_id or meta.entity_id
        key = parent.get(own, own)
        override = custom_for(options, meta.entity_id).get(CONF_GROUP)
        if override and override != GROUP_AUTO and override in names:
            key = parent.get(override, override)
        card = cards.setdefault(
            key, CardMeta(key, names[key], [], areas.get(key), [])
        )
        if meta.device_id and meta.device_id not in card.device_ids:
            card.device_ids.append(meta.device_id)
        card.entity_ids.append(meta.entity_id)
    return list(cards.values())


def _device_entities(hass: HomeAssistant, device_ids: list[str]) -> list[er.RegistryEntry]:
    ent_reg = er.async_get(hass)
    out: list[er.RegistryEntry] = []
    for device_id in device_ids:
        out.extend(er.async_entries_for_device(ent_reg, device_id))
    return out


def _match_words(text: str, table) -> str | None:
    lower = text.lower()
    for words, icon in table:
        if any(word in lower for word in words):
            return icon
    return None


def _custom_icon(options: Mapping[str, Any], key: str) -> str | None:
    icon = custom_for(options, key).get(CONF_ICON)
    return icon if icon and icon_exists(icon) else None


def card_icon(hass: HomeAssistant, options: Mapping[str, Any], card: CardMeta) -> str:
    if icon := _custom_icon(options, CARD_PREFIX + card.key):
        return icon
    dev_reg = dr.async_get(hass)
    texts = [card.default_name]
    for device_id in card.device_ids:
        if device := dev_reg.async_get(device_id):
            texts += [device.name_by_user or "", device.name or "", device.model or ""]
    entries = _device_entities(hass, card.device_ids)
    texts += sorted({entry.platform for entry in entries})
    for text in texts:
        if icon := _match_words(text, CARD_ICON_WORDS):
            return icon
    for entry in entries:
        if icon := CARD_ICON_DOMAINS.get(entry.domain):
            return icon
    return "tools"


def battery_icon(hass: HomeAssistant, options: Mapping[str, Any], meta: EntityMeta, label: str) -> str:
    if icon := _custom_icon(options, meta.entity_id):
        return icon
    for text in (label, meta.device_name or "", meta.name):
        if icon := _match_words(text, BATTERY_ICON_WORDS):
            return icon
    if meta.device_id:
        entries = _device_entities(hass, [meta.device_id])
        for entry in entries:
            if icon := BATTERY_ICON_DOMAINS.get(entry.domain):
                return icon
        for entry in entries:
            state = hass.states.get(entry.entity_id)
            device_class = entry.device_class or entry.original_device_class or (
                state.attributes.get("device_class") if state else None
            )
            if icon := BATTERY_ICON_CLASSES.get(str(device_class)):
                return icon
    return "battery"


def is_dark(hass: HomeAssistant, options: Mapping[str, Any]) -> bool:
    """深浅色：手动指定，或按太阳是否落山自动切换（没有 sun 实体时按 18:00~6:00）。"""
    theme = options.get(CONF_THEME)
    if theme == THEME_DARK:
        return True
    if theme == THEME_LIGHT:
        return False
    sun = hass.states.get("sun.sun")
    if sun and sun.state in ("above_horizon", "below_horizon"):
        return sun.state == "below_horizon"
    hour = dt_util.now().hour
    return hour >= 18 or hour < 6


def build_report(hass: HomeAssistant, title: str, options: Mapping[str, Any]) -> Report:
    cards = []
    for card in card_metas(hass, options):
        items = []
        for entity_id in card.entity_ids:
            meta = entity_meta(hass, entity_id)
            state = hass.states.get(entity_id)
            attrs = state.attributes if state else {}
            custom = custom_for(options, entity_id)
            life, life_unit = None, None
            if custom.get(CONF_LIFE):
                life = float(custom[CONF_LIFE])
            elif known := known_life(meta):
                life, life_unit = known
            label = alias_of(options, entity_id) or default_consumable_label(meta)
            items.append(
                (
                    meta.domain,
                    consumable_item(
                        label,
                        meta.domain,
                        state.state if state else None,
                        attrs.get("unit_of_measurement"),
                        attrs.get("device_class"),
                        original_name=meta.name,
                        life=life,
                        life_unit=life_unit,
                    ),
                )
            )
        name = alias_of(options, CARD_PREFIX + card.key) or card.default_name
        cards.append(build_card(name, card.area, card_icon(hass, options, card), items))

    batteries = []
    for entity_id in options.get(CONF_BATTERIES, []):
        meta = entity_meta(hass, entity_id)
        state = hass.states.get(entity_id)
        label = alias_of(options, entity_id) or default_battery_label(meta)
        batteries.append(
            battery_item(label, meta.area, battery_icon(hass, options, meta, label), state.state if state else None)
        )

    footer = "更新于 " + dt_util.now().strftime("%Y-%m-%d %H:%M")
    return Report(title, sort_cards(cards), sort_batteries(batteries), is_dark(hass, options), footer)
