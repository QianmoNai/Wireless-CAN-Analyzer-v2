# v2 2.0.4 三端适配

> **Language.** This guide is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Index](README.md).

固件、Android、Windows / Linux Desktop 统一为 **2.0.4**；Android versionCode=20004。目标硬件档案 v2.1 / ESP32-C5（无线CAN分析仪v2mini）。硬件版本由构建目标决定，没有读取硬件 EEPROM 或探测实物型号。

## v2mini 接线与无屏操作

2.0.4 的 GPIO2/7/6/5 映射与当前 EDA 复查一致；历史网表差异见 [硬件说明](ESP32_C5.md)。type28 schema 2 保持 20 字节，硬件 minor=1 区分 v2mini；不新增 panel/key 能力位。主机继续识别旧 v2.0 接线，未知身份不推断型号。UART 模式也保持周期身份。

共享界面新增“设备设置 → 远程设置”，复用现有 `0x19` / type22 读取和保存 CAN/UART 数据选择与 UART 波特率（通信模式不在主机端远程修改，主机命令过滤拒绝 mask bit0），取消“去设备屏幕操作”的提示。连接切换/超时不冒充保存成功。UART 固定 H1（TX/RX GPIO11/12），GPIO0/1 为 K1/K2；协议仍为 v1。三端版本为 2.0.4，Android versionCode=20004。

## 实现与兼容

Android 与两种桌面系统使用共享 WebView 资源解析可选 type28 身份事件，显示芯片、硬件配置、固件语义版本、协议版本、当前 CAN 接口和 Wi-Fi 频段能力。固件从实际 `esp_app_desc` 取得版本，从 CONFIG_CAN_LOCAL_PORT 取得 CAN 选择；仅增加每秒一个 20 字节控制事件。旧客户端忽略未知事件；新客户端连接旧固件时保留原功能并显示身份未知，不发送新的探测命令。无响应、断线与身份过期不会推断为 C5，也不按扫描名称判断硬件。

BLE 保持固定 UUID、20 字节 v1 包和原批量通知，Android 使用 BluetoothLeScanner / TRANSPORT_LE，Windows/Linux 使用 Bleak WinRT/BlueZ，均不使用经典蓝牙 SPP。CUSB、session、type20、ACK/控制优先级与命令不重放策略保持不变；身份不是 ACK 或原始 CAN 数据，不写入 CAN CSV。原能力位仍决定可用设置和订阅功能。协议或 C5 硬件/固件主版本不匹配时显示核对提示；不因可选事件缺失阻断旧协议功能。

设备有两路物理 CAN：CAN1=CN6 / GPIO3/4，CAN2=CN5 / GPIO9/10。C5 固件同时创建两个 TWAI node，每路独立配置经典 CAN 或 CAN FD、只听/正常、过滤和错误恢复；所有帧事件带通道号。App 多通道和桌面多标签代表独立设备连接；“双机”仍是两台 ESP-NOW 设备。

板上 U2/U3 型号按用户确认记录为 NXP **TJA1051T/3**：VCC=5 V、VIO=3.3 V、S 接地为正常模式，支持 CAN FD 数据段最高 5 Mbit/s。身份 type28 schema 2 的 `fd_supported=1`、通道掩码 `0x03`、仲裁段上限 1 Mbit/s、数据段上限 5 Mbit/s 只对 C5 v2 报告；旧固件/旧芯片仍按单路经典 CAN 回退。

CAN FD 使用 type `0x1d` 事件和 `0x1e` 命令的 20 字节分片信封，携带 FDF/BRS/ESI、原始 DLC、数据长度、通道和 token；主机收到完整分片后才显示或导出，缺片不拼成短帧。

