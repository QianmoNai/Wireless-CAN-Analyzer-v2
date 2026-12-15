# Documentation

[English overview](../README.md) · [中文总览](../README.zh-CN.md)

GitHub shows [README.md](../README.md) by default. This directory keeps the existing Chinese topic guides. The English table is the map; open a file for the full text. Desktop and Android usage notes stay in [desktop/README.md](../desktop/README.md) and [android/README.md](../android/README.md).

## English map

### Hardware and firmware

| Guide | What it covers |
| --- | --- |
| [ESP32_C5.md](ESP32_C5.md) | v2mini wiring, pins, keys, and how to build the C5 firmware |
| [OTA.md](OTA.md) | First USB migration onto the C5 partition table, then Wi-Fi application OTA |
| [APP_UPDATE.md](APP_UPDATE.md) | Manual update of the desktop and Android apps from GitHub Releases or a local package |
| [STATUS_LED.md](STATUS_LED.md) | v2mini LEDs, WS2812, and buzzer |
| [DUAL_CAN.md](DUAL_CAN.md) | Two-device ESP-NOW bridge for CAN or UART |
| [LOCAL_PANEL.md](LOCAL_PANEL.md) | On-device screen used by the historical / S3 build. Not the v2mini board |

### Links

| Guide | What it covers |
| --- | --- |
| [WIFI.md](WIFI.md) | BLE provisioning and the TLS LAN session |
| [WIFI_PROVISION.md](WIFI_PROVISION.md) | Linux terminal provisioner kept for the older bench. Not the general C5 entry |
| [WIFI_HOTSPOT.md](WIFI_HOTSPOT.md) | Temporary host hotspot used by an old bench. Pairing steps do not apply to current C5 firmware |
| [USB.md](USB.md) | Native USB. In-app remote settings change CAN/UART and baud only. `scripts/serial-settings.py` can also set the link mode |
| [UART.md](UART.md) | External 3.3 V UART wiring and the byte view |
| [V2_HOSTS.md](V2_HOSTS.md) | How firmware, Android, and desktop fit together, and what is still unverified on C5 |

### Protocol

| Guide | What it covers |
| --- | --- |
| [PROTOCOL.md](PROTOCOL.md) | 20-byte packets, subscriptions, and the settings command |
| [MOTOR_PROTOCOLS.md](MOTOR_PROTOCOLS.md) | Feedback monitoring, polling, and what the UI will not command |
| [MOTOR_CATALOG.md](MOTOR_CATALOG.md) | Motor models and decode ranges |
| [DM_IMU_L1.md](DM_IMU_L1.md) | Damiao DM-IMU-L1 CAN monitoring |

### Benches and stress tests

Host commands: [tests/README.md](../tests/README.md). Script groups: [scripts/README.md](../scripts/README.md).

| Guide | What it covers |
| --- | --- |
| [AUTONOMOUS_TESTING.md](AUTONOMOUS_TESTING.md) | CAN-mode bench that runs without a person at the keyboard |
| [CAN_HIGH_LOAD.md](CAN_HIGH_LOAD.md) | High CAN load: how it was measured, and the limits |
| [BLE-STRESS.md](BLE-STRESS.md) | BLE stress runs and diagnostics |
| [SERIAL_STRESS.md](SERIAL_STRESS.md) | Repeatable USB / UART stress |
| [VALIDATION.md](VALIDATION.md) | Checks recorded for the first source release |

### Performance notes and Wi-Fi UART measurements

| Guide | What it covers |
| --- | --- |
| [PERFORMANCE.md](PERFORMANCE.md) | Performance changes and the measurement log |
| [WIFI_UART_DIAGNOSTICS.md](WIFI_UART_DIAGNOSTICS.md) | Layered Wi-Fi UART diagnostics (P0) and TCP_NODELAY (P1) |
| [WIFI_UART_DIAG_MEASUREMENT.md](WIFI_UART_DIAG_MEASUREMENT.md) | P0+P1 remeasure on hardware |
| [WIFI_UART_AB.md](WIFI_UART_AB.md) | P0-only versus P0+P1 |
| [WIFI_UART_P5.md](WIFI_UART_P5.md) | P5 single-factor comparison |

### Release and dependencies

| Guide | What it covers |
| --- | --- |
| [RELEASING.md](RELEASING.md) | What a full suite release must attach |
| [releases/](releases/) | Notes from past suite releases |
| [DEPENDENCIES.md](DEPENDENCIES.md) | Where toolchains and protocol references come from |
| [AGENT_RELAY.md](AGENT_RELAY.md) | Multi-AI PR relay workflow and stage transitions |

### Images

`assets/` holds images used by the docs: the historical banner `assets/hero.svg`, `assets/device/` real hardware photos, `assets/android/` phone screenshots, `assets/desktop/` desktop screenshots from `python desktop/main.py --smoke`, `assets/ui-polish/` before/after theme shots, and `assets/local-panel/` previews of the screened build from `scripts/render-panel-*.py`.

