# 家庭维护清单（Home Maintenance）

把家电耗材余量和设备电量汇总成一张图，以**摄像头实体**提供给 Home Assistant，可以接入 HomeKit，在「家庭」App 里像看监控一样查看家里该换什么、该充什么。

| 白天（浅色） | 夜间（深色） |
| --- | --- |
| ![浅色](docs/preview-light.jpg) | ![深色](docs/preview-dark.jpg) |

## 显示内容

- **家电维护**：按设备分卡片，每项耗材一个圆环。
  - 百分比传感器（单位 `%`，或无单位且在 0~100 之间）：直接显示余量。
  - 剩余时长传感器：配置总寿命后按「剩余 ÷ 总寿命」换算成百分比，圆环下方显示「剩 266 h」或「超 6 h」。石头扫地机的主刷、边刷、滤网、传感器、基座过滤器、清洁刷已内置总寿命。
  - 二值传感器（如「软水盐不足」）：on 为不足/异常，off 为充足/正常。同一张卡片里有数值项时，二值项显示为标题栏的状态标签（如扫地机基座的清水箱、脏水箱）。
  - 名称以另一台设备名开头的设备会合并到同一张卡片，例如「G20S Ultra Dock」合并到「G20S Ultra」。
- **设备电量**：按电量从低到高排列。放不下时只显示最低的若干个，最后一格写「另有 N 项」。
- **颜色**：耗材到期为红色，剩余 ≤20% 为黄色；电量 <20% 为红色，20%~40% 为黄色。标题右侧统计「待处理」（红）和「关注」（黄）的项数。
- **背景**：默认按 `sun.sun` 自动切换，日出后浅色、日落后深色；也可以固定深色或浅色。

## 安装

1. 在 HACS（或 Home Assistant 的 Marketplace）里添加自定义仓库 `https://github.com/Kyle0820/ha-home-maintenance`，类别选「Integration」，然后安装。
   也可以手动把 `custom_components/home_maintenance` 复制到配置目录的 `custom_components/` 下。
2. 重启 Home Assistant。
3. 「设置 → 设备与服务 → 添加集成」，搜索「家庭维护清单」，选择耗材实体和电量实体。电量默认勾选所有电量传感器（手机、平板除外）。

## 选项

在集成卡片上点「配置」：

- **选择实体与背景颜色**：随时增删实体。
- **自定义名称、图标与寿命**：选择一张卡片或一个实体：
  - **使用别名 / 别名**：勾选后显示别名，不勾选用默认名。默认名的规则：电量用设备名；耗材用实体名去掉设备名和「剩余时间」「剩余百分比」「不足」之类的后缀；卡片用设备名。
  - **图标**（卡片、电量）：留空时按设备名和设备类型自动选择。
  - **归入卡片**（耗材）：手动指定放进哪张卡片。
  - **总寿命**（数值耗材）：与实体状态同单位。

所有选项在下一次取图时生效，不需要重启。

## 接入 HomeKit

HomeKit 要求摄像头单独配对，桥接模式（HomeKit Bridge）会跳过摄像头，所以需要为它单独开一个**配件模式**的 HomeKit 实例。在 `configuration.yaml`（或 packages）里加：

```yaml
homekit:
  - name: 家庭维护清单
    port: 21067          # 不要与其他 HomeKit 实例重复
    mode: accessory
    filter:
      include_entities:
        - camera.jia_ting_wei_hu_qing_dan   # 换成你的摄像头实体 ID
```

重启后在通知里找到配对码，在「家庭」App 里「添加配件 → 更多选项」添加。打开实时画面时，ffmpeg 以每秒 1 帧循环播放最新渲染的图片。

## 说明

- 图片 1280×720，在 Home Assistant 内用 Pillow 绘制，不依赖外部服务。
- 中文字体是 [Noto Sans SC](https://github.com/notofonts/noto-cjk) 的 GB2312 子集（SIL OFL 1.1），超出 GB2312 的生僻字无法显示，可以用别名替换。图标字体是 [Material Design Icons](https://pictogrammers.com/library/mdi/)（Apache 2.0）。许可证见 `custom_components/home_maintenance/fonts/`。
