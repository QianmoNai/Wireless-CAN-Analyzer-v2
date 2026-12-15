<h1 align="center">Wireless CAN Analyzer</h1>

<p align="center">
  <img src="docs/assets/device/front.jpg" alt="Wireless CAN Analyzer front enclosure with buttons and a red indicator LED" width="360"><br>
  <sub>Real device · Front view, photographed on December 3, 2026.</sub>
</p>

<p align="center">
  <strong>CAN Scope · Watch CAN and UART traffic from a phone or a computer.</strong><br>
  ESP32-C5 firmware · Android app · Windows / Linux desktop · v2mini board (no display)
</p>

<p align="center">
  <a href="#hardware"><img src="https://img.shields.io/badge/Hardware-ESP32--C5-65e6cb?style=flat-square&amp;labelColor=17212f" alt="ESP32-C5"></a>
  <a href="#connections"><img src="https://img.shields.io/badge/Connect-BLE_%7C_Wi--Fi_%7C_USB-88baff?style=flat-square&amp;labelColor=17212f" alt="BLE, Wi-Fi, and USB"></a>
  <a href="docs/DUAL_CAN.md"><img src="https://img.shields.io/badge/Bridge-ESP--NOW-f4cf72?style=flat-square&amp;labelColor=17212f" alt="ESP-NOW bridge"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-ccd6e0?style=flat-square&amp;labelColor=17212f" alt="GPL-3.0-only"></a>
</p>

<p align="center">
  <a href="#what-it-is">What it is</a> ·
  <a href="#platforms">Platforms</a> ·
  <a href="#connections">Connections</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#build">Build and flash</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="README.zh-CN.md"><strong>中文</strong></a>
</p>

**Wireless-CAN-Analyzer-v2 (CAN Scope v2)** targets the **ESP32-C5** on the **v2mini** board. The tree currently builds C5 firmware **2.0.20**, desktop **2.0.12**, and Android **2.0.12**. Pins follow the latest v2mini EDA review. On-board C5 communication has not been accepted as verified in this repository. Inherited v1 release notes, photos, and ESP32-S3 bench records do not mean the C5 build is released or proven on hardware. See [ESP32-C5 notes](docs/ESP32_C5.md) and [v2 host boundaries](docs/V2_HOSTS.md).

[中文总览](README.zh-CN.md) · topic guides in [docs/](docs/README.md) are written in Chinese and indexed in both languages.

<a id="real-device"></a>

## Real device

Photos of the real hardware taken on December 3, 2026, with cropping and background cleanup for presentation. These show the enclosure and connectors; they do not establish verified C5 communication.

<table>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/device/ports.jpg" width="360" alt="XT30 and data ports with blue indicator LEDs"><br><strong>XT30 and data ports</strong></td>
    <td align="center" width="50%"><img src="docs/assets/device/usbc.jpg" width="360" alt="USB-C edge with a connected cable, two buttons, and a red indicator LED"><br><strong>USB-C and buttons</strong></td>
  </tr>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/device/antenna.jpg" width="360" alt="External antenna lead extending from the enclosure"><br><strong>External antenna</strong></td>
    <td align="center" width="50%"><img src="docs/assets/device/switch.jpg" width="360" alt="Side view of the enclosure and toggle switch"><br><strong>Side toggle switch</strong></td>
  </tr>
</table>

<a id="what-it-is"></a>

## What it is

CAN Scope is a CAN / UART debug tool for robots and embedded boards. One analyzer talks to an Android app or a Windows / Linux desktop over Bluetooth LE, a LAN, or native USB. The clients show raw frames, decoded motor and IMU feedback, and live curves, and they can carry an external microcontroller’s UART byte stream.

v2mini has no LCD and no backlight. It has K1/K2 keys, four indicator LEDs, a WS2812, and a passive buzzer. Two analyzers can also form an ESP-NOW bridge and forward CAN or UART with no phone or PC attached.

<a id="platforms"></a>

## Platforms

