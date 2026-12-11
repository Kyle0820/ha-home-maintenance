"""维护清单摄像头：每次取图时读取所选实体，画成一张 JPEG。"""
from __future__ import annotations

import os
from pathlib import Path

from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .collect import build_report
from .const import DOMAIN
from .model import Report
from .render import preload, render_report


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    await hass.async_add_executor_job(preload)
    async_add_entities([MaintenanceCamera(hass, entry)])


class MaintenanceCamera(Camera):
    """把家电耗材与设备电量画成一张图的虚拟摄像头。"""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__()
        self._entry = entry
        self.content_type = "image/jpeg"
        self._attr_unique_id = entry.entry_id
        self._attr_brand = "Home Maintenance"
        self._attr_model = "维护清单"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Home Maintenance",
            model="维护清单摄像头",
            entry_type=DeviceEntryType.SERVICE,
        )
        self._cache_key: Report | None = None
        self._cache: bytes | None = None
        self._snapshot = Path(hass.config.path(".cache", DOMAIN, f"{entry.entry_id}.jpg"))

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        report = build_report(self.hass, self._entry.title, self._entry.options)
        if report != self._cache_key or self._cache is None:
            self._cache = await self.hass.async_add_executor_job(self._render_and_save, report)
            self._cache_key = report
        return self._cache

    def _render_and_save(self, report: Report) -> bytes:
        image = render_report(report)
        # HomeKit 直播由 ffmpeg 循环读取这张图，原子替换避免读到半张
        self._snapshot.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._snapshot.with_suffix(".tmp")
        tmp.write_bytes(image)
        os.replace(tmp, self._snapshot)
        return image

    async def stream_source(self) -> str | None:
        """HomeKit 直播：ffmpeg 以 1 帧/秒循环读取最新渲染的图片。

        不声明 STREAM 能力，HA 前端仍用静态图刷新，只有 HomeKit 会走这里。
        """
        await self.async_camera_image()
        return f"-re -loop 1 -framerate 1 -i {self._snapshot}"
