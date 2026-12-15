> **English:** [README.md](README.md) is the default project overview. This file is the Chinese overview（中文总览）. Topic guides stay in [docs/](docs/README.md).

<h1 align="center">Wireless CAN Analyzer</h1>

<p align="center">
  <img src="docs/assets/device/front.jpg" alt="无线 CAN 分析仪 v2 正面外壳、按键与红色指示灯" width="360"><br>
  <sub>实机正面 · 拍摄于 2026 年 12 月 3 日。</sub>
</p>

<p align="center">
  <strong>CAN Scope · 在手机和电脑上，看懂你的 CAN 与 UART 数据。</strong><br>
  ESP32-C5 固件 · Android App · Windows / Linux 桌面端 · v2mini 无屏硬件
</p>

<p align="center">
  <a href="#hardware"><img src="https://img.shields.io/badge/Hardware-ESP32--C5-65e6cb?style=flat-square&amp;labelColor=17212f" alt="ESP32-C5"></a>
  <a href="#quickstart"><img src="https://img.shields.io/badge/Connect-BLE_%7C_Wi--Fi_%7C_USB-88baff?style=flat-square&amp;labelColor=17212f" alt="BLE、Wi-Fi 与 USB"></a>
  <a href="docs/DUAL_CAN.md"><img src="https://img.shields.io/badge/Bridge-ESP--NOW-f4cf72?style=flat-square&amp;labelColor=17212f" alt="ESP-NOW 双机转发"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-ccd6e0?style=flat-square&amp;labelColor=17212f" alt="GPL-3.0-only"></a>
</p>

<p align="center">
  <a href="#preview">界面预览</a> ·
  <a href="#features">功能特性</a> ·
  <a href="#download"><strong>下载与运行</strong></a> ·
  <a href="#quickstart">快速上手</a> ·
  <a href="#hardware">硬件接线</a> ·
  <a href="#build">源码构建</a> ·
  <a href="#docs">文档导航</a>
</p>