| Piece | Where | Current source version | Role |
| --- | --- | --- | --- |
| Firmware | [`firmware/`](firmware/) | **2.0.20** on ESP32-C5. ESP32-S3 and classic ESP32 builds stay at **2.0.4** | Analyzer. Default IDF target is `esp32c5` |
| Android | [`android/`](android/README.md) | **2.0.12** (`versionCode` 20012, id `dev.qianmo.canview.v2`) | Phone client. Android 8.0+ (`minSdk` 26). Can be installed beside the v1 app |
| Desktop | [`desktop/`](desktop/README.md) | **2.0.12** | Windows 10/11 x64 and Linux client. Python 3.12 and Qt. Same WebView pages as Android |
| Bench fixture | [`fixtures/stm32-h723/`](fixtures/stm32-h723/README.md) | — | STM32H723 CAN motor / IMU **simulator** for hardware tests. Not a product client |
| Hardware notes | [`hardware/`](hardware/README.md) | Profile **v2.1** | Pin notes for v2mini. The profile is a build target, not a probed board ID |

The clients in this repository are Android, Windows, and Linux. A separate Wi-Fi transmit experiment lives in [`firmware/tests/wifi_txtest/`](firmware/tests/wifi_txtest/README.md). It is a bench image, separate from the product firmware, and it has no CAN path.

The device-info event reports the chip, hardware profile, firmware version, and CAN-channel capability. v2mini is profile **2.1**. CAN1 is CN6 (GPIO3/4) and CAN2 is CN5 (GPIO9/10). The C5 firmware brings up both controllers; each can run classic CAN or CAN FD. `CONFIG_CAN_LOCAL_PORT` only picks the legacy single-port default. Both controllers stay enabled.

<a id="preview"></a>

## Interface preview

Screenshots use simulated data. Desktop images come from `python desktop/main.py --smoke` on Linux. Android images are the app WebView pages rendered in a browser. Older on-device screen art applies only to the historical panel and the S3-compatible target. v2mini has no display.

### Desktop: device tabs and live curves

![CAN Scope on Linux: device tabs, connection cards, and motor setup, using simulated data](docs/assets/desktop/preview-overview.png)

<details>
<summary>Motor curves, CAN frames, and application settings</summary>

![Motor detail and live curves, simulated data](docs/assets/desktop/preview-detail.png)

![CAN frame monitor and a single send, simulated data](docs/assets/desktop/preview-live.png)

![Application settings: theme and frame-history limit](docs/assets/desktop/preview-app-settings.png)

</details>

### Android: device overview and appearance

<table>
  <tr>
    <td align="center" width="33%"><strong>Several devices</strong></td>
    <td align="center" width="33%"><strong>App settings</strong></td>
    <td align="center" width="33%"><strong>Dark custom theme</strong></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/assets/android/overview.png" width="240" alt="Android device overview, simulated data"></td>
    <td align="center"><img src="docs/assets/android/app-settings.png" width="240" alt="Android appearance settings"></td>
    <td align="center"><img src="docs/assets/android/theme-dark.png" width="240" alt="Android dark theme"></td>
  </tr>
</table>

<a id="features"></a>

## What the clients do

