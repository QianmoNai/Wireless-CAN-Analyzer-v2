# v2 硬件：ESP32-C5

固件已按立创EDA工程 `无线CAN分析仪v2.eprj2` 的 2026-11-08 最新 main 分支接线适配。仅完成离线构建/主机测试，没有操作实物；工程中的开发板/收发器/屏幕自建符号仍需与实物型号核对。

完整 GPIO、TCA9534、接口针序、上下拉、绑带风险与来源见 [ESP32-C5 板级说明](../docs/ESP32_C5.md)。所有引脚集中于 [`board_pins.h`](../firmware/main/board_pins.h)：CAN1 TX3/RX4、CAN2 TX6/RX7 可配置选择；UART TX11/RX12；I²C SDA0/SCL1；LCD MOSI9/SCLK10/DC8、CS 接地、RESET 经 U6 P3；背光2、蜂鸣器15、BT1=5；拨轮 P0–P2、LED1–4 在 U6 P7–P4，均低有效。

LED/面板默认启用。U2/U3 S 均接 GND，无软件 EN/STB；VCC=5V、VIO=3V3。CN6/CN5 分别是 CAN1/CAN2，1=L、2=H，终端电阻经 SW1/SW2 可选接入。当前 v1 协议一次使用一个本地接口，不混合两个总线的数据。

只读解析工具：[`read-eda-pins.py`](../scripts/read-eda-pins.py)；157 个器件引脚的来源证据：[`v2-schematic-netlist.json`](v2-schematic-netlist.json)。输入先复制临时目录，再只读打开；125 个具名引脚网络与项目内 PCB PAD_NET 相符。该核对不是 PCB/封装/实物验收。

U1 的模块内部 USB/Flash/启动电路没有展开；USB13/14 是芯片固定功能，插座仍需核对。U1.16 3V3 无具名网络、LCD 的部分 GND 焊脚未连接、GPIO2/3/7 绑带和 R3/R16/R17 料号与标值差异均已记录。屏幕控制器/尺寸/偏移与拨轮装配方向待上板确认。

[本机面板](../docs/LOCAL_PANEL.md) 和 [通信指示灯](../docs/STATUS_LED.md) 保留 v1 S3 的设计/实测资料，不能直接套用其 GPIO 表。
