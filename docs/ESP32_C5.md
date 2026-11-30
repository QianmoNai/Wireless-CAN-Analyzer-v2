# ESP32-C5 v2mini 硬件与构建

当前目标是 **无线CAN分析仪v2mini，软件 2.0.4**。接线以用户最新双键/LED EDA 分配为准，其余依据为 **2026-11-13 20:35:17 +08:00** 的复查结果；不沿用旧 v2 的 LCD/TCA9534 接线。

## 来源与一致性

原工程保持只读；本次固件按复查报告中的最新 EDA 副本调整，未修改 EDA 工程或仓库网表证据。报告记录的原理图 ticket 为 **47739**，更新时间为 **2026-11-13 20:35:17 +08:00**。仓库中的 `hardware/v2mini-schematic-netlist.json` 是旧审查导出的历史版本，不代表当前 EDA，也不用于伪造当前网表。

当前 EDA 复查已确认 U1.12/GPIO2=LED-C1、U1.4/GPIO8=PWMb，且 GPIO5/7 的 LED 功能为 LED-S/LED-C2。仓库历史网表仍保留旧的 PCB/LED 证据，不能代表当前 EDA；当前 PCB 有效信号布线仍未由该复查证明完成，也不代表 PCB 可投板。

```bash
"$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin/python" scripts/read-eda-pins.py \
  /tmp/v2mini-schematic-readonly-copy.eprj2 hardware/v2mini-schematic-netlist.json
```

## 最终引脚

GPIO 为芯片编号，U1.n 为自建 ESPC5_mini 模块排针编号。唯一软件定义是 [`board_pins.h`](../firmware/main/board_pins.h)。

| 网络 | GPIO | U1 脚 | 外部连接 / 电平 |
| --- | ---: | ---: | --- |
| CAN1TX | 3 | 13 | U2.3 CTX，低显性、高隐性 |
| CAN1RX | 4 | 14 | U2.4 CRX |
| CAN2TX | 9 | 5 | U3.3 CTX，低显性、高隐性 |
| CAN2RX | 10 | 6 | U3.4 CRX |
| K1（原 TX1） | 0 | 10 | 按键到 GND，低有效，内部上拉 |
| K2（原 RX1） | 1 | 11 | 按键到 GND，低有效，内部上拉 |
| TX2 | 11 | 8（TX11） | H1.1，UART1 输出；也为芯片默认 UART0 TX 引脚 |
| RX2 | 12 | 7（RX12） | H1.2，UART1 输入；也为芯片默认 UART0 RX 引脚 |
| LED-C1 | 2 | 12 | R4 1kΩ → LED1.A，LED1.K → GND，高亮 |
| LED-C2（网络 LED-C2） | 7 | 3 | R5 1kΩ → LED2.A，LED2.K → GND，CAN2 活动，高有效；启动后才配置输出 |
| LED-U（网络 LED-U） | 6 | 2 | R6 1kΩ → LED3.A，LED3.K → GND，H1 UART1 活动，高有效 |
| LED-S（网络 LED-S） | 5 | 1 | R7 1kΩ → LED4.A，LED4.K → GND，设置状态，高有效 |
| PWMb | 8 | 4 | Q2 AO3400A 栅极，R3 10kΩ 下拉，3 kHz 无源蜂鸣器 |
| WS2812 | 15 | 9 | U4.4 DIN，U4.1=5V、U4.3=GND；DOUT 未连接 |
| USB D− / D+ | 13 / 14 | 未展开 | 芯片固定功能，保留给原生 USB CUSB；模块内部接线未画 |
| RST | 非 GPIO | 15 | 模块复位网络，未画外接按钮 |
| 5V / GND | 非 GPIO | 18 / 17 | 电源 |
| U1 的 3V3 | 非 GPIO | 16 | 短线无具名网络，图上 NC；外设 3V3 由 U9 提供 |

当前 EDA 唯一串口连接器为 H1：H1.1=TX2（GPIO11）、H1.2=RX2（GPIO12），使用 UART1；GPIO0/1 仅接 K1/K2，不再作为外部 UART。K1/K2 各推荐外接 10kΩ 上拉到 3V3、100nF 到 GND；按键另一端接 GND。外部 TX 接本板 RX，外部 RX 接本板 TX，共地。旧审查中出现的 H2 UART 编号仅属于历史版本。

U2=CAN1→CN6（2=CANH、1=CANL），U3=CAN2→CN5（2=CANH、1=CANL）。用户确认收发器为 TJA1051T/3，VCC=5V、VIO=3V3、S=GND；不分配软件 STB/EN。SW1/SW2 分别控制 120Ω 终端，仅为硬件开关。

图中没有独立名为 `TX` / `RX` 的网络；`TX11` / `RX12` 是 U1 的引脚名称，实际网络是 TX2/RX2。不能从该符号断定其内部接了 USB-UART 桥。GPIO13/14 原生 USB 与 UART0 也不是同一接口。模块 ROM 的早期 UART 输出、可能板载桥与 H1 争用需要实板确认。

