# 无线CAN分析仪v2mini 硬件

> **Language.** This note is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [C5 pin guide](../docs/ESP32_C5.md).

最终 GPIO0/1 双键与 GPIO2/7/6/5 灯功能按用户最新 EDA 决定；其余接线依据为 **2026-11-13 20:35:17 +08:00 的 v2mini 复查（ticket 47739）**。

完整 GPIO 表、H1 针序与双键、旧版差异、LED 语义和待确认项见 [ESP32-C5 v2mini 硬件说明](../docs/ESP32_C5.md)。`v2mini-schematic-netlist.json` 是旧审查导出的历史版本，不代表当前 EDA；固件定义以 [board_pins.h](../firmware/main/board_pins.h) 为准。旧 `v2-schematic-netlist.json` 同样仅为历史证据。本次不伪造新网表。

| 外设 | GPIO |
| --- | --- |
| CAN1 TX / RX（U2、CN6） | 3 / 4 |
| CAN2 TX / RX（U3、CN5） | 9 / 10 |
| K1 / K2（低有效到 GND，内部上拉） | 0 / 1 |
| H1 UART1 TX / RX（H1.1 / H1.2） | 11 / 12 |
| CAN1 / CAN2 活动 LED | 2 / 7，高有效；GPIO7 启动后才配置输出 |
| UART 活动 / 设置 LED | 6 / 5，高有效 |
| WS2812 DIN | 15 |
| 3 kHz 无源蜂鸣器 PWMb | 8 |

当前 EDA 唯一串口连接器为 H1：H1.1=TX（GPIO11）、H1.2=RX（GPIO12），使用 UART1。GPIO0/1 接 K1/K2；K1/K2 推荐各加 10kΩ 上拉至 3V3、100nF 至 GND。SW1/SW2 是 120Ω 硬件终端开关。没有 LCD、TCA9534、背光。旧审查数据中的 H2 UART 编号属于历史版本。

当前 EDA 复查已确认 U1.12/GPIO2=LED-C1、U1.4/GPIO8=PWMb；仓库旧网表中的 PAD_NET 差异仅是历史证据，不代表当前 EDA。本次没有更改 EDA 文件，也未验收 PCB/装配/实物；当前 PCB 信号布线仍需单独完成并检查。模块内部 USB、UART0 桥和 BOOT 电路没有展开，不能推断连接。

EDA 最新分配为 GPIO2=LED-C1、GPIO7=LED-C2（CAN2）、GPIO6=LED-U（UART）、GPIO5=LED-S（设置）。GPIO7 保留 1kΩ/LED 到 GND，启动后才作输出，外部负载对绑带的影响需实测。GPIO0/1 移除 UART，新增两颗按键；同步原理图、PCB 与丝印。