## 中文索引

本目录按主题收录 CAN Scope v2 的说明文档。用户入门先看 [英文总览](../README.md) 或 [中文总览](../README.zh-CN.md)。桌面端和 Android 的使用说明在 [desktop/README.md](../desktop/README.md) 与 [android/README.md](../android/README.md)。

## 硬件与固件

| 文档 | 内容 |
| --- | --- |
| [ESP32_C5.md](ESP32_C5.md) | v2mini（ESP32-C5）硬件接线、引脚与固件构建 |
| [OTA.md](OTA.md) | Wi-Fi OTA 升级与首次迁移 |
| [APP_UPDATE.md](APP_UPDATE.md) | 桌面端与 Android App 手动升级（GitHub Release 或本地安装包） |
| [STATUS_LED.md](STATUS_LED.md) | v2mini 指示灯与蜂鸣器 |
| [DUAL_CAN.md](DUAL_CAN.md) | 两台设备 ESP-NOW 双机转发 |
| [LOCAL_PANEL.md](LOCAL_PANEL.md) | 历史 / S3 带屏版本的本机面板（不适用于 v2mini） |

## 连接方式

| 文档 | 内容 |
| --- | --- |
| [WIFI.md](WIFI.md) | BLE / 局域网通信 |
| [WIFI_PROVISION.md](WIFI_PROVISION.md) | Linux 终端 Wi-Fi 配网 |
| [WIFI_HOTSPOT.md](WIFI_HOTSPOT.md) | 临时热点测试（Arch/Linux） |
| [USB.md](USB.md) | USB 直连。应用内远程设置只改 CAN/UART 与波特率；`scripts/serial-settings.py` 仍可设置通信模式 |
| [UART.md](UART.md) | 外部单片机串口接线与数据收发 |
| [V2_HOSTS.md](V2_HOSTS.md) | v2 三端（固件 / Android / 桌面）适配说明 |

## 协议

| 文档 | 内容 |
| --- | --- |
| [PROTOCOL.md](PROTOCOL.md) | 数据包、订阅与设置字段 |
| [MOTOR_PROTOCOLS.md](MOTOR_PROTOCOLS.md) | 电机反馈监控、查询与发送边界 |
| [MOTOR_CATALOG.md](MOTOR_CATALOG.md) | 电机型号目录 |
| [DM_IMU_L1.md](DM_IMU_L1.md) | 达妙 DM-IMU-L1 CAN 监控 |

## 测试台架与压力测试

主机测试入口和命令见 [tests/README.md](../tests/README.md)，脚本分类见 [scripts/README.md](../scripts/README.md)。

| 文档 | 内容 |
| --- | --- |
| [AUTONOMOUS_TESTING.md](AUTONOMOUS_TESTING.md) | CAN 模式自主测试台架 |
| [CAN_HIGH_LOAD.md](CAN_HIGH_LOAD.md) | CAN 高负载测试和使用边界 |
| [BLE-STRESS.md](BLE-STRESS.md) | BLE 传输压力测试与诊断 |
| [SERIAL_STRESS.md](SERIAL_STRESS.md) | USB / UART 可重复压力测试 |
| [VALIDATION.md](VALIDATION.md) | 首次源码发布验证 |

## 性能与 Wi-Fi UART 测量记录

| 文档 | 内容 |
| --- | --- |
| [PERFORMANCE.md](PERFORMANCE.md) | 性能调整与测量总记录 |
| [WIFI_UART_DIAGNOSTICS.md](WIFI_UART_DIAGNOSTICS.md) | Wi-Fi UART 分层诊断（P0）与 TCP_NODELAY（P1） |
| [WIFI_UART_DIAG_MEASUREMENT.md](WIFI_UART_DIAG_MEASUREMENT.md) | P0＋P1 实体复测 |
| [WIFI_UART_AB.md](WIFI_UART_AB.md) | P0-only / P0＋P1 对照 |
| [WIFI_UART_P5.md](WIFI_UART_P5.md) | P5 单因素对照 |

## 发行与依赖

| 文档 | 内容 |
| --- | --- |
| [RELEASING.md](RELEASING.md) | Release 交付要求 |
| [releases/](releases/) | 历次套件发布说明 |
| [DEPENDENCIES.md](DEPENDENCIES.md) | 依赖与协议来源 |
| [AGENT_RELAY.md](AGENT_RELAY.md) | 多 AI 接力 PR 协作流程说明 |

## 图片资源

`assets/` 存放文档引用的图片：根目录 README 用的历史横幅 `assets/hero.svg`，`assets/device/` 为实机照片，`assets/android/` 为 Android App 截图，`assets/desktop/` 为桌面端截图（由 `python desktop/main.py --smoke` 生成），`assets/ui-polish/` 为界面美化与主题功能的前后对比图，`assets/local-panel/` 为带屏版本面板的预览图、动画和页面计时 CSV（由 `scripts/render-panel-*.py` 生成）。