**Wireless-CAN-Analyzer-v2（CAN Scope v2）** 的目标硬件是 **ESP32-C5**。当前源码为 C5 固件 2.0.20、桌面端 2.0.12、Android 2.0.12（见[版本表](#download)），已完成三端适配、编译与离线测试；引脚已按最新 v2mini EDA 复查结果适配，实物通信尚未验证。C5 的实际接线、芯片适配边界和构建方法见 [ESP32-C5 迁移说明](docs/ESP32_C5.md)。本仓库继承的 v1 Release、照片及 S3 实测记录不代表 C5 版本已经发布或通过验收。

**CAN Scope** 是面向机器人与嵌入式调试的 CAN / UART 工具，提供 ESP32-C5 固件、Android App 和 Windows / Linux 桌面端完整源码。通过蓝牙、局域网或 USB 查看原始报文、电机与 IMU 状态、实时曲线，也能把外部单片机的 UART 字节流带到手机和电脑上。

v2mini 没有屏幕或背光，配有 K1/K2 按键。长按 K1 约 1 秒切换通信模式（BLE → Wi-Fi → USB → 设备 A → 设备 B），长按 K2 约 1 秒切换 CAN / UART。客户端「设备设置 → 远程设置」只读取或保存 CAN / UART 选择和 UART 波特率，不修改通信模式。板上保留四颗指示灯、WS2812 与蜂鸣器。两台设备还能通过 ESP-NOW 组成无线桥，在不连接 App 的情况下转发两端的 CAN 或 UART 数据。

<sub>ESP32-C5 CAN &amp; UART analyzer with Android, Windows and Linux clients. Live telemetry, motor and IMU decoding, BLE / Wi-Fi / USB connectivity, and standalone ESP-NOW bridging.</sub>

<a id="real-device"></a>

## 实机外观

以下为 2026 年 12 月 3 日拍摄的真实硬件照片，仅作裁剪与背景清理以便展示。照片展示外壳与接口，不代表 C5 实物通信已经验证。

<table>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/device/ports.jpg" width="360" alt="XT30 与数据接口，以及蓝色指示灯"><br><strong>XT30 与数据接口</strong></td>
    <td align="center" width="50%"><img src="docs/assets/device/usbc.jpg" width="360" alt="USB-C 接口边缘、已连接的线缆、两个按键与红色指示灯"><br><strong>USB-C 与按键</strong></td>
  </tr>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/device/antenna.jpg" width="360" alt="从外壳引出的外置天线"><br><strong>外置天线</strong></td>
    <td align="center" width="50%"><img src="docs/assets/device/switch.jpg" width="360" alt="外壳侧面与拨动开关"><br><strong>侧面拨动开关</strong></td>
  </tr>
</table>

<a id="preview"></a>

## 界面预览

### 桌面端：多设备标签页与实时曲线

![CAN Scope Linux 桌面端：设备标签页、连接卡片与电机配置，使用模拟数据](docs/assets/desktop/preview-overview.png)

<details>
<summary>查看电机曲线、CAN 报文与应用设置界面</summary>

![电机详情与实时曲线，使用模拟数据](docs/assets/desktop/preview-detail.png)

![CAN 报文监视与单次发送，使用模拟数据](docs/assets/desktop/preview-live.png)

![应用设置：外观主题与帧记录上限](docs/assets/desktop/preview-app-settings.png)

</details>

### Android：设备总览与自定义外观

<table>
  <tr>
    <td align="center" width="33%"><strong>多设备总览</strong></td>
    <td align="center" width="33%"><strong>应用设置</strong></td>
    <td align="center" width="33%"><strong>深色 · 自定义主题</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/assets/android/overview.png" width="240" alt="Android App 设备总览，使用模拟数据"></td>
    <td align="center"><img src="docs/assets/android/app-settings.png" width="240" alt="Android App 应用设置页：界面模式、主题色、深色背景、圆角与文字对比度"></td>
    <td align="center"><img src="docs/assets/android/theme-dark.png" width="240" alt="Android App 深色模式，紫色主题色、主题色调背景与圆润圆角"></td>
  </tr>
</table>

<sub>桌面图由 `python desktop/main.py --smoke` 在 Linux 实际渲染，Android 图为 App WebView 页面在浏览器中渲染，均使用模拟数据。旧版屏幕资料只适用于历史硬件与 S3 兼容目标。</sub>

<a id="features"></a>

## 功能特性

| 能力 | 你可以做什么 |
| --- | --- |
| **多设备监控** | Android 首页汇总多台分析仪；桌面端最多四个设备标签页，可随时添加或删除，每台设备保存自己的连接、电机和记录配置 |
| **CAN 报文分析** | 按 CAN1/CAN2 查看 RX / TX、CAN ID 和通道筛选、发送失败原因、FD 标志及设备端帧率；桌面端支持经典 CAN 与 CAN FD 单次发送 |
| **电机与 IMU 解码** | 查看大疆、达妙电机反馈与温度，解析达妙 IMU 的加速度、角速度、姿态角和四元数 |
| **实时曲线** | 独立设备详情、全屏曲线与采样设置；达妙电机可按设备开启 1～1000 Hz 反馈查询，默认 100 Hz |
| **UART 字节收发** | HEX / UTF-8 显示与发送、换行追加、暂停和清空；支持八档波特率，默认 115200 / 8N1 |
| **配置与记录** | 设备及电机配置导入 / 导出、成功连接记录与重连；桌面端可导出当前保留的 CAN 记录为 CSV |
| **应用设置与外观** | 独立的「应用设置」页集中外观和帧记录上限；浅色 / 深色 / 跟随系统，8 种预设主题色或任意自定义颜色，深色背景（纯黑 / 深灰 / 主题色调）、圆角、文字对比度，一键恢复默认。所有设备共用同一套外观，下拉选项和确认弹窗也跟随主题 |
| **板上指示** | CAN1/CAN2/UART GPIO 活动灯（GPIO2/7/6）、GPIO5 设置灯、WS2812 连接状态、3 kHz 无源蜂鸣器；无屏幕，支持 K1/K2 |
| **远程设置** | 在已有连接上读取或保存 CAN / UART 选择和八档 UART 波特率。通信模式不在此修改：v2mini 用 K1 切换；桌面端还可用原生 USB 管理命令 `scripts/serial-settings.py`，在建立数据会话前查询或设置通信模式、数据类型和波特率 |

### 选择适合你的连接方式

| 方式 | Android | Windows / Linux | 适合场景 |
| --- | :---: | :---: | --- |
| **Bluetooth LE** | ✓ | ✓ | 近距离无线调试，扫描后直接连接，无需配对码 |
| **Wi-Fi 局域网** | ✓ | ✓ | 先通过蓝牙配网，之后设备与上位机在同一局域网内经 TLS 1.2 加密传输 |
| **原生 USB** | — | ✓ | 电脑直连，无需配网；同一个接口承载 CAN 或 UART |
| **ESP-NOW 双机** | 无需 App | 无需上位机 | 两台设备组成 A / B 无线桥，转发两端 CAN 或 UART 数据 |

客户端里的「设备 1～N」指上位机连接的每台分析仪；「CAN1 / CAN2 通道」指一台分析仪上的两路物理 CAN 口。每台设备同时只使用一种数据通信模式，并在 CAN / UART 中选择一种数据类型。双机模式下，两端须选择相同数据类型；CAN 转发连接的是两条独立总线。

### 已接入的协议

| 类别 | 型号 / 协议 | 说明 |
| --- | --- | --- |
| 大疆电机 | C620 / M3508、C610 / M2006、GM6020、GM3510 | 按型号解析反馈；GM3510 部分参数保留原始值 |
| [张大头串口电机](docs/UART.md#张大头电机) | Emm42 V5.0、X42S（Emm / X 固件） | 在 UART 页面按地址监听反馈或单次读取系统状态和单项参数 |
| 达妙电机 | DM4310 等型号预设、自定义解码范围 | 独立 ID / Master ID 配置，支持反馈查询 |
| 达妙 IMU | DM-IMU-L1 | 解析主动 CAN 上报的惯性与姿态数据 |

完整型号、量程及协议来源见 [电机型号表](docs/MOTOR_CATALOG.md)、[电机协议](docs/MOTOR_PROTOCOLS.md) 和 [DM-IMU-L1](docs/DM_IMU_L1.md)。

<a id="download"></a>

## 下载与运行

### v2 当前版本

ESP32-C5 v2mini 固件与桌面端现支持 Wi-Fi OTA。2.0.4 及更早的单应用分区设备须先通过原生 USB 部署新版 bootloader、分区表和应用。此后在桌面端连接 Wi-Fi，打开「更多 → Wi-Fi 联网升级固件（自动下载）…」直接从发布页下载并校验固件，或用「更多 → Wi-Fi 固件升级（本地文件）…」选择应用镜像。USB直连 时也可把应用镜像拖入桌面端窗口有线烧录。见 [OTA 升级与首次迁移](docs/OTA.md)。

| 组件 | 源码版本 | 入口 |
| --- | --- | --- |
| ESP32-C5 固件 | **2.0.20**（S3 / ESP32 旧目标仍为 2.0.4） | [C5 构建说明](docs/ESP32_C5.md) |
| Android App | **2.0.12**（versionCode 20012） | [Android 使用与构建](android/README.md) |
| Windows / Linux Desktop | **2.0.12** | [桌面使用说明](desktop/README.md) |

设备设置和连接卡片显示设备报告的芯片、硬件配置、固件版本和 CAN 通道能力。v2mini 硬件配置标记为 **v2.1**，这是构建目标信息，不是实测板卡探测。CAN1=CN6（GPIO3/4）、CAN2=CN5（GPIO9/10）；C5 固件同时创建两路控制器，每路可独立选择经典 CAN 或 CAN FD。`CONFIG_CAN_LOCAL_PORT` 仅保留旧单路入口的默认端口选择，不会关闭 v2 的另一路。

BLE 使用低功耗 GATT，不使用经典蓝牙；当前固件不要求 BLE 配对或配对码，连接后即可使用。Wi-Fi 局域网使用 TLS 1.2 加密传输。C5 的 STA 支持 2.4 / 5 GHz；附近 Wi-Fi 由运行上位机的电脑或手机扫描（设备不再扫描），列表显示频段和信道，选择网络并输入密码后保存到设备；不提供锁频或锁信道设置，同一 SSID 由设备自动选择。电脑/手机与设备在同一个可互访的局域网即可，不要求同一频段。ESP-NOW 双机仍固定 2.4 GHz。

向后兼容的可选 type28 身份事件不改 BLE v1、CUSB/session、type20、控制优先级与发送确认规则；旧固件缺少身份信息时显示未知，仍按原能力位使用。详见 [协议扩展](docs/PROTOCOL.md#device-identity-v2)。历史 v1 的吞吐、手机、S3、Windows 验证记录不代表 C5 已实测，待验证边界见 [v2 客户端验收说明](docs/V2_HOSTS.md)。

Android 需 Android 8.0+；桌面端支持 Windows 10/11 x64 和 Linux。Android APK 使用本机已有开发签名；更换签名前先导出配置。桌面可执行包须在各自目标系统构建；当前 Linux 上的离线测试不等于 Windows 实机验证。

### 使用当前源码

```bash
git clone git@github.com:QianmoNai/Wireless-CAN-Analyzer-v2.git
cd Wireless-CAN-Analyzer-v2
```

桌面源码运行需要 **Python 3.12（64 位，推荐）**：

首次使用须在仓库根目录显式创建环境并安装依赖：

```bash
# Linux
python3 -m venv desktop/.venv
desktop/.venv/bin/python -m pip install -r desktop/requirements.txt
bash desktop/start.sh
```

```powershell
# Windows
py -3.12 -m venv desktop/.venv
desktop/.venv/Scripts/python.exe -m pip install -r desktop/requirements.txt
desktop/start.bat
```

之后 Linux 执行 `bash desktop/start.sh`，Windows 运行 `desktop/start.bat`。启动器默认使用 `desktop/.venv`，不存在时明确报错，不自动安装依赖。可设置 `CAN_SCOPE_VENV` 指向已安装依赖的环境（相对路径按调用目录解析）。打包程序自带运行环境，无需上述安装步骤。Linux 图形运行库、蓝牙及串口权限见 [桌面版文档](desktop/README.md#从源码运行)。桌面 CI 安装包保存在对应运行的 **Release 草稿**，不是新的正式完整套件。

<a id="quickstart"></a>

## 快速上手

1. **准备设备**：使用 ESP32-C5、外接 3.3 V 逻辑兼容的 CAN 收发器与本仓库构建的固件；连接 CANH / CANL、共地，并按总线两端配置终端电阻。
2. **启动客户端**：安装 Android App，或在 Windows / Linux 运行桌面端。使用新功能时同步更新对应客户端与固件。
3. **建立连接**：在设备上选择通信模式（v2mini 长按 K1，或用桌面 USB 管理命令），再在客户端选择对应入口。客户端远程设置只改 CAN / UART 和波特率。首次使用可从蓝牙或桌面 USB 开始，具体步骤见下表。
4. **选择数据**：CAN 模式下设置与总线一致的波特率，添加电机或 IMU 及其反馈 ID；UART 模式下按 3.3 V TTL 交叉接 TX / RX，选择相同串口速率。
5. **查看与记录**：打开设备详情查看曲线，或查看原始 CAN / UART 数据；达妙电机按需开启反馈查询，IMU 使用主动上报。

```text
电机 / IMU ── CAN 收发器 ─┐                ┌── BLE ───── Android / Desktop
                         ├── ESP32-C5 ────┼── Wi-Fi ─── Android / Desktop
外部 MCU ── 3.3 V UART ───┘       │        └── USB ───── Desktop
                            活动灯 + WS2812
```

| 我想… | 下一步 |
| --- | --- |
| 通过蓝牙连接 | 设备处于蓝牙模式（长按 K1 循环到蓝色），客户端扫描并连接，无需配对码；一台设备同时只连接一个上位机 |
| 通过局域网连接 | 先用蓝牙连接，在「设备设置 → Wi-Fi 配置」写入 2.4 / 5 GHz 网络（C5），再在设备上切到 Wi-Fi，客户端也选择 Wi-Fi；见 [Wi-Fi 指南](docs/WIFI.md) |
| 用 USB 连接电脑 | 设备切到 USB 直连（长按 K1，或用 USB 管理命令），插入 GPIO13 / 14 的原生 USB 口，桌面端扫描串口；见 [USB 指南](docs/USB.md) |
| 收发单片机串口数据 | 长按 K2，或在客户端「远程设置」选择 UART 和相同波特率；与外部单片机交叉接线并共地。见 [UART 指南](docs/UART.md) |
| 调整界面外观 | 打开「应用设置」选择界面模式、主题色、深色背景、圆角和对比度；改动同步到所有设备 |
| 不用上位机做双机转发 | 两台 v2mini（2.0.12 起）分别选 A / B，K1 短按编号 +1、K2 短按 −1，双键同时短按确认，同号自动连接。见[编号直连](docs/DUAL_CAN.md#v2mini-编号直连) |

<a id="hardware"></a>

## 硬件接线

目标硬件：**ESP32-C5 + 两个 NXP TJA1051T/3 CAN FD 收发器**。默认仲裁段 **1 Mbit/s**、数据段 **2 Mbit/s**；数据段上限 5 Mbit/s。Flash 暂按 **4 MiB**，不依赖 PSRAM。按 11-13 v2mini 原理图保留 GPIO 灯、WS2812 和无源蜂鸣器，删除 LCD/TCA9534/背光，新增 GPIO0/1 双按键；尚未上板验证。

| 功能 | C5 GPIO | 连接 |
| --- | --- | --- |
| CAN1 TX / RX | **3 / 4** | U2 → CN6 |
| CAN2 TX / RX | **9 / 10** | U3 → CN5，两路 CAN / CAN FD 保留 |
| K1 / K2 | **0 / 1** | 低有效按键到 GND，内部上拉 |
| H1 UART TX / RX | **11 / 12** | H1.1 / H1.2（UART1） |
| CAN1 / CAN2 / UART / 设置 LED | **2 / 7 / 6 / 5** | 全部高有效，前三颗活动亮 50 ms |
| WS2812 / PWMb | **15 / 8** | RGB 状态 / 3 kHz 无源蜂鸣器 |
| 原生 USB D− / D+ | **13 / 14** | 芯片固定，模块内部未展开 |

引脚定义在 [`board_pins.h`](firmware/main/board_pins.h)，完整引脚表、旧版差异和电气条件见 [C5 说明](docs/ESP32_C5.md)。UART 固定 H1，保持原单流 v1 UART/type20 语义。长按 K1 约 1 秒后松开，每次依次切换 BLE → Wi-Fi → USB → 设备 A（绿）→ 设备 B（黄）→ BLE。长按 K2 约 1 秒切换 CAN/UART，同时长按两键约 1 秒切换静音。SW1/SW2 是硬件终端开关。

当前 EDA 复查已确认 GPIO2/GPIO8 的具名网络与原理图一致；仓库网表为历史证据，不代表当前 EDA。PCB 有效信号布线和制造可行性仍须在投板/接线前单独核对。

<a id="build"></a>

## 从源码构建

以下命令均在仓库根目录执行。桌面源码运行见 [下载与运行](#download)，独立打包见 [桌面打包说明](desktop/README.md#打包)。

<details>
<summary><strong>ESP32-C5 固件 · ESP-IDF v6.0.2</strong></summary>

先安装并激活 ESP-IDF，然后执行；将环境与串口路径换成实际值：

```bash
source /path/to/esp-idf/export.sh
bash firmware/idf.sh set-target esp32c5
bash firmware/idf.sh build
bash firmware/idf.sh size
```

- 目标为 ESP32-C5、暂定 4 MiB Flash，不需要 PSRAM。先确认 `board_pins.h`；v2mini 无面板，UART 固定 H1，K1/K2 动作见硬件说明。
- 默认构建缓存为 `${XDG_CACHE_HOME:-$HOME/.cache}/can-scope-firmware/<项目路径哈希>/esp32c5`；路径含非 ASCII 字符时回退到 `/tmp/can-scope-$UID`。可用 `CAN_IDF_BUILD_DIR` 指定纯英文路径，同一构建目录禁止并发运行。
- 首次迁移保留对应目标的旧 `firmware/build/<target>.sdkconfig`。升级默认不全片擦除，保留 NVS；从旧分区布局升级时需烧录对应分区表，见 [Wi-Fi 构建与升级](docs/WIFI.md#构建与升级)。
- 默认关闭应用、NimBLE、Bootloader 日志及应用控制台，芯片 ROM 启动信息仍可能输出。旧 sdkconfig 不会自动应用新默认值，需要在 `menuconfig` 检查日志与控制台设置，或使用新构建目录。
- VS Code 直接打开 `firmware` 时不会经过 `idf.sh`。项目真实路径含中文时，把 `idf.buildPath` 和 clangd 的 `--compile-commands-dir` 指向同一个纯英文绝对路径；符号链接解析后的路径也需满足此条件。
- 旧 ESP32 兼容路径：`CAN_IDF_TARGET=esp32 bash firmware/idf.sh build`，使用 GPIO21 / 22，默认不启用本机屏幕；另保留 `CAN_IDF_TARGET=esp32s3 bash firmware/idf.sh build`。v2 主目标为 ESP32-C5，各目标引脚及配置独立。

</details>

<a id="build-android"></a>

<details>
<summary><strong>Android App · JDK 17 + Android SDK 35</strong></summary>

需要 JDK 17、Android SDK Platform 35、Build Tools 35.0.0 和 Python 3；构建脚本不依赖 Gradle。

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
bash android/build.sh
```

产物为 `android/dist/CAN-Scope-v2-debug.apk`。脚本在本机生成开发签名，密钥不随源码分发。默认缓存为 `${XDG_CACHE_HOME:-$HOME/.cache}/can-scope-android/<项目路径哈希>`，可用 `CAN_ANDROID_BUILD_DIR` 指定；每次构建清理旧 class / dex，APK 签名验证通过后才替换产物。

</details>

<a id="layout"></a>

## 仓库结构

```text
firmware/            ESP-IDF 固件（默认目标 ESP32-C5 v2mini；兼容 S3 / ESP32）
  main/              固件源码
  tests/wifi_txtest/ 独立的 Wi-Fi 发射测试固件
android/             Android App（WebView 界面资源在 app/src/main/assets/，由桌面端复用）
desktop/             Windows / Linux 桌面端（Python + Qt）
  can_scope/         桌面端源码
  tests/             桌面单元测试与 Qt 实机台架脚本
tests/               固件 C 主机测试、Android 纯 Java 测试、共享 WebView 页面测试
scripts/             主机测试入口、实机测试、配对 / 配网与渲染工具，见 scripts/README.md
fixtures/stm32-h723/ STM32H723 CAN 电机 / IMU 模拟台架固件
hardware/            原理图网表与接线说明
docs/                专题文档，索引见 docs/README.md；图片在 docs/assets/
```

`build/`、`dist/`、`sdkconfig` 等构建产物和本机配置已被 `.gitignore` 排除，不提交到仓库。

<a id="docs"></a>

## 文档导航

完整的分类索引见 [docs/README.md](docs/README.md)。英文总览是 [README.md](README.md)；`docs/` 里的专题说明仍为中文。

| 主题 | 文档 |
| --- | --- |
| 桌面安装、连接与打包 | [Desktop](desktop/README.md) |
| 蓝牙配网与局域网通信 | [Wi-Fi](docs/WIFI.md) · [Linux 终端配网](docs/WIFI_PROVISION.md) |
| USB 直连与 USB 管理命令 | [USB](docs/USB.md) |
| 外部单片机串口接线与数据收发 | [UART](docs/UART.md) |
| 无上位机双机转发 | [ESP-NOW A / B](docs/DUAL_CAN.md) |
| 硬件、屏幕与指示灯 | [接线](hardware/README.md) · [本机面板](docs/LOCAL_PANEL.md) · [状态灯](docs/STATUS_LED.md) |
| 数据包、订阅与设置字段 | [通信协议](docs/PROTOCOL.md) |
| 电机与 IMU | [电机协议](docs/MOTOR_PROTOCOLS.md) · [型号目录](docs/MOTOR_CATALOG.md) · [DM-IMU-L1](docs/DM_IMU_L1.md) |
| 测试、性能与实测边界 | [测试指南](tests/README.md) · [性能说明](docs/PERFORMANCE.md) · [发布验证](docs/VALIDATION.md) |
| v2 三端适配 | [客户端说明与验收边界](docs/V2_HOSTS.md) · [Android](android/README.md) |
| 依赖与发行 | [依赖来源](docs/DEPENDENCIES.md) · [Release 交付要求](docs/RELEASING.md) |

## 使用范围

- **CAN / CAN FD**：两路同时工作，分别支持标准/扩展、数据/远程经典帧及 FDF/BRS/ESI、DLC→64 字节 FD 帧；接口正常参与 ACK，并非纯监听模式。
- **监控与查询**：电机界面提供反馈监测及达妙 CAN1 主动查询；Android 与桌面另有通用手动 CAN/FD 发送，载荷可含电机命令。固件保留历史脉冲入口，当前 UI 不提供完整运动控制；详见 [入口边界](docs/MOTOR_PROTOCOLS.md)。本机按键不会触发电机运动控制。
- **吞吐与记录**：查询频率和 UART 波特率是配置值，不代表端到端吞吐；高负载可能丢帧 / 丢字节，界面与 CSV 仅保留有界记录。
- **估算负载**：`LOAD EST.` 不包含位填充、错误帧或失败尝试，不能作为精确物理占用率。
- **双机桥接**：转发数据帧 / 字节，不能延伸 CAN 逐位仲裁或 ACK 时序；无线吞吐和距离需在实际环境验证。
- **验证范围**：主机模拟、界面预览、构建与打包检查分别验证对应的软件行为；真实 BLE / Wi-Fi / USB、屏幕及电机联调结果以相应文档和发布说明为准。

## 开发与反馈

按 [测试指南](tests/README.md) 安装 C 编译器、OpenSSL 开发库、Python 依赖、Node.js、Playwright 浏览器和 JDK 17，再运行：

```bash
PATH="$PWD/desktop/.venv/bin:$PATH" bash scripts/test-host.sh
desktop/.venv/bin/python -m unittest discover -s desktop/tests -v
```

以上假设已按前述步骤显式建立 `desktop/.venv` 并安装依赖；仅运行主机测试也可按测试指南使用独立虚拟环境。测试使用驱动桩、模拟数据或本机回环服务器，不连接真实 CAN / BLE 硬件。

欢迎通过 [Issues](https://github.com/QianmoNai/Wireless-CAN-Analyzer-v2/issues) 提交问题或建议，或通过 [Pull requests](https://github.com/QianmoNai/Wireless-CAN-Analyzer-v2/pulls) 改进代码与文档。反馈时请附上固件 / 客户端版本、操作系统、连接方式、设备型号、CAN / UART 速率及复现步骤，并移除日志中的密码和连接凭据。

## 许可证

[GNU GPL v3.0](LICENSE) · `GPL-3.0-only` · Copyright © 2026 QianmoNai。

嵌入的中文点阵字形子集采用 [SIL OFL 1.1](firmware/fonts/OFL-SourceHanSans.txt)，来源与生成方法见 [字库说明](firmware/fonts/README.md)。外部依赖与协议资料遵守各自许可。本项目不隶属于大疆、达妙或乐鑫，品牌与型号仅用于说明兼容设备。

---

<p align="center">
  <a href="https://github.com/QianmoNai/Wireless-CAN-Analyzer-v2">GitHub</a> ·
  <a href="https://gitee.com/qianmonai/Wireless-CAN-Analyzer">Gitee</a> ·
  <a href="https://github.com/QianmoNai/Wireless-CAN-Analyzer-v2/releases">Releases</a>
</p>
