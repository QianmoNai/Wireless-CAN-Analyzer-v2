# ESP32-C5 v2mini 固件升级

> **Language.** This guide is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Index](README.md).

## 首次通过 USB 迁移

历史 C5 2.0.4 使用单个 factory 分区。本仓 C5 源码基线为 2.0.17；OTA 能力还取决于分区表和构建配置，不能仅凭版本号判断。首次迁移需要给设备写入同一次 C5 构建生成的 bootloader、分区表、应用和 OTA 初始数据。迁移会重启设备，请先结束采集。NVS 保持在 0x9000，大小为 0x6000，烧录时保留该区域。

1. 按仓库说明激活 ESP-IDF 6.0.2 并运行 `bash firmware/idf.sh build`。复用旧 sdkconfig 时将 `CONFIG_PARTITION_TABLE_CUSTOM_FILENAME` 设为 `"partitions.esp32c5.csv"` 并启用 `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`；也可用新的 `CAN_IDF_BUILD_DIR` 生成默认配置。
2. 关闭占用分析仪原生 USB 的程序。通过 ESP-IDF 环境执行 `bash firmware/idf.sh -p <原生USB端口> flash`。Windows 可在包含 flash_args 的 USB 迁移包解压目录中使用 esptool 5.x，例：`python -m esptool --chip esp32c5 --port COM54 write-flash "@flash_args"`。先核对实际端口，CH340 是 UART 对端。请勿执行全片擦除。
3. 等待设备启动，核对固件身份与本次目标镜像的版本及完整 ELF 构建 SHA 一致。初次完整烧录将启动选择初始化至 ota_0；以后的日常更新使用桌面端。

## 通过桌面端升级

1. 通过蓝牙连接读取设备网络状态和 IP，切换至 Wi-Fi，在桌面端通过 Wi-Fi 连接目标设备。
2. 确认设备已具有 OTA 双分区布局后，在目标通道的「更多 → Wi-Fi 固件升级…」选择由本项目 C5 目标生成的 `can_scope_v2mini.bin`，确认后暂停当前通道采集。
3. 上位机通过 TLS 1.2 连接发送 OTA 握手（不校验证书指纹、不提交令牌）。设备在备用分区接收镜像，检查目标芯片、项目名、传输 SHA-256 和 ESP-IDF 镜像有效性。校验完成后上位机才提交切换启动分区的请求。
4. 新固件在两路 CAN 初始化和 TLS 服务监听就绪后确认启动。启动自检失败或新固件在确认前复位时，具有有效上一版本的设备会回滚。桌面端等待设备重新上线并比对 ELF 构建标识，成功后可以重新连接采集。

## 通过桌面端 USB 有线烧录

适用于已通过 **USB直连** 连上桌面端的设备，也可用于 Wi-Fi 不便时的日常更新。

1. 按 [USB 直连](USB.md) 连接设备，等待标签页显示「USB · 已连接」。
2. 把 `can_scope_v2mini.bin` 拖进桌面端窗口，或使用「更多 → USB 有线烧录…」选择文件。镜像必须通过与 Wi-Fi OTA 相同的检查：ESP32-C5、项目名 `can_scope_v2mini`、附加 SHA-256、不超过应用分区。只接受单个本地 `.bin`；拖入多个文件或网址会被忽略。当前设备通过 Wi-Fi 连接时，拖入同一文件会改走 Wi-Fi OTA。
3. 确认后桌面端暂停采集、释放串口，由 [esptool](https://github.com/espressif/esptool) 通过原生 USB Serial/JTAG 的 DTR/RTS 让芯片进入 ROM 下载模式。它先读取设备 0x8000 处的分区表并核对表尾 MD5；所有分区须位于分区表之后、互不重叠，应用分区须 64 KiB 地址 / 4 KiB 大小对齐，otadata 须为两个对齐扇区，否则不写入。有 factory 分区时写 factory，否则写 ota_0；镜像写入后按 MD5 校验，再擦除 otadata，使二级引导启动刚写入的分区，最后硬复位。应用镜像头保持原样（`keep`），NVS、phy_init 与另一 OTA 分区不改动。
4. 设备重启后桌面端按保存的 VID/PID/序列号自动重连；HELLO 成功即表示新应用已运行。

**恢复无法启动的设备。** 有线烧录不需要应用会话：只要该标签页曾经通过 USB直连 连接过这台设备（保存了端口或 VID/PID/序列号），即使应用已无法启动、标签页显示未连接，仍可把镜像拖入同一标签页，确认框会提示按上次连接的 USB 设备进入 ROM 下载模式。从未通过 USB 连接过的标签页会拒绝：请先扫描连接一次；若应用已无法建立连接，改用上文 esptool 命令行完整烧录。

取舍：当前应用固件没有 USB 升级命令（CUSB 每帧只有 20 字节载荷，且应用异常时无法自救），因此有线路径直接使用芯片 ROM 下载模式，不依赖正在运行的应用。代价是不经过 OTA 的回滚流程：写入的是首个启动分区而不是备用分区，若写入中途断线，设备可能无法启动，需按上一段在同一标签页重新拖入；分区表、bootloader 变更仍按上文「首次通过 USB 迁移」完整烧录。启用加密分区的设备会被拒绝。多个标签页同时烧录时依次进行；排队或尚未开始写入时取消会直接停止且不写入，写入开始后取消或关闭标签页会等待这次写入结束再释放串口。

传输中断且尚未提交启动切换时，原启动分区保持有效。若在提交切换后失联，以重新连接的设备身份为准。无线入口只接收应用镜像，bootloader 和分区布局变更仍需 USB。镜像来自操作者选择的可信构建；默认配置使用 TLS 传输加密和镜像哈希，没有设备身份认证、发布者签名或 Secure Boot；同一局域网内能访问设备的主机都可以发起 OTA。
