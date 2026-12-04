# 文档索引

本目录按主题收录 CAN Scope v2 的说明文档。用户入门先看根目录 [README](../README.md)，桌面端和 Android 各自的使用说明在 [desktop/README.md](../desktop/README.md) 与 [android/README.md](../android/README.md)。

## 硬件与固件

| 文档 | 内容 |
| --- | --- |
| [ESP32_C5.md](ESP32_C5.md) | v2mini（ESP32-C5）硬件接线、引脚与固件构建 |
| [OTA.md](OTA.md) | Wi-Fi OTA 升级与首次迁移 |
| [STATUS_LED.md](STATUS_LED.md) | v2mini 指示灯与蜂鸣器 |
| [DUAL_CAN.md](DUAL_CAN.md) | 两台设备 ESP-NOW 双机转发 |
| [LOCAL_PANEL.md](LOCAL_PANEL.md) | 历史 / S3 带屏版本的本机面板（不适用于 v2mini） |

## 连接方式

| 文档 | 内容 |
| --- | --- |
| [WIFI.md](WIFI.md) | BLE / 局域网通信 |
| [WIFI_PROVISION.md](WIFI_PROVISION.md) | Linux 终端 Wi-Fi 配网 |
| [WIFI_HOTSPOT.md](WIFI_HOTSPOT.md) | 临时热点测试（Arch/Linux） |
| [USB.md](USB.md) | USB 直连与远程设置 |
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

## 图片资源

`assets/` 存放文档引用的图片：根目录 README 用的横幅，`assets/android/` 为 Android App 截图，`assets/desktop/` 为桌面端截图（由 `python desktop/main.py --smoke` 生成），`assets/ui-polish/` 为界面美化与主题功能的前后对比图，`assets/local-panel/` 为带屏版本面板的预览图、动画和页面计时 CSV（由 `scripts/render-panel-*.py` 生成）。
