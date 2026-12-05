# scripts

> **Language.** This index is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Doc index](../docs/README.md).

所有脚本都在仓库根目录执行，例如 `bash scripts/test-host.sh`。脚本之间通过同目录 import 共享代码（如 `usb_management.py`、`hardware_bench_lock.py`），所以保持平铺，不要单独移动某个文件。

## 主机测试入口（不接硬件，CI 运行）

| 脚本 | 用途 |
| --- | --- |
| `test-host.sh` | 固件 C 主机测试、Java、共享 WebView 页面测试的总入口，见 [tests/README.md](../tests/README.md) |
| `test-host.ps1` | Windows 通过隔离的 WSL 工具链运行 `test-host.sh` |

## 实机测试（显式启用，不进 CI）

需要连接真实分析仪，多数还需要 STM32H723 CAN 模拟台架（[fixtures/stm32-h723](../fixtures/stm32-h723/README.md)）或手机。运行前先退出占用设备的上位机。

| 类别 | 脚本 |
| --- | --- |
| CAN | `test-can-hardware.py`、`test-can-bitrates-hardware.py`、`test-can-feedback-hardware.py`、`test-can-load-hardware.py`、`test-can-query-toggle-hardware.py` |
| 双机 CAN | `test-dual-can-hardware.py`、`test-dual-can-load-hardware.py`、`test-dual-can-recovery.py`、`dual-uart-measure.py` |
| BLE | `test-ble-startup-hardware.py`、`test-ble-stress.py` |
| USB / UART | `test-serial-hardware.py`、`test-serial-stress.py`、`test-usb-command-admission-hardware.py`、`test-usb-delivery-loss-hardware.py`、`test-usb-management-isolation-hardware.py`、`test-usb-reconnect-hardware.py` |
| Android | `test-android-can-hardware.py`、`test-android-config-import-hardware.py` |
| Wi-Fi | `test-hotspot.py`（见 [WIFI_HOTSPOT.md](../docs/WIFI_HOTSPOT.md)）、`wifi-tls-check.py`、`wifi-txtest-scan.py` |

共享模块：`hardware_bench_lock.py`（台架独占锁）、`usb_management.py`（USB 管理通道）、`ble_stress.py`、`uart_stress_fixture.py`、`linux_tcp_info.py`、`motor_feedback_reference.py`。

## 配对、配网与设置工具

| 脚本 | 用途 |
| --- | --- |
| `wifi-provision.py` | 交互式 BLE 安全配网（历史工具，当前 C5 固件已关闭 BLE 配对），见 [WIFI_PROVISION.md](../docs/WIFI_PROVISION.md) |
| `serial-settings.py` | 通过原生 USB 管理通道查询或保存通信模式、CAN/UART 和波特率。应用内远程设置不含通信模式 |
| `ble-pair-usb.py`、`ble-pair-windows.py`、`android_pairing.py` | BLE 配对辅助（历史工具，当前固件不再配对） |
| `usb-pairing-display.py` | 在本机临时窗口显示 BLE 配对码（历史工具，当前固件不再开启配对窗口） |
| `dual-can-pair.py` | 两台 USB 连接的分析仪互相配对 |

## 渲染与素材生成

| 脚本 | 用途 |
| --- | --- |
| `render-panel-preview.py`、`render-panel-dual.py`、`render-panel-animation.py` | 用固件绘制代码生成 `docs/assets/local-panel/` 下的面板预览 |
| `render-panel-showcase.py` | 面板演示视频 |
| `render-android-showcase.py`、`capture-desktop-showcase.py`、`compose-app-pc-showcase.py` | App / 桌面端演示素材 |
| `generate-panel-font.py` | 重新生成固件内置的面板字体子集 |
| `read-eda-pins.py` | 从立创 EDA 工程读取原理图引脚 |
