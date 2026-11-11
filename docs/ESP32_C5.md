# Wireless-CAN-Analyzer-v2 = ESP32-C5

v2 的主目标是 **ESP32-C5**，使用 ESP-IDF **v6.0.2**。仓库继承 v1 的 Android、桌面客户端和通信协议；v1 的 S3 固件、Release 二进制、照片与实机记录不能作为 C5 验收结果。本次仅完成离线构建和主机测试，没有接开发板。

## 芯片适配与功能边界

| 项目 | v2 实现 |
| --- | --- |
| CPU / 调度 | 单核 RISC-V，默认 240 MHz；全部应用任务使用 `xTaskCreate`，无 core 1 亲和性、Xtensa 汇编或跨核依赖。CAN owner 优先级 6，RX 5，通知/USB/UART 4，TLS/双机 3，设置/Wi-Fi 管理 2，屏幕 1；原有有界处理与阻塞让出逻辑保留。单核满负载延迟仍须上板测量。 |
| CAN | ESP-IDF 新 `esp_twai_onchip` 驱动同时创建 C5 的两个 TWAI node；默认仲裁段 1 Mbit/s、FD 数据段 2 Mbit/s，常用仲裁 125/250/500/1000 kbit/s、数据 1/2/4/5 Mbit/s。C5 使用 PLL_F80M；FD 数据段开启 TDC/SSP（由 IDF `ssp_permill` 计算），采样点约 80%。 |
| 本地 CAN 路数 | C5 GPIO3/4（CAN1/CN6）与 GPIO6/7（CAN2/CN5）各自创建 node，同时收发；`CONFIG_CAN_LOCAL_PORT` 保留为旧固件的默认端口选择。事件和命令带 channel 字段。 |
| CAN FD | C5 `SOC_TWAI_FD_SUPPORTED=1`、两个控制器；用户确认 U2/U3 为 NXP TJA1051T/3（VIO 3.3 V、S=GND），FD 数据段最高 5 Mbit/s。FDF/BRS/ESI、DLC→64 字节和 TDC 均走 IDF 原生字段；type 0x1d/0x1e 分片保持 20 字节传输兼容。 |
| BLE | NimBLE、单连接、LE Secure Connections；无经典蓝牙 API。保持原 UUID、固定 20 字节小端 v1 包、可选批量通知、type20、ACK/控制优先级和连接策略；不强制更改 PHY/MTU。 |
| Wi-Fi | C5 的 STA/扫描使用 `WIFI_BAND_MODE_AUTO`，允许 2.4/5 GHz；保留 IDF 默认 Wi-Fi 6 协议组合，连接速率由 AP 协商和法规区域决定。ESP-NOW 切回 2.4 GHz、原固定信道 6，与 v1 协议兼容；切换失败走原错误处理。保留原 8 dBm 发射功率上限策略，未把芯片能力当作实测吞吐。 |
| USB | 启用 C5 原生 USB Serial/JTAG worker，CUSB/CRC、session、HELLO/PING、心跳、短写失败及控制优先级均不变。应用和 bootloader 日志关闭，原生 USB 专用于协议；ROM 早期输出仍由解析器忽略。 |
| UART | 在 C5 启用现有 UART1 worker，3.3 V TTL，默认 115200/8N1，原支持速率及模式互斥不变。UART 独立于原生 USB。 |
| 屏幕 / LED / 蜂鸣器 | C5 按最新版 eprj2 接线默认启用面板和 LED。ST7789 独占 SPI2，LCD RESET、拨轮及四 LED 经 TCA9534；LED1 显示通信状态，LED2–4 保持灭。背光/蜂鸣器使用独立 LEDC，DMA 使用内部 RAM。I²C 初始化失败时面板停止，CAN/BLE 继续。 |
| 内存 / 中断 | 不依赖 PSRAM。保留 32 位无锁原子、FreeRTOS 临界区和 FromISR 队列/唤醒；未启用 `TWAI_ISR_CACHE_SAFE`，现有回调没有宣称能在 Flash cache 关闭时运行。NVS 写入期间延迟及持续高负载需实测。 |

## 数据来源与可信度

2026-11-11 只读复制 `~/Documents/LCEDA-Pro/projects/无线CAN分析仪v2.eprj2` 后解析临时副本，没有启动立创EDA。源文件 SHA-256：`c2b250a28621d347d667a55c7a281b75268938f4829625803ced6be5e522455e`；读取前后相同。工程更新时间 `2026-11-08 14:38:56 +08:00`，main 分支 112 个祖先节点、123 条历史数据，原理图页 `e96da997db9511e0`，ticket **38950**，version **1794119935548**。