| Area | Behavior in the current tree |
| --- | --- |
| Several analyzers | Android home lists devices 1–N. Desktop keeps up to four device tabs. Each device stores its own connection, motors, and history |
| CAN | RX / TX, CAN ID and channel filters, TX failure reasons, FD flags, and device-side frame rates. Desktop can send one classic CAN or CAN FD frame |
| Motors and IMU | DJI and Damiao feedback, including temperature where the protocol has it. Damiao DM-IMU-L1 acceleration, rate, attitude, and quaternion |
| Curves | Per-device detail, fullscreen curves, and sample windows. Damiao feedback polling is 1–1000 Hz, default 100 Hz, and is not restored after reconnect |
| [Zhangdatou UART motors](docs/UART.md#张大头电机) | Emm42 V5.0 and X42S (Emm or X firmware). Listen for feedback or request a single read on Android and desktop |
| UART | HEX or UTF-8, optional newline, pause, and clear. Eight baud rates, default 115200 8N1 |
| Settings and logs | Import and export device and motor configuration. Desktop can export the CAN records it still holds as CSV |
| Appearance | Light, dark, or follow the system. Preset or custom colors, dark background, corner radius, and text contrast. Shared by every device tab |
| On the board | Activity LEDs for CAN1 / CAN2 / UART (GPIO2 / 7 / 6), a settings LED (GPIO5), WS2812 link color, and a 3 kHz passive buzzer. K1 / K2 as below |
| Remote settings | Over an existing connection, read or save **CAN vs UART** and the **UART baud**. Link mode stays on K1, or on the USB management command |

“Device 1–N” is one analyzer attached to the client. “CAN1 / CAN2” are the two physical CAN ports on that analyzer. Each analyzer uses one link mode at a time and one data type, CAN or UART. In bridge mode both ends must use the same data type. A CAN bridge joins two separate buses; it does not extend bit-level arbitration or ACK timing.

Decoded motor families and ranges are listed in [motor catalog](docs/MOTOR_CATALOG.md), [motor protocols](docs/MOTOR_PROTOCOLS.md), and [DM-IMU-L1](docs/DM_IMU_L1.md). The catalog includes DJI C620/M3508, C610/M2006, GM6020, and GM3510, plus Damiao presets (DM4310 and others) and a custom Damiao range. The current UI monitors feedback and can send one manual frame. Board keys do not command motor motion.

<a id="connections"></a>

## Connection and data modes

These are the modes the firmware and clients actually implement.

| Mode | Android | Desktop | How you select it |
| --- | :---: | :---: | --- |
| **Bluetooth LE** | Yes | Yes | GATT, not classic Bluetooth. Current C5 firmware does not bond and does not ask for a passkey. One host at a time |
| **Wi-Fi LAN** | Yes | Yes | Provision the STA from a BLE session, then put the device in Wi-Fi mode. Traffic uses TLS 1.2 on TCP 32323. UDP 32323 is discovery only |
| **Native USB** | — | Yes | USB Serial/JTAG on GPIO13 / 14. Desktop only. The same USB session carries CAN or UART data after HELLO |
| **ESP-NOW bridge** | No host | No host | Two v2mini boards, roles A and B, 2.4 GHz. Forwards CAN or UART between them |

C5 STA joins 2.4 GHz and 5 GHz networks. The phone or PC running the host app scans nearby Wi-Fi with its own radio (the device no longer scans); the list shows band and channel, and you pick a network and enter its password. The device chooses among matching SSIDs; the client has no band lock or channel lock. The phone or PC only needs a LAN path to the device, so the two sides can sit on different Wi-Fi bands. ESP-NOW stays on 2.4 GHz.

LAN TLS 1.2 encrypts the session. Current C5 firmware does not require BLE pairing for provisioning, and the clients do not pin the device certificate or present a token. Use it only on a network and a bench you trust. See [Wi-Fi](docs/WIFI.md).

### Keys on v2mini

| Action | Result |
| --- | --- |
| Long-press K1 (GPIO0) for about 1 second | Cycle the link: BLE → Wi-Fi → USB → device A (green) → device B (yellow) → BLE |
| Long-press K2 (GPIO1) for about 1 second | Toggle CAN / UART |
| Long-press K1 and K2 together for about 1 second | Toggle mute |
| In A/B mode, short K1 / K2, then a short press of both | K1 increments the bridge number; K2 decrements it. Short-press both to confirm. See [numbered pairing](docs/DUAL_CAN.md) |

SW1 and SW2 are hardware 120 Ω termination switches, not firmware controls.

### Remote settings vs link mode

**Device settings → Remote settings** in Android and on the desktop reads or writes command `0x19` with the data bit, the UART-baud bit, or both. The host allowlist accepts only those masks. A query still returns the current link mode inside event 22. Saving from this page leaves the link mode unchanged.

Link mode is changed on the board with K1, or from the desktop with the native USB management command before a data session:

```bash
desktop/.venv/bin/python scripts/serial-settings.py --port /dev/ttyACM0 --mode usb --data uart --baud 115200
```

Omit `--mode`, `--data`, and `--baud` to query only. This script is the USB management command. The in-app Remote settings page is a separate control and cannot set the link mode. Field rules are in [protocol](docs/PROTOCOL.md#persistent-remote-settings-firmware-1242) and [USB](docs/USB.md).

CAN arbitration bitrate (125 / 250 / 500 / 1000 kbit/s) is a separate control and applies only in CAN mode. The C5 controllers start at 1 Mbit/s arbitration and 2 Mbit/s data phase. The identity event reports a data-phase ceiling of 5 Mbit/s. The client bitrate control does not set that data-phase rate.

<a id="quick-start"></a>

## Quick start

1. **Hardware.** ESP32-C5, the firmware built from this tree, and 3.3 V CAN transceivers. Wire CANH / CANL, share ground, and fit termination at the bus ends. The v2mini design uses two NXP TJA1051T/3 transceivers. UART is 3.3 V TTL, TX crossed to RX.
2. **Client.** Install the Android app, or run the desktop app on Windows or Linux. New behavior needs a matching client and firmware.
3. **Link.** Select the device link mode with K1 (or the USB management command). Then pick the same entry in the client. BLE or desktop USB is the simplest first connection.
4. **Data.** In CAN mode, set the arbitration bitrate to match the bus and add motors or the IMU. In UART mode, choose the same baud as the external microcontroller (K2 or Remote settings).
5. **Look.** Open device detail for curves, or the raw CAN / UART view. Damiao polling is started by the user. The IMU streams on its own.

```text
Motor / IMU ── CAN transceiver ─┐                ┌── BLE ───── Android / Desktop
                                ├── ESP32-C5 ────┼── Wi-Fi ─── Android / Desktop
External MCU ── 3.3 V UART ─────┘       │        └── USB ───── Desktop
                                 LEDs + WS2812
```

| Goal | Next step |
| --- | --- |
| Bluetooth | Device in BLE mode (blue). Scan and connect. No passkey. Disconnect the other host first |
| LAN | Connect over BLE, save the network under Device settings → Wi-Fi, then switch the device and the client to Wi-Fi. [Wi-Fi](docs/WIFI.md) |
| USB to a PC | Device in USB mode (red). Plug the native USB port (GPIO13 / 14). Scan serial ports on the desktop. [USB](docs/USB.md) |
| External UART | Select UART and the baud, cross TX/RX, common ground. [UART](docs/UART.md) |
| Appearance | Application settings: mode, color, dark background, corners, contrast. Shared by all devices |
| Bridge with no host | Two v2mini boards on firmware 2.0.12 or later. One A, one B, same number, same data type. [Pairing](docs/DUAL_CAN.md) |

Wi-Fi OTA of the C5 application image is documented in [OTA](docs/OTA.md); the desktop app can download the firmware from the GitHub release page, check its published SHA-256 and install it without picking a file. When the desktop app is connected over native USB, dropping the application `.bin` onto the window flashes it over the cable through the ESP32-C5 ROM loader. A board that is still on the old single application partition must be migrated over native USB before that path works. The Android app has no firmware-flash screen.

<a id="hardware"></a>

## Hardware

Target: **ESP32-C5 + two NXP TJA1051T/3 CAN FD transceivers**. Default arbitration **1 Mbit/s**, data phase **2 Mbit/s**, data-phase ceiling **5 Mbit/s**. Flash size used by the build is **4 MiB**. PSRAM is not required. v2mini has no LCD, no TCA9534, and no backlight. The pinout below matches [`board_pins.h`](firmware/main/board_pins.h) and the 2026-11-13 v2mini EDA review. It has not been proven on a finished board. Check the PCB before fabrication. Details, including the older v2 differences, are in [ESP32-C5](docs/ESP32_C5.md) and [hardware notes](hardware/README.md).

| Function | C5 GPIO | Connects to |
| --- | --- | --- |
| CAN1 TX / RX | **3 / 4** | U2 → CN6 |
| CAN2 TX / RX | **9 / 10** | U3 → CN5 |
| K1 / K2 | **0 / 1** | Active-low to GND, internal pull-up |
| H1 UART TX / RX | **11 / 12** | H1.1 / H1.2, UART1 |
| CAN1 / CAN2 / UART / settings LEDs | **2 / 7 / 6 / 5** | Active-high. The first three pulse for 50 ms |
| WS2812 / buzzer | **15 / 8** | RGB status / 3 kHz passive buzzer |
| Native USB D− / D+ | **13 / 14** | Fixed USB pads. Module wiring is not shown in the schematic |

UART is fixed on H1. GPIO0/1 are only the keys. The repository netlist is historical evidence; the firmware pins are `board_pins.h`.

<a id="build"></a>

## Build, run, and flash

Run these from the repository root. More detail is in the linked guides.

### Desktop, from source

Python **3.12**, 64-bit, is the recommended version.

Create the environment and install dependencies explicitly from the repository root before the first source launch:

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

Later, run `bash desktop/start.sh` (Linux) or `desktop/start.bat` (Windows). The launchers use `desktop/.venv` by default and fail if it is missing; they do not install dependencies. Set `CAN_SCOPE_VENV` to use an existing environment with the desktop dependencies (relative paths resolve from the calling directory). Packaged applications include their runtime and do not require these steps. Linux graphics libraries, BlueZ, and serial-port permissions are in [desktop → run from source](desktop/README.md#从源码运行).

To freeze a folder you can ship, install `desktop/requirements-build.txt` on the target OS and run `python build.py` inside `desktop/`. Linux cannot cross-build the Windows executable. On a push to `main` or a manual run, the desktop workflow builds on Ubuntu 24.04 and Windows Server 2022 and uploads the packages to that run’s release draft. Pull requests only build and test. A draft is not a published suite. See [desktop packaging](desktop/README.md#打包) and [release requirements](docs/RELEASING.md).

### Android

JDK 17, Android SDK Platform 35, Build Tools 35.0.0, and Python 3. The build script does not use Gradle.

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
bash android/build.sh
```

Output: `android/dist/CAN-Scope-v2-debug.apk`. The script keeps a development keystore under the user directory. That keystore is not in git. See [Android](android/README.md).

### Firmware (ESP-IDF v6.0.2)

Install and export ESP-IDF, then:

```bash
source /path/to/esp-idf/export.sh
bash firmware/idf.sh build
bash firmware/idf.sh -p /dev/ttyACM0 flash
```

`firmware/idf.sh` defaults to `esp32c5`. Compatibility builds:

```bash
CAN_IDF_TARGET=esp32s3 bash firmware/idf.sh build
CAN_IDF_TARGET=esp32 bash firmware/idf.sh build
```

- C5 uses 4 MiB flash and does not need PSRAM. Confirm `board_pins.h` before you flash a board.
- The default build directory is `${XDG_CACHE_HOME:-$HOME/.cache}/can-scope-firmware/<path-hash>/esp32c5`. If that cache path is not ASCII, the script falls back to `/tmp/can-scope-$UID`. Set `CAN_IDF_BUILD_DIR` to an ASCII path if you need a fixed directory. Do not run two builds in the same directory.
- A normal flash keeps NVS. Do not full-chip erase if you need saved Wi-Fi and settings. Moving off the old single-app partition needs the C5 partition table. See [OTA](docs/OTA.md) and [Wi-Fi build notes](docs/WIFI.md).
- Opening `firmware/` in an IDE does not run `idf.sh`. If the project path is not ASCII, point the build directory and `compile_commands` at the same ASCII path.
- C5 images, flash offsets, and `flash_args` are not interchangeable with S3 or classic ESP32 images.

<a id="layout"></a>

## Repository layout

```text
firmware/            ESP-IDF firmware (default ESP32-C5 v2mini; S3 and ESP32 still build)
  main/              Firmware sources
  tests/wifi_txtest/ Separate Wi-Fi transmit experiment
android/             Android app. WebView assets in app/src/main/assets/ are shared with the desktop
desktop/             Windows / Linux client (Python + Qt)
  can_scope/         Desktop Python package
  tests/             Desktop unit tests and Qt bench scripts
tests/               Host C tests, Android Java tests, shared WebView tests
scripts/             Host-test entry, hardware benches, provisioning helpers. See scripts/README.md
fixtures/stm32-h723/ STM32H723 CAN motor / IMU simulator
hardware/            Schematic netlist notes and wiring
docs/                Topic guides. Index: docs/README.md. Images: docs/assets/
```

`build/`, `dist/`, and `sdkconfig` are gitignored.

<a id="documentation"></a>

## Documentation

| | |
| --- | --- |
| This page | English overview, shown by GitHub by default |
| [README.zh-CN.md](README.zh-CN.md) | Same overview in Chinese |
| [docs/README.md](docs/README.md) | Index of every topic guide, in English and Chinese |

The files under `docs/` are the existing Chinese guides. They were kept in place so their cross-links stay valid. Start at the index; each row says what the file covers.

| Topic | Guide |
| --- | --- |
| Desktop install, connect, package | [desktop/README.md](desktop/README.md) |
| Android install and build | [android/README.md](android/README.md) |
| C5 pins and firmware build | [docs/ESP32_C5.md](docs/ESP32_C5.md) |
| Wi-Fi provisioning and LAN | [docs/WIFI.md](docs/WIFI.md) · [terminal provisioner](docs/WIFI_PROVISION.md) |
| USB and the USB settings command | [docs/USB.md](docs/USB.md) |
| External UART | [docs/UART.md](docs/UART.md) |
| ESP-NOW A/B bridge | [docs/DUAL_CAN.md](docs/DUAL_CAN.md) |
| Wiring, historical panel, LEDs | [hardware](hardware/README.md) · [local panel](docs/LOCAL_PANEL.md) · [status LEDs](docs/STATUS_LED.md) |
| Packets, subscriptions, settings fields | [docs/PROTOCOL.md](docs/PROTOCOL.md) |
| Motors and IMU | [protocols](docs/MOTOR_PROTOCOLS.md) · [catalog](docs/MOTOR_CATALOG.md) · [DM-IMU-L1](docs/DM_IMU_L1.md) |
| Wi-Fi application OTA | [docs/OTA.md](docs/OTA.md) |
| Tests, performance, release checks | [tests](tests/README.md) · [performance](docs/PERFORMANCE.md) · [validation](docs/VALIDATION.md) |
| v2 firmware / Android / desktop fit | [docs/V2_HOSTS.md](docs/V2_HOSTS.md) |
| Dependencies and release checklist | [dependencies](docs/DEPENDENCIES.md) · [releasing](docs/RELEASING.md) |

<a id="limits"></a>

## Limits

- **CAN / CAN FD.** Both C5 ports run at once. Classic frames may be standard or extended, data or remote. FD frames carry FDF/BRS/ESI and up to 64 data bytes. The controller participates in bus ACK.
- **Motion.** Motor screens monitor feedback and can start Damiao status polling on CAN. Android and desktop can also send one manual classic or FD frame, and that payload can be a motor command. Anything beyond that single frame is outside the current UI. Board keys do not command motion. See [motor protocols](docs/MOTOR_PROTOCOLS.md).
- **Records.** Poll rate and UART baud are configuration values, not a promise of end-to-end throughput. Under load the device can drop frames or bytes. The UI and CSV keep a bounded history.
- **Load estimate.** `LOAD EST.` omits bit stuffing, error frames, and failed transmit attempts. It is not a measured bus duty cycle.
- **Bridge.** ESP-NOW forwards frames or bytes. It does not extend CAN arbitration or ACK timing. Range and throughput depend on the site.
- **What tests prove.** Host tests, UI previews, and package builds check software. They do not by themselves prove BLE, Wi-Fi, USB, the LEDs, or a live motor bus on C5. Bench procedures are under [tests](tests/README.md) and [docs](docs/README.md).

<a id="develop"></a>

## Develop

Host tests need a C compiler, OpenSSL headers, Python, Node.js, Playwright’s browser, and JDK 17. They use stubs, simulated data, or a local loopback server. They do not open real CAN or BLE hardware. Setup and the exact commands are in [tests/README.md](tests/README.md). After explicitly creating the virtualenv and installing dependencies as above, the usual entry points are:

```bash
PATH="$PWD/desktop/.venv/bin:$PATH" bash scripts/test-host.sh
desktop/.venv/bin/python -m unittest discover -s desktop/tests -v
```

Issues and pull requests are welcome. Include firmware and client versions, OS, link mode, device, CAN or UART rate, and steps. Remove passwords and credentials from logs.

## License

[GNU GPL v3.0](LICENSE) · `GPL-3.0-only` · Copyright © 2026 QianmoNai.

The embedded Chinese bitmap glyphs are a subset under [SIL OFL 1.1](firmware/fonts/OFL-SourceHanSans.txt). Source and how they were generated: [font notes](firmware/fonts/README.md). Other dependencies and protocol references keep their own licenses. This project is not affiliated with DJI, Damiao, or Espressif. Those names are used only to identify devices the decoders understand.

---

<p align="center">
  <a href="README.zh-CN.md">中文总览</a> ·
  <a href="docs/README.md">Doc index</a> ·
  <a href="https://github.com/QianmoNai/Wireless-CAN-Analyzer">v1 repository</a> ·
  <a href="https://gitee.com/qianmonai/Wireless-CAN-Analyzer">Gitee (v1)</a>
</p>
