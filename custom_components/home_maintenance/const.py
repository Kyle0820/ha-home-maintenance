"""Constants for 家庭维护清单 (Home Maintenance)."""
from __future__ import annotations

DOMAIN = "home_maintenance"
DEFAULT_TITLE = "家庭维护清单"

# 选项键名
CONF_THEME = "theme"
CONF_CONSUMABLES = "consumables"
CONF_BATTERIES = "batteries"
CONF_CUSTOM = "custom"

# custom[<entity_id> 或 card:<key>] 里的键名
CONF_USE_ALIAS = "use_alias"
CONF_ALIAS = "alias"
CONF_ICON = "icon"
CONF_GROUP = "group"
CONF_LIFE = "life"

CARD_PREFIX = "card:"
GROUP_AUTO = "auto"

THEME_AUTO = "auto"
THEME_DARK = "dark"
THEME_LIGHT = "light"
THEMES = [THEME_AUTO, THEME_DARK, THEME_LIGHT]

# 已知耗材的总寿命：translation_key → (寿命, 显示单位)。
# 寿命与实体状态同单位（小时）；石头的基座过滤器、清洁刷实际按次数计。
KNOWN_LIFE: dict[tuple[str, str], tuple[float, str]] = {
    ("roborock", "main_brush_time_left"): (300, "h"),
    ("roborock", "side_brush_time_left"): (200, "h"),
    ("roborock", "filter_time_left"): (150, "h"),
    ("roborock", "sensor_time_left"): (30, "h"),
    ("roborock", "strainer_time_left"): (150, "次"),
    ("roborock", "cleaning_brush_time_left"): (300, "次"),
}