`project_structures` 是 JSON；`history_data` 是 Base64 包装的 AES-128-GCM + gzip，再解为 `JSON||JSON` 记录。按 main 分支祖先链重放增改/删除，应用符号旋转与 wire NET/接地别名，提取 157 个器件引脚；与工程内 PCB `PAD_NET` 可比较的 125 个具名引脚网络一致。仅证明工程中的连接数据一致，不证明布线、封装、电源或实物接线正确。**没有使用 11-05 的旧原理图 PDF 作为接线依据。**

可复现工具：[`scripts/read-eda-pins.py`](../scripts/read-eda-pins.py)，结果：[`hardware/v2-schematic-netlist.json`](../hardware/v2-schematic-netlist.json)。工具每次先复制临时工程，以 SQLite `mode=ro&immutable=1` 打开；不输出工程历史加密材料，禁止把结果写入 LCEDA 数据目录。

```bash
python scripts/read-eda-pins.py \
  "$HOME/Documents/LCEDA-Pro/projects/无线CAN分析仪v2.eprj2" \
  hardware/v2-schematic-netlist.json
```

唯一板级定义：[`firmware/main/board_pins.h`](../firmware/main/board_pins.h)。GPIO23/24/26 的虚构外设已取消；LCD CS/RESET/普通 LED 以 -1 标明无直连 GPIO，不能传给 GPIO 驱动。

## 实际引脚表

来源为 **2026-11-08 的 eprj2 最新 main 分支**，不是旧 PDF。U1 是自建 `ESPC5_mini` 开发板符号；`U1.n` 是开发板排针编号，GPIO 是芯片编号。输入/输出方向均相对 MCU；“未画”不能推断模块内部没有器件。`—` 表示无应用控制/不适用。

| GPIO | U1 排针 / 网络 | 连接器件和引脚 | 方向 / 有效电平 | 上下拉与软件配置 |
| --- | --- | --- | --- | --- |
| 0 | 10 / SDAio | U6.15 SDA；R17 | I²C 双向开漏 | R17 4.7kΩ 上拉 3V3；100kHz，不启用内部拉电阻 |
| 1 | 11 / SCLio | U6.14 SCL；R16 | I²C 时钟开漏输出 | R16 4.7kΩ 上拉 3V3；100kHz |
| 2 | 12 / PWMs | Q1.1 G；Q1.3 D 经 R5 10Ω 接 U4.2 LEDK；Q1.2 S 接地 | 输出，高有效背光 | R4 10kΩ 下拉；LEDC timer0/channel0，20kHz；绑带脚 |
| 3 | 13 / CAN1TX | U2.3 CTX | 输出，CAN 低显性/高隐性 | 未画外部拉电阻；TWAI 或未选中时输出高；也是绑带/JTAG 脚 |
| 4 | 14 / CAN1RX | U2.4 CRX | 输入，CAN 低显性/高隐性 | 收发器驱动；无软件上下拉 |
| 5 | 1 / BT1 | SW3.1；SW3.2 接地 | 输入，按下低 | R18 10kΩ 上拉 3V3；内部上拉也启用；软件去抖 |
| 6 | 2 / CAN2TX | U3.3 CTX | 输出，CAN 低显性/高隐性 | 未画外部拉电阻；可选 CAN2；未选中时输出高 |
| 7 | 3 / CAN2RX | U3.4 CRX | 输入，CAN 低显性/高隐性 | 收发器驱动；无软件上下拉；绑带脚 |
| 8 | 4 / D/C | U4.7 D/C | 输出，低命令/高数据 | R6 10kΩ 下拉 |
| 9 | 5 / MOSI | U4.10 SDA | SPI2 数据输出 | 未画上下拉；20MHz、mode0；此 SDA 是屏幕 SPI，不是 I²C |
| 10 | 6 / SCLK | U4.9 SCL | SPI2 时钟输出 | 未画上下拉；此 SCL 是屏幕 SPI，不是 I²C |
| 11 | 8 / Tx，符号 TX11 | H1.4 | UART1 TX 输出，空闲高 | 无外部拉电阻；GPIO matrix 路由 UART1；关闭控制台，避免默认 UART0 占用 |
| 12 | 7 / Rx，符号 RX12 | H1.3 | UART1 RX 输入，空闲高 | 无图示上下拉；外部 TX 驱动，3.3V TTL |
| 13 | 未画 / 芯片 USB D− | U1 模块内部连接未展开 | USB 双向 | 芯片固定脚，保留原生 USB worker；插座/内部走线需确认 |
| 14 | 未画 / 芯片 USB D+ | U1 模块内部连接未展开 | USB 双向 | 同上，不作普通 GPIO |
| 15 | 9 / PWMb | Q2.1 G；Q2.3 D 接 BUZZER1.2 −；BUZZER1.1 + 接 3V3 | 输出，高有效蜂鸣器 | R3 标值 4.7kΩ 下拉；LEDC timer1/channel1；有源 HNB09A03 |
| 16 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 17 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 18 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 19 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 20 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 21 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 22 | 未画 | 模块内部存储器占用可能 | — | 保留，不分配 |
| 23 | 未画 | 无外接网络证据 | — | 不分配；删除原假设 BT2 |
| 24 | 未画 | 无外接网络证据 | — | 不分配；删除原假设 BT3 |
| 25 | 未画 | 无外接网络证据 | — | 不分配；绑带脚 |
| 26 | 未画 | 无外接网络证据 | — | 不分配；删除原假设蜂鸣器；新版数据手册列为绑带脚 |
| 27 | 未画 | 模块内部启动电路未展开 | — | 不分配；绑带脚 |
| 28 | 未画 | 模块内部启动电路未展开 | — | 不分配；绑带脚 |