## 与旧 v2 的逐项差异

| 旧功能 / GPIO | v2mini |
| --- | --- |
| CAN1 TX/RX 3/4 | 不变 |
| CAN2 TX/RX 6/7 | 改为 9/10 |
| 旧版 H2 UART TX/RX 11/12 | 当前 v2mini EDA 为 H1.1/H1.2；固件使用 UART1 |
| I²C SDA/SCL 0/1 | 删除；改为 K1/K2 |
| 背光 PWMs 2 | 删除；改为 LED-C1 |
| BT1 5 | 改为设置状态灯（网络 LED-S） |
| LCD D/C 8 | 删除；改为 PWMb |
| LCD MOSI/SCLK 9/10 | 删除；改为 CAN2 TX/RX |
| 蜂鸣器 PWMb 15、有源/DC 驱动 | 改为 GPIO8、3 kHz 无源 PWM；15 改为 WS2812 |
| U6 P7 通信灯（低有效） | 删除 TCA9534；四路 GPIO 灯高有效 |
| 旧版 GPIO5/7 语义 | 2.0.4 固定为 GPIO5=LED-S（设置）、GPIO7=LED-C2（CAN2）；GPIO7 保留启动绑带安全处理 |
| LCD CS、RESET、TCA P0–P2 按键 | 旧面板删除；新 K1/K2 使用 GPIO0/1 独立任务 |
| USB13/14、无 STB、RST、电源脚 | 保留；模块内部未展开的部分仍未确认 |

删除 `board_io.c/.h`。C5 不编译 `board_ui*`、字体、渲染、动画、背光，也不依赖 LCD/SPI/I²C 驱动。S3 的旧面板是独立兼容路径。将共用 NVS 编解码拆入 `settings_model.c/.h`，保留旧 `local_panel/settings` 键及无效于新板的旧亮度/旋转位，避免破坏已保存的通信模式与波特率；它们不再驱动 C5 硬件。

## 状态灯与蜂鸣器

三颗活动灯为 CAN1 GPIO2、CAN2 GPIO7、H1 UART1 GPIO6，实际 RX/硬件 TX 完成后高亮 50 ms。GPIO5 为设置状态灯；GPIO7 涉及启动绑带，仍由状态任务在启动完成后配置为输出，保留原 1kΩ + LED 到 GND 的负载。WS2812 和蜂鸣器细节见 [状态指示](STATUS_LED.md)。

## 两个按键与安全配对

动作配置集中在 `firmware/main/board_keys.c` 的 `bindings` 表。每 10 ms 采样，30 ms 去抖；短按在释放时触发，长按达到阈值只触发一次，释放后不再触发短按；开机按住必须先松开。

| 按键 | 长按约 1 秒 |
| --- | --- |
| K1 GPIO0 | BLE → Wi-Fi → USB → 设备 A（绿）→ 设备 B（黄）→ BLE |
| K2 GPIO1 | 切换 CAN / UART |
| K1 和 K2 同时按住 | 切换静音 |

