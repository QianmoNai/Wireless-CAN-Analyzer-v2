# 电机型号目录（经典 CAN 反馈监控）

> **Language.** This guide is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Index](README.md).

张大头 Emm42 V5.0、X42S（Emm / X 固件）在 [UART 串口页面](UART.md#张大头电机) 选择型号和地址。下表仅列 CAN 设备。

保留 M3508/C620、M2006/C610、GM6020、DM4310、自定义达妙及 DM-IMU-L1。新增大疆 GM3510 和下列达妙 SDK 预设，均用于经典 CAN 状态监控，不增加运动控制功能。

| 新增达妙型号/版本 | P_MAX（rad） | V_MAX（rad/s） | T_MAX（N·m） |
|---|---:|---:|---:|
| DM4310 48V | 12.5 | 50 | 10 |
| DM4340 | 12.5 | 10 | 28 |
| DM4340 48V | 12.5 | 10 | 28 |
| DM6006 | 12.5 | 45 | 20 |
| DM8006 | 12.5 | 45 | 40 |
| DM8009 | 12.5 | 45 | 54 |
| DM10010L | 12.5 | 25 | 200 |
| DM10010 | 12.5 | 20 | 200 |
| DM-H3510 | 12.5 | 280 | 1 |
| DM-H6215 | 12.5 | 45 | 10 |
| DM-G6220 | 12.5 | 45 | 10 |
| DM-JH11 | 12.5 | 10 | 12 |
| DM6248P | 12.566 | 20 | 120 |
| DM3507 | 12.566 | 50 | 5 |

预设来自[达妙官方 motor-sdk / DM_CAN.py](https://github.com/dmBots/motor-sdk/blob/HEAD/Python%E4%BE%8B%E7%A8%8B/u2can/DM_CAN.py) 的 Limit_Param 表。它们是解码范围，不是额定输出性能；不同固件、电压版本及用户参数可有差异，请在添加/编辑中的高级量程设置核对实际 P_MAX/V_MAX/T_MAX。已有配置不自动覆盖。未将名字相近的 P/L/电压变体当成同一个型号。

GM3510 根据[大疆官方使用说明书](https://rm-static.djicdn.com/tem/GM3510%20%E7%9B%B4%E6%B5%81%E6%97%A0%E5%88%B7%E7%94%B5%E6%9C%BA%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%E4%B9%A6.pdf)单独解码：ID 1–3，默认反馈 0x204+ID，前两字节机械角度、随后两字节实际输出转矩，其他字节保留。当前显示 raw 原始值；手册未在此处明确换算系数，因此不猜测 N·m 或角度换算。不显示速度和温度曲线。其 ID 地址组与 GM6020 共用，配置检查会阻止重复编号或反馈地址。

历史 App 1.18.0 验证记录：新增型号量程极值解码、配置往返、GM3510 有符号转矩/保留字节/编号边界、型号切换、详情显示与既有电机监控回归测试通过，APK 构建并验签通过。未做新增型号实机测试。当时新增型号仅涉及客户端；2026-12-04 的参数分类修复同时修改固件首页/详情路径，需要配套固件才能修复旧摘要。IMU 原要求为 1.17.0 或更新固件。

历史目录记录（不是本轮重新下载原文件）：核对日期2026-10-02。SDK tree SHA：0b2ede457bdbf0882e29ab9958ab8fda047b7f4a；本次读取 DM_CAN.py SHA256：6e9f4b6fb639ff2d5ebeb426d61b0af70c9146d47a05c0f57d034b94cc522e1d。

## 2026-12-04 量程来源与冲突保留

15个定名预设沿用 motor-sdk 的 `Limit_Param` 表；历史版本标识为 `0b2ede457bdbf0882e29ab9958ab8fda047b7f4a`，本轮使用上轮保存的官方文本摘录复核，不声称这是最新远端提交。DM4310 基础预设仍为12.5 / 30 / 10；自定义达妙需手填正数 P/V/T。

| 型号 | 保留的 P/V/T 默认值 | 另一官方 SocketCAN 例程值 | 处理 |
| --- | --- | --- | --- |
| DM4340 48V | 12.5 / 10 / 28 | 12.5 / 20 / 28 | 不改默认值，核实驱动实际 V_MAX |
| DM6006 | 12.5 / 45 / 20 | 12.5 / 45 / 12 | 不改默认值，核实驱动实际 T_MAX |
| DM8006 | 12.5 / 45 / 40 | 12.5 / 45 / 20 | 不改默认值，核实驱动实际 T_MAX |

请用对应驱动版本的厂家工具/资料确认 PMAX、VMAX、TMAX，并在高级量程中手填；没有实机参数前不能从型号名选择唯一正确值。软件不自动读回或覆盖这些量程，已有手填配置保留。量程不是额定能力或安全工作上限。

当前监控、主动查询、通用手动 CAN/FD 发送和历史固件控制入口的区别见 [协议与能力边界](MOTOR_PROTOCOLS.md)。GM3510 的 signed16 转矩沿用现有实现，历史软件测试通过不等于厂家符号/物理比例已证实；本轮未改温度/错误码、DJI 电流换算或 FD 电机解码。

## 2026-12-08 补充 DM-H6215 / DM-G6220 与未覆盖型号

补齐 motor-sdk `Limit_Param` 表零基索引 10、11 的两项（第 11、12 个条目），即 SDK 15 个 `DM_Motor_Type` 已全部有预设。两行量程都是 12.5 / 45 / 10。SDK 枚举写作 `DMH6215` / `DMG6220`，同表注释却写作 `DMG6215` / `DMH6220`；两行数值相同，所以名字对调不影响解码范围，界面按枚举名显示。核对的是 [DM_CAN.py 固定提交 0b2ede4](https://github.com/dmBots/motor-sdk/blob/0b2ede457bdbf0882e29ab9958ab8fda047b7f4a/Python%E4%BE%8B%E7%A8%8B/u2can/DM_CAN.py)，2026-12-08 读取的默认分支内容与之相同。

两款的反馈帧布局（D0 = ID | ERR<<4，16 位位置，12 位速度/扭矩，T_MOS，T_Rotor）及经典 CAN 标准帧依据第三方转载的厂家说明书译文：[DM-H6215 V1.0](https://wiki.aifitlab.com/damiao-docs/dm-h6215-v10-motor-instruction-manual)、[DM-G6220](https://wiki.aifitlab.com/damiao-docs/dm-g6220-motor-instruction-manual)。两份说明书都没有写默认 PMAX/VMAX/TMAX，只说可由上位机配置，因此仍以 SDK 表为准；不是官方原 PDF，未做实机测试。

下列型号出现在[达妙官网关节电机目录](https://www.mdmbot.com/index.php?c=category&id=22)，但不在 SDK 量程表中，产品页也未给出默认映射范围，**本轮不加预设**，请选“达妙其他型号 · 自定义量程”并按调试工具读出的值填写：

| 型号 | 说明 |
|---|---|
| DM-J4310M-2EC、DM-J4310P-2EC、DM-J6216L-2EC、DM-J8520P-2EC、DM-J8009P-2EC | 未找到默认量程 |
| DM-J6216P-2EC | [官网产品页](https://www.mdmbot.com/index.php?c=show&id=144)写明支持 CAN FD（最高 5 Mbps）。同系列 [DM-J4310P 转载说明书](https://wiki.aifitlab.com/damiao-docs/dm-j4310p-2ec-v11-motor-instruction-manual)写明波特率高于 1 Mbps 时反馈改为 FD 帧；J6216P 本身未找到这条说明，按同系列行为推测。当前电机解码只处理经典 CAN |
| DM-J10422P-2EC | [第三方转载说明书译文](https://wiki.aifitlab.com/damiao-docs/dm-j10422p-2ec-v11-motor-instruction-manual)写 MIT 预设 ±12.566 / ±20 / ±500，非官方表格，未采纳为预设 |

另一个来源冲突：[Seeed 达妙 43 系列文档](https://wiki.seeedstudio.com/cn/damiao_series/)写 J4340 默认 VMAX 为 8，SDK 为 10。按本目录既有规则不改默认值，请核实驱动实际配置。