U1 其余排针：18=5V，17=GND，16=3V3（仅短线、未命名且 PCB pad net 为空），15=RST（模块复位输入，不是 GPIO0，也不是 LCD RESET）。外设 3V3 来自 U9.1；U9.4 VIN+ 与 U9.5 EN 均接 5V，U9.2 OUT− / U9.3 VIN− 接 GND。

### TCA9534PWR（U6）

7 位地址 **0x20**，A2/A1/A0 均接地；不是 0x40/0x41 这样的含 R/W 字节。U6.16=3V3，U6.8=GND，C2=100nF；INT#（13）悬空，使用轮询。

| 扩展口 / 芯片脚 | 网络 | 接线 | 方向 / 有效电平 | 上下拉 / 固件用途 |
| --- | --- | --- | --- | --- |
| P0 / 4 | P0 | U8.3 | 输入，动作低 | R14 10kΩ 上拉；拨轮前一项（UI 物理键 0） |
| P1 / 5 | P1 | U8.2 | 输入，动作低 | R13 10kΩ 上拉；拨轮按压/操作（UI 物理键 1） |
| P2 / 6 | P2 | U8.1 | 输入，动作低 | R12 10kΩ 上拉；拨轮后一项（UI 物理键 2） |
| P3 / 7 | RESETs | U4.11 RESET | 输出，低复位/高释放 | R7 10kΩ 上拉；低 10ms 后高，等待 120ms 再初始化屏幕 |
| P4 / 9 | LED4 | LED4.2 C；LED4.1 A 经 R11 1kΩ 到 3V3 | 输出，低亮 | 保持高，暂不分配状态 |
| P5 / 10 | LED3 | LED3.2 C；LED3.1 A 经 R10 1kΩ 到 3V3 | 输出，低亮 | 保持高，暂不分配状态 |
| P6 / 11 | LED2 | LED2.2 C；LED2.1 A 经 R9 1kΩ 到 3V3 | 输出，低亮 | 保持高，暂不分配状态 |
| P7 / 12 | LED1 | LED1.2 C；LED1.1 A 经 R8 1kΩ 到 3V3 | 输出，低亮 | 通信状态：连接常亮，CAN 活动短灭；无直接 GPIO LED |
| A0 / 1 | GND | 地 | 地址输入低 | 硬连接 |
| A1 / 2 | GND | 地 | 地址输入低 | 硬连接 |
| A2 / 3 | GND | 地 | 地址输入低 | 硬连接 |
| SCL / 14 | SCLio | GPIO1，R16 | 时钟输入 | 4.7kΩ 上拉 |
| SDA / 15 | SDAio | GPIO0，R17 | 双向开漏 | 4.7kΩ 上拉 |
| INT# / 13 | NC | 未连接 | 开漏、低有效 | 不启用中断，无 GPIO 分配 |

