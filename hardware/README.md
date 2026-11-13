# 无线CAN分析仪v2mini 硬件

最终 GPIO0/1 双键与 GPIO5/7 灯功能按用户最新 EDA 决定；其余接线依据为 **2026-11-13 18:05:01 +08:00 的 v2mini 复查（ticket 46528）**。

完整 GPIO 表、H2 针序与双键、旧版差异、LED 语义和待确认项见 [ESP32-C5 v2mini 硬件说明](../docs/ESP32_C5.md)。机器可检查的引脚证据为 [v2mini-schematic-netlist.json](v2mini-schematic-netlist.json)，固件定义为 [board_pins.h](../firmware/main/board_pins.h)。旧 `v2-schematic-netlist.json` 仅为旧 v2 历史证据。

| 外设 | GPIO |
| --- | --- |
| CAN1 TX / RX（U2、CN6） | 3 / 4 |
| CAN2 TX / RX（U3、CN5） | 9 / 10 |
| K1 / K2（低有效到 GND，内部上拉） | 0 / 1 |
| H2 UART TX / RX（H2.4 / H2.3） | 11 / 12 |
| CAN1 / CAN2 活动 LED | 2 / 7，高有效；GPIO7 启动后才配置输出 |
| UART 活动 / 设置 LED | 6 / 5，高有效 |
| WS2812 DIN | 15 |
| 3 kHz 无源蜂鸣器 PWMb | 8 |

H1 UART 移除。H2.1=3V3、H2.2=GND。K1/K2 推荐各加 10kΩ 上拉至 3V3、100nF 至 GND。SW1/SW2 是 120Ω 硬件终端开关。没有 LCD、TCA9534、背光。

**PCB PAD_NET 仍将 U1.12/GPIO2 和 U1.4/GPIO8 的 LED-C1 / PWMb 对调**。软件按最终用户分配适配；本次没有更改 EDA 文件，也未验收 PCB/装配/实物。模块内部 USB、UART0 桥和 BOOT 电路没有展开，不能推断连接。

EDA 最新分配为 GPIO2=LED-C1、GPIO7=LED-C2（CAN2）、GPIO6=LED-U（UART）、GPIO5=LED-S（设置）。GPIO7 保留 1kΩ/LED 到 GND，启动后才作输出，外部负载对绑带的影响需实测。GPIO0/1 移除 UART，新增两颗按键；同步原理图、PCB 与丝印。
