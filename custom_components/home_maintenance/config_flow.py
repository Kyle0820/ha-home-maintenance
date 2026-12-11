"""Config flow for 家庭维护清单."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    IconSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .collect import (
    card_metas,
    custom_for,
    default_battery_label,
    default_consumable_label,
    entity_meta,
    known_life,
)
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
    DEFAULT_TITLE,
    DOMAIN,
    GROUP_AUTO,
    THEME_AUTO,
    THEMES,
)

CONF_TARGET = "target"


def _theme_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=THEMES, translation_key="theme", mode=SelectSelectorMode.DROPDOWN)
    )


def _entities_fields(theme: str, consumables: list[str], batteries: list[str]) -> dict:
    return {
        vol.Required(CONF_THEME, default=theme): _theme_selector(),
        vol.Optional(CONF_CONSUMABLES, default=consumables): EntitySelector(
            EntitySelectorConfig(domain=["sensor", "binary_sensor"], multiple=True)
        ),
        vol.Optional(CONF_BATTERIES, default=batteries): EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="battery", multiple=True)
        ),
    }


def _suggest_batteries(hass: HomeAssistant) -> list[str]:
    """默认勾选所有电量传感器，手机、平板等移动设备除外。"""
    ent_reg = er.async_get(hass)
    out = []
    for state in hass.states.async_all("sensor"):
        if state.attributes.get("device_class") != "battery":
            continue
        entry = ent_reg.async_get(state.entity_id)
        if entry and entry.platform == "mobile_app":
            continue
        out.append(state.entity_id)
    return sorted(out)


class HomeMaintenanceConfigFlow(ConfigFlow, domain=DOMAIN):
    """创建一个维护清单摄像头。"""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            title = str(user_input.pop(CONF_NAME, "") or DEFAULT_TITLE).strip() or DEFAULT_TITLE
            return self.async_create_entry(
                title=title,
                data={},
                options={
                    CONF_THEME: user_input.get(CONF_THEME, THEME_AUTO),
                    CONF_CONSUMABLES: user_input.get(CONF_CONSUMABLES, []),
                    CONF_BATTERIES: user_input.get(CONF_BATTERIES, []),
                    CONF_CUSTOM: {},
                },
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_TITLE): TextSelector(),
                **_entities_fields(THEME_AUTO, [], _suggest_batteries(self.hass)),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HomeMaintenanceOptionsFlow()


class HomeMaintenanceOptionsFlow(OptionsFlow):
    """选项：改实体与主题，或给卡片/实体设置别名、图标、总寿命。"""

    def __init__(self) -> None:
        self._target: str | None = None

    @property
    def _options(self) -> dict[str, Any]:
        return dict(self.config_entry.options)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["entities", "customize"])

    async def async_step_entities(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = self._options
        if user_input is not None:
            options.update(user_input)
            selected = set(options.get(CONF_CONSUMABLES, [])) | set(options.get(CONF_BATTERIES, []))
            options[CONF_CUSTOM] = {
                key: value
                for key, value in options.get(CONF_CUSTOM, {}).items()
                if key.startswith(CARD_PREFIX) or key in selected
            }
            return self.async_create_entry(data=options)
        schema = vol.Schema(
            _entities_fields(
                options.get(CONF_THEME, THEME_AUTO),
                options.get(CONF_CONSUMABLES, []),
                options.get(CONF_BATTERIES, []),
            )
        )
        return self.async_show_form(step_id="entities", data_schema=schema)

    def _targets(self) -> list[SelectOptionDict]:
        options = self._options
        targets: list[SelectOptionDict] = []
        for card in card_metas(self.hass, options):
            targets.append(SelectOptionDict(value=CARD_PREFIX + card.key, label=f"卡片：{card.default_name}"))
            for entity_id in card.entity_ids:
                meta = entity_meta(self.hass, entity_id)
                targets.append(
                    SelectOptionDict(
                        value=entity_id,
                        label=f"耗材：{card.default_name} · {default_consumable_label(meta)}（{entity_id}）",
                    )
                )
        for entity_id in options.get(CONF_BATTERIES, []):
            meta = entity_meta(self.hass, entity_id)
            targets.append(
                SelectOptionDict(value=entity_id, label=f"电量：{default_battery_label(meta)}（{entity_id}）")
            )
        return targets

    async def async_step_customize(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        targets = self._targets()
        if not targets:
            return self.async_abort(reason="no_entities")
        if user_input is not None:
            self._target = user_input[CONF_TARGET]
            return await self.async_step_customize_item()
        schema = vol.Schema(
            {
                vol.Required(CONF_TARGET): SelectSelector(
                    SelectSelectorConfig(options=targets, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="customize", data_schema=schema)

    def _describe(self, target: str) -> tuple[str, str, str]:
        """(种类, 显示目标, 默认名称)。种类为 card / consumable / battery。"""
        options = self._options
        if target.startswith(CARD_PREFIX):
            key = target[len(CARD_PREFIX):]
            card = next((c for c in card_metas(self.hass, options) if c.key == key), None)
            name = card.default_name if card else key
            return "card", f"卡片「{name}」", name
        meta = entity_meta(self.hass, target)
        if target in options.get(CONF_CONSUMABLES, []):
            label = default_consumable_label(meta)
            return "consumable", f"{meta.name}（{target}）", label
        label = default_battery_label(meta)
        return "battery", f"{meta.name}（{target}）", label

    async def async_step_customize_item(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._target is not None
        target = self._target
        options = self._options
        kind, shown, default_name = self._describe(target)
        current = custom_for(options, target)
        errors: dict[str, str] = {}

        if user_input is not None:
            use_alias = bool(user_input.get(CONF_USE_ALIAS))
            alias = str(user_input.get(CONF_ALIAS) or "").strip()
            if use_alias and not alias:
                errors[CONF_ALIAS] = "alias_required"
            else:
                item: dict[str, Any] = {CONF_USE_ALIAS: use_alias}
                if alias:
                    item[CONF_ALIAS] = alias
                if icon := user_input.get(CONF_ICON):
                    item[CONF_ICON] = icon
                if (group := user_input.get(CONF_GROUP)) and group != GROUP_AUTO:
                    item[CONF_GROUP] = group
                if life := user_input.get(CONF_LIFE):
                    item[CONF_LIFE] = float(life)
                custom = dict(options.get(CONF_CUSTOM, {}))
                custom[target] = item
                options[CONF_CUSTOM] = custom
                return self.async_create_entry(data=options)

        fields: dict = {
            vol.Required(CONF_USE_ALIAS, default=bool(current.get(CONF_USE_ALIAS))): bool,
            vol.Optional(
                CONF_ALIAS, description={"suggested_value": current.get(CONF_ALIAS) or default_name}
            ): TextSelector(),
        }
        if kind in ("card", "battery"):
            fields[vol.Optional(CONF_ICON, description={"suggested_value": current.get(CONF_ICON)})] = IconSelector()
        life_hint = ""
        if kind == "consumable":
            cards = card_metas(self.hass, {**options, CONF_CUSTOM: {}})
            group_options = [SelectOptionDict(value=GROUP_AUTO, label="自动（按设备）")] + [
                SelectOptionDict(value=c.key, label=c.default_name) for c in cards
            ]
            fields[vol.Optional(CONF_GROUP, default=current.get(CONF_GROUP, GROUP_AUTO))] = SelectSelector(
                SelectSelectorConfig(options=group_options, mode=SelectSelectorMode.DROPDOWN)
            )
            meta = entity_meta(self.hass, target)
            if not target.startswith("binary_sensor."):
                fields[vol.Optional(CONF_LIFE, description={"suggested_value": current.get(CONF_LIFE)})] = (
                    NumberSelector(NumberSelectorConfig(min=0, step="any", mode=NumberSelectorMode.BOX))
                )
                if known := known_life(meta):
                    life_hint = f"已内置总寿命 {known[0]:g} {known[1]}，留空即使用。"
        return self.async_show_form(
            step_id="customize_item",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={"target": shown, "default": default_name, "life_hint": life_hint},
        )
