# CAN Scope Android 2.0.4

适用于 Wireless-CAN-Analyzer-v2 / ESP32-C5，Android 8.0+。桌面名称为 **CAN Scope v2**，应用 ID 为 `dev.qianmo.canview.v2`，versionName=2.0.4，versionCode=20004。可与 v1（`dev.qianmo.canview`）同时安装，两者分别保存通道配置、连接记录和权限。首次安装独立 v2 会创建新的应用数据，可手动导入兼容的配置备份。

## 使用 v2

1. 设备选择 BLE 模式，App 选择“BLE 低功耗蓝牙”，扫描带原 CAN Scope service UUID 的设备并连接。扫描名称不用于判断芯片；连接后在“设备设置 → 设备信息”核对 ESP32-C5、硬件配置 v2.1（v2mini） 和固件 2.0.4。BLE GATT/LE Secure Connections 不依赖经典蓝牙 SPP；保留原 Android 版本对应的蓝牙权限。
2. 查看当前 CAN 端口：CAN1 对应 CN6（TX GPIO3 / RX GPIO4），CAN2 对应 CN5（TX GPIO9 / RX GPIO10）。C5 身份事件报告两路和 `fd_supported=1`；两路可同时显示，经典 CAN/CAN FD 帧按通道着色，FD 显示 FDF/BRS/ESI、DLC 和最多 64 字节。旧固件无能力位时回退单路经典 CAN。
3. Wi-Fi 配网仍通过安全 BLE，在系统配对窗口输入主机显示的临时六位码。C5 支持 2.4 / 5 GHz，扫描列表显示频段和信道，旧设备/旧扫描结果不猜测未知频段。相同 SSID 由设备自动选 AP，不锁频。配网后把设备与 App 切到 Wi-Fi，同一可互访的局域网即可；手机和设备可以在不同频段。ESP-NOW 双机仍固定 2.4 GHz。
4. UART 沿用原功能；C5 的 H1 为 3.3 V TTL UART1，TX GPIO11 / RX GPIO12，外设 TX 接设备 RX。WS2812 与蜂鸣器由固件反馈状态，App 不提供未实现的外设开关。

旧固件缺少身份报告时显示“未知”，仍按原能力位使用功能。协议/硬件/固件主版本不匹配会提示核对；身份超时和断线不沿用旧信息。App 没有 OTA、选择固件文件或刷写入口；C5 禁止使用 v1 / S3 / ESP32 镜像，只使用本仓库 `esp32c5` 的镜像与生成地址。详见 [C5 固件](../docs/ESP32_C5.md)、[v2 三端验收](../docs/V2_HOSTS.md)。

## 构建与离线测试

需要 JDK 17+、Android SDK Platform 35、Build Tools 35.0.0、Python 3；项目采用直接 SDK 工具链，**不依赖 Gradle**。

```bash
bash android/build.sh
```

输出 `android/dist/CAN-Scope-v2-debug.apk`，dist/APK/build 均已被 `.gitignore` 忽略。构建脚本在用户目录保存开发签名；本次复用已有签名，没有生成或复制私钥。构建/签名成功不能证明手机安装、系统配对、后台生命周期或无线吞吐。

纯 Java 单元测试和共享 WebView 测试由仓库主机 runner 执行（无实体扫描、连接或串口）：

```bash
PATH="$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin:$PATH" \
  PYTHONDONTWRITEBYTECODE=1 CAN_TEST_NO_KEY_FILES=1 bash scripts/test-host.sh
node tests/test_device_info.cjs
```

`CAN_TEST_NO_KEY_FILES=1` 跳过生成临时私钥的 Java TLS keystore 集成，其他当前 TLS 故障注入和纯 Java 测试照常运行。截图/模拟数据不作为真实 Android 手机与 C5 端到端通信证明。

当前 v2mini 无本地显示，支持 K1/K2，通过“设备设置 → 远程设置”读取或保存通信模式、CAN/UART 和波特率。UART 固定 H1（TX GPIO11 / RX GPIO12），GPIO0/1 为 K1/K2；详细针序和历史 v2 差异见 [硬件说明](../docs/ESP32_C5.md)。