C5 Wi-Fi STA 自动双频。附近 Wi-Fi 由运行上位机的手机或电脑扫描（设备不再扫描），列表按信道显示 2.4 / 5 GHz，不列出 6 GHz；列表显示扫描信息，不表示当前连接或锁频；同名 SSID 由设备自动选 AP。原 STATUS 的诊断信道是最近一次 APPLY 快照，没有改成当前信道。未更改路由、网络、配网存储或安全校验；ESP-NOW 固定 2.4 GHz。

2.0.4 的验收记录不覆盖 OTA。2.0.5 桌面端新增 [C5 双分区 Wi-Fi OTA](OTA.md)。设置页明确禁止把 v1、S3 或 ESP32 镜像刷到 C5；README 移除把 v1 发行包标成当前下载的入口。factory 分区没有 OTA 槽；未来固件包必须用 C5 构建目录的 flash_args 和 `--chip esp32c5`，保留工具芯片检查，不使用 `--force`。旧的 v1 固定设备配网 CLI 只作台架工具保留，C5 使用 GUI 配网。

## 离线验证

```bash
# 只读使用 v1 venv；不写 v1 工作区
CAN_TEST_NO_KEY_FILES=1 PYTHONDONTWRITEBYTECODE=1 "$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin/python" \
  -m unittest discover -s desktop/tests -v
PATH="$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin:$PATH" \
  PYTHONDONTWRITEBYTECODE=1 CAN_TEST_NO_KEY_FILES=1 bash scripts/test-host.sh
bash android/build.sh
source "$HOME/.espressif/tools/activate_idf_v6.0.2.sh"
bash firmware/idf.sh build
QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 \
  "$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin/python" \
  desktop/main.py --smoke desktop/dist/v2-smoke.png
```

C 身份测试覆盖 C5 CAN1/CAN2、旧 S3/ESP32、版本和保留字段、控制分类；实际 CAN owner 测试检查周期身份。桌面单元测试覆盖 BLE/Wi-Fi/USB、四种订阅状态和 UART 模式下控制信息越过停滞的数据通道。Android 纯 Java 接收队列测试验证 type28 管理事件。共享界面在手机/桌面尺寸验证 C5 两端口、旧固件、异常字段、版本不匹配、过期/断线清理与双频扫描。Qt 模拟运行生成卡片、详情、CAN、设置、双频扫描与 UART 截图，所有图片使用合成数据。

Windows 与 Linux 共用代码；当前本机为 Linux，未进行 Windows 打包/启动或 WinRT 实连。Android 用 SDK 工具构建 APK，仓库不使用 Gradle；纯 Java 测试不等于真机 instrumentation。最终运行中，桌面 3 项 TLS 集成和 Java TLS keystore 集成按无新私钥约束跳过，v1 历史 TLS 对比因仓库无对应旧提交跳过；其余当前测试仍运行。

## 上板待验

- USB 原生口的 CUSB HELLO/session/心跳、重连、二进制流和新身份周期上报；核对实际设备型号、固件与连接器。
- CAN1/CAN2 分别构建部署后核对 CN6/CN5、125/250/500/1000 kbit/s、STD/EXT/RTR、发送确认、错误恢复；确认未选总线不混入会话。
- Android 手机、Windows WinRT、Linux BlueZ 的扫描、连接、MTU23/批量通知、安全配对、断线重连与后台生命周期。
- 2.4/5 GHz AP 的扫描/自动选择、TLS/发现、跨频段局域网互访、Wi-Fi 与 2.4 GHz ESP-NOW 模式切换。
- H1 GPIO11/12 双向字节、三颗 GPIO 活动灯（GPIO2/7/6）、GPIO5 设置灯、K1/K2、WS2812、3 kHz 无源蜂鸣器；不能把元数据支持当作外设实测。
- 单核持续负载、NVS 写入/TLS 并发、队列丢弃、任务栈/heap 与物理 CAN 目的端收包。历史 v1 实测仍只属于原台架条件。

## v2mini 本轮离线验证

2.0.4 本轮结果见 `/home/qianmo/grokbot/v2mini-ledfix-summary.md`；构建/模拟均不代表实板验证。