初始化顺序：Output register=0xFF（LED 灭、RESET 释放），Polarity=0x00，Configuration=0x07（P0–P2 输入，P3–P7 输出）。输出锁和影子寄存器防止屏幕复位覆盖 LED，或 LED 更新意外拉低 RESET。输入每 10ms 轮询，读失败时跳过拨轮采样；后续成功读取自动恢复。LED 请求只改原子状态，I²C 在优先级 1 的 worker 执行，CAN owner 不等待 I²C。

U8 是 QS-301-AGS5P 三向瞬时开关，不按旋转编码器解码。制造商触点图中两侧拨动分别接通 a-b / a-d，中压接通 a-c；对应三信号与接地公共端的设计。U8.4、U8.5 接地。软件将 P0/P1/P2 映射为前一项/操作/后一项，独立 BT1 也映射操作；封装编号和装配朝向仍需实板确认。屏幕旋转继续使用原 UI 的按键角色映射。

### CAN / 屏幕 / 串口接口

- CAN1：U2.3 CTX←GPIO3，U2.4 CRX→GPIO4；U2.5 CANH→CN6.2，U2.6 CANL→CN6.1。
- CAN2：U3.3 CTX←GPIO6，U3.4 CRX→GPIO7；U3.5 CANH→CN5.2，U3.6 CANL→CN5.1。CN5/CN6 的 3/4 为未接的机械焊脚。
- U2/U3 型号依据为用户确认的 **NXP TJA1051T/3**：1=5V，2=GND，7=S→GND（正常模式），8=VIO→3V3；无软件 STB/EN，不能虚构控制 GPIO。该变体支持 CAN FD，数据段最高 5 Mbit/s。SW1/R1 与 SW2/R2 分别接入各路 120Ω 终端，仅在总线物理端点闭合开关。
- 屏幕 U4：1=GND、2=LEDK、3=3V3/LEDA、4=3V3/VDD、7=D/C、8=GND/CS、9=SCLK、10=MOSI、11=RESETs。5/6/12 标成 GND 但在当前原理图/PCB pad net 中未连接，需核对模块是否要求外部接地。
- LCD 使用独占 SPI2，CS=-1、RESET GPIO=-1；RESET 由 U6 P3 显式脉冲。当前驱动沿用 ST7789、172×320、X gap=34、Y gap=0、20MHz、mode0；工程只注明“1.47英寸TFTLCD”，无法仅靠接线确认控制器、分辨率、色序和偏移。
- H1：1=3V3，2=GND，3=Rx/GPIO12，4=Tx/GPIO11。外接设备 TX→H1.3，RX←H1.4。固件沿用 UART1，通过 GPIO matrix 路由至 11/12；应用/bootloader 控制台关闭，模块 ROM 早期 UART 输出与可能板载 USB-UART 芯片仍需确认。

## 构建与分区

从仓库根目录，仅构建、不访问硬件：

```bash
source /home/qianmo/.espressif/tools/activate_idf_v6.0.2.sh
bash firmware/idf.sh set-target esp32c5
bash firmware/idf.sh build
bash firmware/idf.sh size
# 选择 CAN1/CAN2 或调整屏幕参数：
bash firmware/idf.sh menuconfig
```

包装脚本实际调用 `idf.py`，将 sdkconfig 和构建目录分别隔离到外部缓存；默认路径为 `${XDG_CACHE_HOME:-$HOME/.cache}/can-scope-firmware/<真实项目路径哈希>/esp32c5`。项目真实路径目前含中文，使用此脚本可避免 GCC 构建路径问题。`CAN_IDF_BUILD_DIR` 可指定另一个纯英文目录。

直接在固件目录构建的等效方法（构建目录仍需 ASCII）：

```bash
cd firmware
idf.py -B /tmp/wca-v2-c5 -D SDKCONFIG=/tmp/wca-v2-c5.sdkconfig set-target esp32c5
idf.py -B /tmp/wca-v2-c5 -D SDKCONFIG=/tmp/wca-v2-c5.sdkconfig build
```

Flash 暂按 **4 MiB、DIO、40 MHz**，须按实际模块容量确认；不依赖 PSRAM。分区表保持 v1 的 `nvs=0x9000/0x6000`、`phy_init=0xf000/0x1000`、`factory=0x10000/0x200000`，没有 OTA 分区。4 MiB Flash 在应用分区后还有 `0x1f0000` 未分配空间，该空间不属于应用分区。分区余量以构建输出和 `size` 为准。

