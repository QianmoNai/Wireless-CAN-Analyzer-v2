# CAN Scope Android 2.0.4

> **Language.** This guide is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Doc index](../docs/README.md).

适用于 Wireless-CAN-Analyzer-v2 / ESP32-C5，Android 8.0+。桌面名称为 **CAN Scope v2**，应用 ID 为 `dev.qianmo.canview.v2`，versionName=2.0.4，versionCode=20004。可与 v1（`dev.qianmo.canview`）同时安装，两者分别保存设备配置、连接记录和权限。首次安装独立 v2 会创建新的应用数据，可手动导入兼容的配置备份。

## 使用 v2

1. 设备选择 BLE 模式，App 选择“BLE 低功耗蓝牙”，扫描带原 CAN Scope service UUID 的设备并直接连接，当前固件无需配对码。扫描名称不用于判断芯片；连接后在“设备设置 → 设备信息”核对 ESP32-C5、硬件配置 v2.1（v2mini） 和固件 2.0.17。BLE GATT 不依赖经典蓝牙 SPP；保留原 Android 版本对应的蓝牙权限。
2. 查看当前 CAN 端口：CAN1 对应 CN6（TX GPIO3 / RX GPIO4），CAN2 对应 CN5（TX GPIO9 / RX GPIO10）。C5 身份事件报告两路和 `fd_supported=1`；两路可同时显示，经典 CAN/CAN FD 帧按通道着色，FD 显示 FDF/BRS/ESI、DLC 和最多 64 字节。旧固件无能力位时回退单路经典 CAN。
3. Wi-Fi 配网通过 BLE 完成：在“设备设置 → Wi-Fi 配置”读取状态、扫描并保存网络，不需要系统配对或配对码；局域网连接使用 TLS 1.2 加密。C5 支持 2.4 / 5 GHz，扫描列表显示频段和信道，旧设备/旧扫描结果不猜测未知频段。相同 SSID 由设备自动选 AP，不锁频。配网后把设备与 App 切到 Wi-Fi，同一可互访的局域网即可；手机和设备可以在不同频段。ESP-NOW 双机仍固定 2.4 GHz。
4. UART 沿用原功能；C5 的 H1 为 3.3 V TTL UART1，TX GPIO11 / RX GPIO12，外设 TX 接设备 RX。WS2812 与蜂鸣器由固件反馈状态，App 不提供未实现的外设开关。

## 首页与应用设置

- **设备总览**：首页列出已添加的设备 1～N 及连接状态，下方汇总所有电机与 IMU 卡片，可按设备筛选，点击卡片进入详情，左滑删除、右滑配置、长按拖动排序。「＋ 设备」添加新的设备页。“设备 N”指一台分析仪，“CAN1 / CAN2 通道”指它的物理 CAN 口。
- **应用设置**：底部标签栏「应用设置」集中外观与帧记录上限。外观支持浅色 / 深色 / 跟随系统，8 种预设主题色或任意自定义颜色，深色背景（纯黑 / 深灰 / 主题色调）、圆角（紧凑 / 标准 / 圆润）和文字对比度，「恢复默认外观」一键还原。
- **统一外观**：外观保存在原生层，首页和所有设备页同步生效，原生标签栏、下拉选项（主题化底部选择面板）和删除 / 关闭 / 恢复配置等确认弹窗也跟随主题色与圆角。

## 开发者模式（电机控制）

与桌面端相同，默认关闭，**不保存**：每次启动 App 都自动关闭。

- **开启**：「应用设置 → 开发者模式」。打开开关会弹出原生风险提示，点「我已了解风险，开启」后才生效；取消、App 进入后台或页面不在前台时都保持关闭。开关状态对所有设备页同步。
- **控制面板**：开启后出现在各设备页「电机配置」顶部。选择本设备已添加的电机 → 「接管并使能」（达妙同时发使能 `FF×7 FC`）→ 单次或 20 / 50 / 100 Hz 持续发送给定；达妙另有清除错误 / 设零点。「停止 / 失能」立即停机。支持范围与桌面端一致：达妙 MIT / 位置速度 / 速度模式，大疆 C620 / C610 / GM6020（电压模式，±25000）；IMU、GM3510、力位混合不支持。原生层会再校验型号、ID、量程和给定值，越界直接拒绝。
- **断线保护**：接管前先向设备预置停止帧（命令 `0x24`），设备确认后才发送任何电机帧；旧固件拒绝 `0x24` 时不接管。接管期间 App 每 100 ms 续租；主动断开、App 进入后台、关闭设备页、关闭开发者模式、页面重新加载或 3 秒无页面心跳时，先发看门狗停止，再直接发停止帧（达妙失能 / 大疆整组 0）。意外断线时 App 已发不出指令，由设备端看门狗在 300 ms 无心跳后自动发送停止帧。设备切到 UART 或切换通信模式时控制随之结束。
- **共用写通道**：BLE 一次只能有一个写请求，电机指令、设置、查询和手动发送共用这一条通道。停止帧和续租优先，持续给定在通道忙时顺延，实际频率可能低于所选频率；接管期间不能修改设备设置，需先停止。
- 没有在实机电机上验证；无线链路或 CAN 总线故障仍可能让停止延迟或失败，**不能替代急停开关**。协议见 [PROTOCOL.md](../docs/PROTOCOL.md) 的 “Developer-mode motor guard”。

旧固件缺少身份报告时显示“未知”，仍按原能力位使用功能。协议/硬件/固件主版本不匹配会提示核对；身份超时和断线不沿用旧信息。App 没有 OTA、选择固件文件或刷写入口；C5 禁止使用 v1 / S3 / ESP32 镜像，只使用本仓库 `esp32c5` 的镜像与生成地址。详见 [C5 固件](../docs/ESP32_C5.md)、[v2 三端验收](../docs/V2_HOSTS.md)。

## 构建与离线测试

需要 JDK 17+、Android SDK Platform 35、Build Tools 35.0.0、Python 3；项目采用直接 SDK 工具链，**不依赖 Gradle**。

```bash
bash android/build.sh
```

输出 `android/dist/CAN-Scope-v2-debug.apk`，dist/APK/build 均已被 `.gitignore` 忽略。构建脚本在用户目录保存开发签名；本次复用已有签名，没有生成或复制私钥。构建/签名成功不能证明手机安装、系统配对、后台生命周期或无线吞吐。

纯 Java 单元测试和共享 WebView 测试由仓库主机 runner 执行（无实体扫描、连接或串口）：

```bash
PATH="$PWD/desktop/.venv/bin:$PATH" \
  PYTHONDONTWRITEBYTECODE=1 CAN_TEST_NO_KEY_FILES=1 bash scripts/test-host.sh
node tests/test_device_info.cjs
```

`CAN_TEST_NO_KEY_FILES=1` 跳过生成临时私钥的 Java TLS keystore 集成，其他当前 TLS 故障注入和纯 Java 测试照常运行。截图/模拟数据不作为真实 Android 手机与 C5 端到端通信证明。

当前 v2mini 无本地显示，支持 K1/K2。长按 K1 约 1 秒切换通信模式，长按 K2 约 1 秒切换 CAN / UART。应用内“设备设置 → 远程设置”只读取或保存 CAN / UART 和 UART 波特率，不修改通信模式。UART 固定 H1（TX GPIO11 / RX GPIO12），GPIO0/1 为 K1/K2；详细针序和历史 v2 差异见 [硬件说明](../docs/ESP32_C5.md)。
