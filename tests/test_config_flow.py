"""配置流程、选项（别名、合并卡片、内置寿命）与摄像头取图测试。"""
from __future__ import annotations

import io

import pytest
from PIL import Image

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.components import camera  # noqa: E402
from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.home_maintenance.collect import build_report, card_metas  # noqa: E402
from custom_components.home_maintenance.const import DOMAIN  # noqa: E402


@pytest.fixture(autouse=True)
def auto_enable(enable_custom_integrations):
    yield


def _device(hass, entry, uid, name):
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", uid)}, name=name
    )


def _entity(hass, entry, device, domain, uid, name, state, attrs, platform="test", key=None):
    reg = er.async_get(hass).async_get_or_create(
        domain, platform, uid, config_entry=entry, device_id=device.id,
        original_name=name, translation_key=key,
    )
    hass.states.async_set(reg.entity_id, state, attrs)
    return reg.entity_id


@pytest.fixture
def setup_entities(hass: HomeAssistant):
    src = MockConfigEntry(domain="test")
    src.add_to_hass(hass)
    vacuum = _device(hass, src, "vac", "G20S Ultra")
    dock = _device(hass, src, "dock", "G20S Ultra Dock")
    lock = _device(hass, src, "lock", "门锁")
    purifier = _device(hass, src, "purifier", "厨房设备")
    _entity(hass, src, purifier, "water_heater", "heater", None, "eco", {})
    ids = {
        "brush": _entity(hass, src, vacuum, "sensor", "brush", "主刷剩余时间", "150",
                         {"unit_of_measurement": "h", "device_class": "duration"},
                         platform="roborock", key="main_brush_time_left"),
        "strainer": _entity(hass, src, dock, "sensor", "strainer", "过滤器剩余寿命", "-10",
                            {"unit_of_measurement": "h", "device_class": "duration"},
                            platform="roborock", key="strainer_time_left"),
        "water": _entity(hass, src, dock, "binary_sensor", "water", "清水箱", "off", {"device_class": "problem"}),
        "heater_filter": _entity(hass, src, purifier, "sensor", "hfilter", "滤芯剩余", "15", {"unit_of_measurement": "%"}),
        "lock": _entity(hass, src, lock, "sensor", "lock_battery", "Battery", "34", {"device_class": "battery", "unit_of_measurement": "%"}),
    }
    return ids, vacuum


async def test_user_flow_creates_entry(hass: HomeAssistant, setup_entities):
    ids, _ = setup_entities
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "维护", "theme": "dark", "consumables": [ids["brush"], ids["strainer"], ids["water"]], "batteries": [ids["lock"]]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "维护"
    assert result["options"]["theme"] == "dark"
    assert result["options"]["batteries"] == [ids["lock"]]


async def test_report_and_options(hass: HomeAssistant, setup_entities):
    ids, vacuum = setup_entities
    entry = MockConfigEntry(
        domain=DOMAIN, title="家庭维护清单",
        options={"theme": "light", "consumables": [ids["brush"], ids["strainer"], ids["water"]],
                 "batteries": [ids["lock"]], "custom": {}},
    )
    entry.add_to_hass(hass)

    # 基座按名称前缀合并到扫地机；内置寿命换算；电量用设备名
    cards = card_metas(hass, entry.options)
    assert len(cards) == 1 and cards[0].key == vacuum.id
    report = build_report(hass, entry.title, entry.options)
    card = report.cards[0]
    assert card.name == "G20S Ultra" and card.icon == "robot-vacuum"
    assert [(i.label, i.text, i.note) for i in card.rings] == [("主刷", "50%", "剩 150 h"), ("过滤器", "到期", "超 10 次")]
    assert [(f.label, f.note) for f in card.flags] == [("清水箱", "正常")]
    assert [(b.name, b.icon, b.pct) for b in report.batteries] == [("门锁", "lock", 34)]
    assert report.counts() == (1, 1)

    # 没有关键词时按设备里其他实体的域选图标
    other = build_report(hass, entry.title, {**entry.options, "consumables": [ids["heater_filter"]]})
    assert (other.cards[0].icon, other.cards[0].rings[0].text) == ("water-boiler", "15%")
    assert report.dark is False

    # 选项：给卡片设别名
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "customize"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"target": f"card:{vacuum.id}"})
    assert result["step_id"] == "customize_item"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"use_alias": True, "alias": "  "})
    assert result["errors"] == {"alias": "alias_required"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"use_alias": True, "alias": "扫地机"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert build_report(hass, entry.title, entry.options).cards[0].name == "扫地机"

    # 不勾选别名时用默认名
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "customize"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"target": ids["lock"]})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"use_alias": False, "alias": "大门"})
    assert build_report(hass, entry.title, entry.options).batteries[0].name == "门锁"

    # 去掉实体时清理它的自定义项，卡片的保留
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "entities"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"theme": "auto", "consumables": [ids["brush"]], "batteries": []}
    )
    assert set(entry.options["custom"]) == {f"card:{vacuum.id}"}


async def test_camera_image(hass: HomeAssistant, setup_entities):
    ids, _ = setup_entities
    entry = MockConfigEntry(
        domain=DOMAIN, title="家庭维护清单",
        options={"theme": "dark", "consumables": [ids["brush"]], "batteries": [ids["lock"]], "custom": {}},
    )
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    entity_id = er.async_get(hass).async_get_entity_id("camera", DOMAIN, entry.entry_id)
    image = await camera.async_get_image(hass, entity_id)
    assert image.content_type == "image/jpeg"
    assert Image.open(io.BytesIO(image.content)).size == (1280, 720)
    source = await camera.async_get_stream_source(hass, entity_id)
    assert source.startswith("-re -loop 1 -framerate 1 -i ") and source.endswith(f"{entry.entry_id}.jpg")