C5 的 bootloader 偏移由 IDF 生成（此版本是 `0x2000`），不要照搬 S3 的偏移或旧 Release 镜像；以后硬件确认后应使用 C5 构建目录里的 `flash_args`。本次未执行烧录、串口读取、无线扫描或配对。

保留 `CAN_IDF_TARGET=esp32s3` / `esp32` 兼容构建，分别读取原 defaults 和隔离缓存。S3 保持原面板/LED 引脚与默认值；旧 ESP32 保持 CAN21/22、无本机面板/USB/UART bridge。v2 文档与后续验收以 C5 为主，旧目标不会自动继承 C5 接线。

## 无板测试与下一步

```bash
# 使用已有桌面 venv 的依赖；不修改其所在的 v1 仓库：
PATH="$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin:$PATH" \
  PYTHONDONTWRITEBYTECODE=1 CAN_TEST_NO_KEY_FILES=1 bash scripts/test-host.sh
python3 -m unittest discover -s firmware/tests/wifi_txtest -p test_scan.py -v
```

`CAN_TEST_NO_KEY_FILES=1` 跳过需要生成私钥文件的 Java TLS 集成用例，其余 C/Java/JS/Python 主机测试照常运行。历史 TLS 对比只有仓库存在 v1 提交 `0a1f3c1` 时运行；v2 单提交仓库仍执行全部当前 TLS 故障注入场景。网页测试需先 `npm ci --prefix tests` 并准备匹配的 Playwright Chromium。

接线已来自工程确认；仍需确认模块完整型号/Flash 容量、U1 内部 USB/UART 和供电结构、收发器具体型号/引脚定义、屏幕控制器及几何参数、拨轮封装编号和方向。确认后先核对电源与启动状态，再进行 USB 会话、CAN 四档速率/STD/EXT/RTR/错误恢复、UART、BLE、2.4/5 GHz STA、ESP-NOW 及单核持续负载验收。BLE 配网仍要求显示六位码；无屏时可用现有物理 USB 配对码查询流程，见 [USB](USB.md)。