每次长按切换一档，松开后可再次长按。v2mini 2.0.11 在设备 A/B 模式下支持编号直连。短按 K2 预选编号，短按 K1 保存。LED-S 闪几次就是几号。两台分别选为 A、B，保存相同编号后自动连接，重启后恢复。详细步骤见[双机编号直连](DUAL_CAN.md#v2mini-编号直连)。

### 双键确认 BLE 配对（候选固件）

1. 在 CAN-Scope 通过 BLE 连接目标 v2mini。新主机未完成安全配对时，设备的 WS2812 会蓝色快闪，最多等待 60 秒。已认证绑定的主机正常重连。
2. 保持 BLE 连接，用数据线连接同一台设备的原生 USB 口，再运行 Windows 配对助手。把下面的端口和 BLE 地址替换为实际值。USB 管理口用于核对设备并读取临时配对码。

   ```powershell
   desktop\.venv\Scripts\python.exe -B scripts\ble-pair-windows.py --port COM7 --address 02:00:00:00:00:02
   ```

3. 助手提示后，同时短按 K1 和 K2，再松开两键。短按只授权当前连接，灯光随后恢复。Windows 使用临时六位码完成安全配对，配对码只在本机内存中处理。完成后在 CAN-Scope 点「Wi-Fi 配置 → 读取状态」验证。快闪超时后可断开并重新连接再试。

USB 直连和局域网 Wi‑Fi 使用同一套本地确认。USB 的 HELLO 或 Wi‑Fi/TLS 的设备令牌验证通过后，设备才开始 WS2812 快闪；CAN-Scope 显示提示时同时短按 K1 和 K2，再松开两键。确认前不会接受 CAN、UART、配网或远程设置写入。Wi‑Fi OTA 在镜像头校验后等待确认，已有 OTA 数据格式不变。

### 原有配对流程

首次 BLE 配对由物理 USB 或已认证主机开启授权窗口。通过独立 USB 桌面配对码窗口或已有认证 BLE/TLS 主机“读取当前配对码”（`0x1f` op2，USB 状态查询亦可）取码，手机在系统蓝牙框输入。未认证 BLE 不能读取；不用固定 PIN、Just Works 或无屏数字比较。窗口关闭/超时/配对完成即失效，不落盘、不打印。**只有手机而无 USB/已有认证主机时，首次配对仍无法完成**；按键不能显示六位码。Android 尚无 USB OTG 设置支持。

USB 首次取码：关闭主应用/其他 USB 占用程序，运行以下窗口（`--port` 替换为实际原生 USB 路径）。该工具只发物理 USB 管理查询，不切 USB 模式、不发 HELLO、不配对、不打印或保存临时码；关闭/过期后清除显示。主应用的常规 USB 数据连接要求 USB 模式，不适用于同时保持 BLE 首次配对。

```bash
"$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin/python" scripts/usb-pairing-display.py --port /dev/ttyACM0
```

## CAN 与 UART 范围

双 CAN 和现有 CAN FD 代码保留。`CAN_LOCAL_PORT` 仅选择旧单路协议入口默认通道。无线协议仍为 v1，type28 schema 2 的硬件档案 **2.1** 表示 v2mini，固件版本 **2.0.4**；旧 2.0 档案仍使用旧接线。身份事件在 UART 模式也每秒发送。

UART 始终使用 H1：TX GPIO11、RX GPIO12，通过 UART1 外设 GPIO matrix 路由。保持单流 v1、type20 完成语义及双设备无线 UART 行为，不增加端口选择协议。

Android / Desktop 的“设备设置 → 远程设置”可读取/保存通信模式、CAN/UART 选择和波特率，复用原 `0x19` / type22。切换通信方式可能断线；首次配置可用现有 USB 引导流程和 USB 配对码查询，见 [USB](USB.md)。旧固件不回复时界面不报告成功。

## 构建与验证

```bash
source /home/qianmo/.espressif/tools/activate_idf_v6.0.2.sh
CAN_IDF_BUILD_DIR=/tmp/v2mini-keys-c5-build bash firmware/idf.sh build
CAN_TEST_NO_KEY_FILES=1 PYTHONDONTWRITEBYTECODE=1 \
 PATH="$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin:$PATH" bash scripts/test-host.sh
```

Flash 默认 4 MiB / DIO / 40 MHz，无 PSRAM；分区未变。TX 功率上限仍为 32 quarter-dBm，TCP NODELAY=0，不扩大 TCP 缓冲。构建与主机测试不能证明实板通信、光学或声学效果。此次不刷机、不打开串口、不改网络或蓝牙。

## 实物待确认

1. 当前 EDA 复查已确认 GPIO2/GPIO8 的原理图与具名 PCB 网络一致；但有效信号布线仍需在 EDA 中完成并通过未布线检查，不能据此投板。
2. 启动绑带相关 GPIO2/3/7 在本图分别接 LED-C1、CAN1TX、LED-C2；GPIO7 的 LED 只在启动完成后配置输出，其上电采样电平仍需按实际 C5 模块确认。[Espressif C5 数据手册 v1.5](https://documentation.espressif.com/esp32-c5_datasheet_en.html) 还列有 GPIO25/26/27/28；这些引脚及模块内部绑带/下载电路未展开，不分配应用 GPIO，也不假设有外接 BOOT 按键。
3. 模块内部 USB/UART 桥、Flash 容量、3V3 供电关系及上电次序未展开。
4. WS2812 供电 5V、DIN 为 3.3V GPIO 且没有图示电平转换；具体灯珠版本的输入门限和可靠性待实测。
5. CAN 收发器型号按用户确认；PCB 布线、CAN_GND、终端与物理 CAN FD / H1 UART 仍须实物验证。

## EDA 必须同步

1. 当前 EDA 的唯一串口接口保持为 H1.1/H1.2（GPIO11/12，UART1）；GPIO0/1 接 K1/K2；添加上拉与去抖电容。
2. GPIO2 保持 LED-C1；GPIO7 使用 LED-C2（CAN2）；GPIO6 使用 LED-U（UART）；GPIO5 使用 LED-S（设置），保持 LED/1kΩ；GPIO7 不接第三个按键且启动后才作输出。
3. 当前 EDA 已完成 GPIO2/GPIO8 与 LED-C1/PWMb 的网络方向修正；继续同步 PCB 与丝印并完成布线。仓库原始 JSON 仅作历史版本证据，不代表当前 EDA，也不在本次文档修订中伪造新网表。

本轮测试/构建结果与未决项见 `/home/qianmo/grokbot/v2mini-keys-summary.md`，均为离线软件证据。
