# 独立 Wi-Fi TX 实验（v2 ESP32-C5）

> **Language.** This note is in Chinese. [English overview](../../../README.md) · [中文总览](../../../README.zh-CN.md). This firmware is a transmit experiment, not the product image.

默认目标为 ESP32-C5；`CAN_IDF_TARGET=esp32s3` 可构建继承的 S3 实验。它与主固件完全独立，使用专用缓存，不链接 CAN/BLE/CUSB 或用户设置代码。本次只构建，未烧录、扫描或连接设备。

```bash
source /home/qianmo/.espressif/tools/activate_idf_v6.0.2.sh
bash firmware/tests/wifi_txtest/build.sh build
# 主机日志解析测试，不调用无线扫描：
python3 -m unittest discover -s firmware/tests/wifi_txtest -p test_scan.py -v
```

构建缓存：`${HOME}/.cache/can-scope-wifi-txtest/<真实路径哈希>/<target>`，可用 `WIFI_TXTEST_BUILD_DIR` 指定纯英文目录。`build.sh` 只接受 `build` / `app`，不执行烧录。Flash 暂定 4 MiB DIO/40 MHz，分区表与主固件相同。C5 bootloader 偏移由 IDF 生成，不沿用 S3 偏移。

上板运行时，此实验创建 `CANScope-TX-*` **开放 SoftAP**，固定 **2.4 GHz 信道 1、HT20**。它有意不测试 C5 的 5 GHz/Wi-Fi 6、BLE 共存或正常 STA/TLS/CAN 路径。默认请求 TX=84 quarter-dBm，由驱动/法规限制；`WIFI_TXTEST_POWER_QDBM=8..84` 可调整。读回上限不是瞬时功率测量。

不初始化 NVS，Wi-Fi 使用 RAM 存储，关闭 Wi-Fi/PHY NVS 和 PHY 分区读取；不擦除原有设置或 BLE bonds。编译守卫要求 C5/S3 且无蓝牙、无 Wi-Fi/PHY 持久化。USB 控制台只用于这个独立实验的状态日志，与主固件 CUSB 用途不同。

没有明确硬件授权时，不烧录、不打开串口、不调用扫描脚本。日后若执行实验，先保存当前主固件和对应 C5 分区信息，按实际板型确认供电与天线；恢复也只能使用该目标构建的镜像。开放 AP 能被看到只证明部分 TX 路径，加入成功也不等于正常 STA/TLS 或 CAN 已验收。