参考：[Espressif C5 GPIO 限制](https://docs.espressif.com/projects/esp-idf/en/v6.0/esp32c5/api-reference/peripherals/gpio.html)、[C5 原生 USB](https://docs.espressif.com/projects/esp-idf/en/v6.0/esp32c5/api-guides/usb-serial-jtag-console.html)。时钟、TWAI、Wi-Fi API 与 Kconfig 同时核对了本机 v6.0.2 的官方头文件和驱动源码。

## CAN2 构建配置与功能边界

在 `idf.py menuconfig` 的 **Local CAN connector** 将 `CAN_LOCAL_PORT` 设为 **2** 可保留旧单路默认入口；v2 正常构建同时启用 CN6/CN5。两路分别支持经典 CAN 四档仲裁速率、FD 数据段 1/2/4/5 Mbit/s、STD/EXT/RTR、过滤和原有恢复逻辑。模块上电至 app_main 期间的 CTX 电平仍由硬件决定，应核对模块内部上拉。

v2 实现两个控制器同时独立工作并让客户端区分通道；旧客户端只识别经典 type1/2/3，收到新 FD 分片事件会忽略，仍可使用兼容的经典 CAN 通道。

## 原理图疑点与待确认

1. 最新 [C5 数据手册](https://documentation.espressif.com/esp32-c5_datasheet_en.html) 将 GPIO2/3/7/25/26/27/28 列为绑带脚，早期 IDF GPIO 页面未全部列出。当前 GPIO2 有 10k 下拉，GPIO3 接收发器 CTX，GPIO7 由 CRX 驱动；需按实际芯片修订/模块启动电路核对上电采样电平。软件不能修复绑带采样阶段的外部电平。
2. U1.16 的 3V3 仅有未命名短线，PCB pad net 为空；外设另由 U9 供电。应确认模块自身供电路径、3V3 电平域关系和上电顺序，不能据符号推断两个稳压输出可直接并联。
3. U4 的 5/6/12 标为 GND 但未连接；需确认是否必须接地。CS 接地意味着 SPI2 不能再共享其他 SPI 从设备。
4. U1 的 USB13/14、Flash、启动电路、可能板载 UART 桥都不在该开发板符号内部展开；4MiB/DIO40MHz 和 USB 插座仍非工程可证信息。GPIO11/12 同时是 ROM UART0 默认脚，主/次控制台虽已关闭，仍需核对 ROM 启动输出和板载桥是否会与 H1 外设争用。
5. CAN 模块 VCC=5V、VIO=3V3、S=GND 的外部接线已确认；需核对实际型号确实支持独立 VIO，确认模块内部终端电阻/保护、共地或隔离。CN5/CN6 只有 CANH/L，无独立 CAN_GND。未对 PCB 走线/阻抗/隔离距离做验收。
6. R3、R16、R17 的图上 Value=4.7kΩ，但继承的料号/描述仍含 10kΩ，需核对 BOM 与实贴阻值。U9 EN 在最新版已接 5V，旧 PDF 关于悬空 EN 的疑点不再适用；模块 EN 的允许电压仍应查实际型号。
7. 原理图未明确 TFT 控制器/像素数，ST7789 和 172×320/偏移等沿用固件，需显示实测。U8 厂商触点图支持三向瞬时按键读取，但装配方向/引脚编号仍需确认。

器件行为依据：[TI TCA9534 数据手册](https://www.ti.com/lit/ds/symlink/tca9534.pdf)、[讯普 QS-301-AGS5P 原厂图](https://atta.szlcsc.com/upload/public/pdf/source/20241106/28956C8F7821B982CBB1BD5B1BCE3D5A.pdf)。拨轮 PDF 已下载渲染查看；旧原理图 PDF 未作为来源。

## 本次离线验证（2026-11-11）

实际使用本机 ESP-IDF v6.0.2 的 `idf.py build`（经 `firmware/idf.sh`）。默认 C5 的 LED、面板均开启；CAN2 使用独立 sdkconfig，`CONFIG_CAN_LOCAL_PORT=2`。S3 保留原屏幕/LED，ESP32 无本机面板。

| 构建 | .bin 字节数 | 2MiB 应用分区余量 | 结果 |
| --- | --- | --- | --- |
| C5 CAN1，屏幕+LED | 1,446,112 / 0x1610e0 | 651,040（31%） | 通过 |
| C5 CAN2，屏幕+LED | 1,446,112 / 0x1610e0 | 651,040（31%） | 通过 |
| S3 兼容目标 | 1,132,288 / 0x114700 | 964,864（46%） | 通过 |
| ESP32 兼容目标 | 1,073,744 / 0x106250 | 1,023,408（49%） | 通过 |

C5 `idf.py size`：HP SRAM 静态 164,981 字节，链接余量 155,947 字节；LP SRAM 60 字节。链接余量不等于运行时可用 heap，不能证明任务栈/并发负载通过。默认 C5 bootloader 0x3a70 字节。

`CAN_TEST_NO_KEY_FILES=1 PYTHONDONTWRITEBYTECODE=1 bash scripts/test-host.sh`（PATH 使用已有 desktop venv）退出 0，包含新增 I²C 故障注入、GPIO 空闲保护、C5 CAN1/CAN2 owner、C5/S3 蜂鸣器与 LED，以及既有 C/Python/JS/Java 测试；60 秒 Chromium 串口渲染验证同样通过。Java TLS keystore 集成按无私钥文件约束跳过；历史 v1 TLS 对比因缺少历史提交而跳过，当前 TLS 故障注入正常执行。

新增 `tests/test_board_pins.py` 从 EDA 提取 JSON 生成编译断言，对照 GPIO、无直连功能、扩展器地址/RESET/LED 与两种 CAN 选择，单独运行通过，也已加入主机 runner。只读解析重复执行成功，EDA 源文件 SHA-256 未变。`git diff --check`、shell 语法检查通过。没有物理硬件/总线送达证明。

日志位于 `/tmp/v2-pins-c5-build.log`、`/tmp/v2-pins-c5-can2-build.log`、`/tmp/v2-pins-s3-build.log`、`/tmp/v2-pins-esp32-build.log`、`/tmp/v2-pins-c5-size.log`、`/tmp/v2-pins-host-tests.log`。


## v2 2.0.0 上位机身份扩展

固件、Android、Windows/Linux Desktop 现统一为 2.0.0。固件从实际应用描述取得版本，约每秒通过原 20 字节传输发送一个可选 type28 控制事件，报告 C5/硬件配置 v2.0、当前 CAN1/CAN2、物理接口数与双频 STA 能力；没有改变既有包、命令、session 或优先级。旧客户端可忽略，新客户端对旧固件显示身份未知；详见 [协议](PROTOCOL.md#device-identity-v2) 和 [三端适配说明](V2_HOSTS.md)。上文引脚迁移的二进制大小/实测边界是此前构建快照，不代表 2.0.0 镜像哈希或上板结果。
