# CAN Scope Desktop 2.0.7

> **Language.** This guide is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Doc index](../docs/README.md).


适配 Wireless-CAN-Analyzer-v2 / ESP32-C5，Windows 与 Linux 复用同一套 Python、BLE/局域网/USB 实现和界面。本仓源码版本分别为桌面端 2.0.7、C5 固件 2.0.19、Android 2.0.7；这些组件独立版本不表示已部署或已完成实机验收；现有 BLE v1 / CUSB / session 和发送不重放规则不变。

- 设备设置显示芯片、硬件配置、固件版本、协议兼容性、当前 CAN 端口。C5 CAN1=CN6，CAN2=CN5；固件同时运行两路控制器，每路可独立选择经典 CAN 或 CAN FD，发送时按通道指定。`CONFIG_CAN_LOCAL_PORT` 只决定旧单路入口的默认端口。
- BLE 为低功耗 GATT；Linux 用 Bleak/BlueZ，Windows 用 Bleak/WinRT，不需要经典蓝牙 SPP。BLE、USB 和 Wi-Fi 默认直接连接，Wi-Fi 保留 TLS 1.2 传输。
- C5 支持 2.4 / 5 GHz STA；附近 Wi-Fi 由电脑扫描（Windows 用系统 WLAN 接口，需在“隐私和安全性 → 位置”允许桌面应用；Linux 用 NetworkManager `nmcli`），列表显示频段/信道。电脑与设备可在不同频段但必须同一可互访的局域网；ESP-NOW 仍为 2.4 GHz。旧设备只报告已支持的频段，旧扫描行缺信道时不猜测。
- 缺少身份事件的旧固件仍可使用原功能，身份显示未知。报告超时或断线清除身份，避免沿用另一台设备的端口/芯片信息。
- 打开「更多 → Wi-Fi 固件升级…」可更新已迁移到双分区的 C5。首次安装及恢复见 [Wi-Fi OTA](../docs/OTA.md)。
- 通过 USB直连 连接设备后，把 `can_scope_v2mini.bin` 拖进窗口（或「更多 → USB 有线烧录…」）即可有线烧录应用镜像；Wi-Fi 已连接的设备拖入时走 Wi-Fi OTA。见 [USB 有线烧录](../docs/OTA.md#通过桌面端-usb-有线烧录)。硬件配置 v2.1（v2mini） 是构建档案，不是电气探测。
- 「更多 → 检查软件更新…」从 GitHub 最新 Release 下载并替换桌面程序；「更多 → 从本地安装包升级软件…」使用已下载的 zip / tar.gz。见 [上位机软件手动升级](../docs/APP_UPDATE.md)。

离线验收方法、C5 上板清单见 [v2 三端说明](../docs/V2_HOSTS.md)。以下旧版更新日志和实物记录仅属 v1/S3。

<details><summary>v1 历史更新记录（不能作为 C5 验收证据）</summary>

1.2.24 修正原生接收批次改变App丢弃计数后标签仍显示旧值的问题；相同计数不重复改动标签。发行套件与实物验证条件见[性能记录](../docs/PERFORMANCE.md)。

1.2.23 对原生批次只核对一次详情配置，减少逐帧序列化；每条反馈仍独立解析，保留接收龄、时间戳、参数和历史。单条旧接口继续兼容。Linux发行包USB/BLE/Wi-Fi完整操作、实体参数核对与高频详情验收通过，本机入口已更新，具体条件见性能文档。

1.2.22 缓存曲线像素桶极值和采样间断阈值，减少长历史绘图的重复读取与计算；保持峰值、时间间断和坐标输出。手机与Qt合成历史回调对照、Linux发行包USB/BLE/Wi-Fi完整操作及实体CAN显示验收通过，本机入口已更新。双无线压力丢弃继续追踪，Windows只有构建证据，详细条件见[性能记录](../docs/PERFORMANCE.md)。

1.2.21 显示设备报告的实际CAN查询发送频率，区分设定值与实际值，提示未收到ACK、总线错误和租约停止原因。周期统计只更新已确认查询的说明，不改变开关或解除待确认操作；过滤旧频率、停止后的统计并合并重复文本。物理验收进度见性能记录。

1.2.20 在等待定时查询确认时保留用户选择并锁定重复操作，失败/拒绝/队列满会恢复实际确认状态；不同电机的等待互相隔离，断线或编辑不会保留旧操作。

1.2.19 合并电机曲线的边界与峰值扫描，降低长历史绘图开销，保持完整采样、极值、时间间隔及暂停行为；修复 XWayland 下退出图表全屏及快速切换通道时丢失最大化状态。

1.2.17 优化长时间窗曲线的极值取点，减少绘图临时数组和排序，保留极值、间断及原始采样。

1.2.16 为 USB 重连保存 VID/PID/序列号，在设备重启导致串口编号改变时寻找唯一匹配设备。身份缺失、重复或连接期间改变时停止连接并提示重新扫描，避免连接被其他设备占用的旧串口。无序列号设备及旧缓存继续使用原端口方式，重新选择连接后才更新身份。

1.2.15 修复 USB 设置或传输写入期间取消操作的清理竞态：等待有超时限制的当前串口写入结束后，才释放写锁或关闭串口，连续取消同样保持该顺序；取消不会重发设置或 CAN 命令。Windows USB 设置超时测试改用可控时钟，避免线程池启动时间影响测试分支。验证范围见性能记录。

1.2.14 修复 Linux 打开原生 USB 串口时 DTR/RTS 分步清除造成的 ESP32-S3 意外复位。两条控制线在一次 ioctl 中同时清除，设置脚本复用同一入口；其他系统保留串口库原有行为。实体台架上原路径打开时启动编号改变，修复后打开、持有和关闭均保持编号，详细范围见性能记录。

1.2.13 将共享配对说明改为系统配对窗口和系统通知，适配电脑与手机；Android 原生进度仍给出手机通知栏入口。页面内版本号统一使用程序提供的版本，避免窗口与页面显示不同版本。

1.2.12 将 Wi-Fi 操作状态移至按钮附近，读取、保存或输入验证时滚动显示提示，避免结果位于长表单另一端。手机首次安全配对提示补充通知栏入口；实际系统配对仍需用户完成。

1.2.11 将同一次手动发送的等待、成功、失败或结果未知更新到同一行，最多保留 40 次请求。成功后不再残留该请求的旧等待行；未确认仍明确显示未知，不自动重发。

1.2.10 增加 Escape 关闭当前设备搜索窗口或电机编辑窗口，保持当前通道与连接；再次操作回到原页面。隐藏页面中的编辑器不会拦截按键，未保存的草稿不会自动添加到列表。

1.2.9 修复最大历史（RX/TX 各 10000 条）的 CSV 导出被 2 MB 界面参数限制拒绝的问题；CSV 单独允许 4 MB 参数，并在打开文件前校验最多 20001 行及 CAN 字段。保持 UTF-8 BOM 和原列格式。长曲线减少每像素桶临时数组，IMU 的有效点筛选与范围统计合并；保留首尾、峰值和时间断点，采样接收与保存上限不变。离线与实体台架结果见性能报告，不换算固定帧率提升。

1.2.8 增加通道独立的 75–200% 显示缩放：工具栏放大、缩小、百分比复位，也支持 Ctrl++ / Ctrl+=、Ctrl+-、Ctrl+0；当前会话各通道分别保留，重启后恢复 100%。缩放不修改 CAN 采样频率或报文历史。暂停曲线复用冻结图形，时间窗、所选曲线、尺寸或可见区域变化时重新绘制；后台数据接收和当前数值继续更新。

同时保留 1.2.7 的通道全屏修复：原生全屏跟随当前通道，后台页面的迟到请求不会关闭当前曲线，关闭后恢复进入前的窗口状态。

CAN 模式的数据传输与显示优化：首页使用在线/温度摘要，非活动标签页切为静默，详情只订阅当前设备；USB 与 Wi-Fi 按块解析，蓝牙在固件 1.24.3 上自动使用批量通知，旧固件保留原有通知。电机卡片显示实际反馈 ID 和过期状态，C610 等无温度字段的型号保持空值；IMU 仅绘制可见曲线，详情直接切入监控时避免中间订阅，并收起连接配置栏以扩大参数视口。Wi-Fi 连接阶段限次重试且可取消；详情报文列表复用行与字节元素，避免每次刷新重建 40 行；列表自动刷新最高 10 次/秒，接收记录不降采样，手动操作立即刷新；Linux 多网卡环境并行搜索并合并重复结果，再按设备回应选择连接接口，保持证书固定校验，不修改系统路由。采样控制与频率在桌面横排，退出曲线全屏恢复原窗口状态。原生通道标签与状态栏显示连接方式。实机与模拟测试的范围分别记录在验证报告中。

1.2.4 配合固件 1.24.2 提供可自动调用的远程设置接口，查询/保存通信模式、CAN/UART 与八档串口波特率。无需实体按键进入 USB + UART：先关闭占用串口的桌面/监视器，在仓库根目录运行 `desktop/.venv/bin/python scripts/serial-settings.py --port /dev/ttyACM0 --mode usb --data uart --baud 115200`，再正常打开桌面连接。只查询时省略设置参数，不改变设备模式。桌面桥接 API `deviceSettings` 和显式 `prepare_usb` Python API 使用相同校验；现有 USB 连接保留 HELLO 兼容路径。详见 [USB 协议与自动测试](../docs/USB.md)。当前应用内「远程设置」不再发送通信模式；`scripts/serial-settings.py` 仍可通过原生 USB 管理通道设置模式。

1.2.3 在 Linux 默认使用软件渲染，绕开 NVIDIA/Wayland 下观察到的 Qt WebEngine 图形合成阻塞。CAN 列表复用固定行元素并缓存时间文本，隐藏时停止重绘；Linux 默认将每个渲染进程的 V8 老生代预算设为 256 MiB，促使连续接收时及时回收临时对象（并非整个应用的内存上限），不改变记录保留数量。串口接收区保留最近 64 KiB，每 250ms 按小文本块更新；隐藏或暂停时不重绘，仍继续接收。软件渲染和更及时的内存回收可能增加 CPU 使用量；排查时可设置 `CAN_SCOPE_HARDWARE_RENDERING=1` 恢复原硬件渲染策略。Windows 图形后端不变。

1.2.2 在 Linux 应用内筛选 CAN Scope 服务，避开 BlueZ 5.87 UUID 扫描过滤器崩溃；Windows 保留系统服务筛选，USB 握手修复保留。

1.2.1 修复 USB 打开后设备尚在启动时的握手超时：在 4 秒内每 0.5 秒重试同一会话的握手，连接成功后停止；不重发 CAN / UART 命令。

</details>

Linux / Windows 桌面上位机，连接本项目 ESP32-C5 2.0.19 免认证固件。Qt 桌面窗口复用 Android 的电机解析、曲线、配置与监控资源，BLE 使用系统 BlueZ / WinRT，局域网使用 TLS 1.2。设备双机 A/B 模式不接受上位机连接。

## 功能

- 新增 [USB直连](../docs/USB.md)：CAN / UART 共用原生 USB 接口，免配网，v2 使用 C5 构建；v2mini 以红色 WS2812 指示 USB。

- 新增 UART 无线串口：通过蓝牙或 Wi-Fi 双向收发 HEX / UTF-8，在主机“设备设置”选择 CAN 或 UART；支持波特率状态、丢弃统计、分段完成确认。v2 使用配套 C5 构建。

- 最多四个设备标签页（设备 1～4），每台设备可选蓝牙、Wi-Fi 或 USB直连，独立保存电机配置与帧记录上限。界面中「设备 N」指一台分析仪，「CAN1 / CAN2 通道」指它的物理 CAN 口。
- 工具栏「＋ 添加设备」新建标签页；选中设备标签后点「删除当前设备」并确认，即可断开并移除该设备。至少保留一台设备。重新添加同编号设备时会恢复它的本地配置。
- 左侧「应用设置」页集中外观与帧记录上限：浅色 / 深色 / 跟随系统，8 种预设主题色或任意自定义颜色，深色背景（纯黑 / 深灰 / 主题色调）、圆角（紧凑 / 标准 / 圆润）、文字对比度，「恢复默认外观」一键还原。外观由所有设备标签页共用，窗口工具栏、下拉选项和确认弹窗也跟随主题。
- DJI / 达妙电机、DM IMU 状态、温度、实时曲线、全屏曲线及采样频率配置。
- CAN 接收/成功发送/失败记录、ID 筛选、总线负载、实际帧率与失败统计。
- 标准/扩展、数据/远程经典 CAN 与 CAN FD 单次发送，DLC 映射 0–64 字节；FD 的 FDF/BRS/ESI、通道和分片由协议层处理。通过非零 token 匹配实际 CAN 完成事件；提交完成不表示 CAN 成功，超时/断开显示结果未知且不自动重发。
- 达妙设备端定时反馈查询，ACK 确认后显示启用；续租失败停止续租，固件租约最长 3 秒。查询开启状态不保存、不自动恢复。
- 蓝牙直接配网、局域网设备发现和手动 IPv4 连接。支持修改 CAN 波特率、设备名称。
- 与 Android 兼容的 JSON 设备配置导入/导出；包含多台设备的备份导入时选择其中一台到当前标签页。CSV 导出当前保留的帧记录。

桌面端每台设备一个标签页，不提供 Android 的跨设备汇总首页。默认不发送电机使能或运动指令。

**开发者模式（电机控制）**：在「应用设置 → 开发者模式」开启，开启前会弹出风险提示并需确认，程序每次启动默认关闭。开启后从首页点进一个已添加的达妙（MIT / 位置速度 / 速度）或大疆（C620 / C610 / GM6020）电机，在详情页「开发者模式」标签（与「参数曲线」「CAN 数据流」并列）里接管和控制，Esc 或「急停」立即发送停止 / 失能。主动断开连接、关闭程序、关闭开发者模式或界面 3 秒无响应时，上位机会先发送停止指令；连接意外断开时由固件看门狗在 300 ms 内自动发送停止帧（需要带电机看门狗的固件，旧固件会拒绝接管）。无线链路或 CAN 总线故障仍可能导致停止延迟或失败，不能替代急停开关。

**可视化控制**：开发者模式下点首页电机卡片，详情页顶部出现「可视化控制」面板（与手机端共用 `motor_visual_control.js`）。达妙先读取驱动器 CTRL_MODE，只给出当前模式对应的控制（MIT：力矩 / 转速 / 位置；速度模式：转速；位置速度模式：位置）；大疆 C620 / C610 / GM6020 给电流或电压 / 转速 / 位置。转速、位置环由上位机 PID 实现。安全措施：输出 / 转速 / 行程限幅、目标斜坡、屏幕固定的「急停」按钮与 Esc、给定 300 ms 有效期（控制循环停止即停机）、反馈超时 / 超速 / 超行程 / 达妙驱动器报故障或失能时自动停机，反馈采样上限低于 50 Hz 时不允许接管，断开连接或离开详情页时停机。未在实机电机上验证。

## 界面预览

以下为 Linux 桌面程序实际渲染，使用模拟数据。

![设备与温度](../docs/assets/desktop/preview-overview.png)

![电机曲线](../docs/assets/desktop/preview-detail.png)

![CAN 单次发送](../docs/assets/desktop/preview-live.png)

![应用设置与外观](../docs/assets/desktop/preview-app-settings.png)

## 从源码运行

建议 Python 3.12（64 位）；Linux 需 BlueZ 5.55+ 和可用蓝牙适配器，Windows 需支持 BLE 的 Windows 10/11 64 位系统及驱动。使用正常桌面用户运行，Linux 蓝牙权限由系统 BlueZ / D-Bus 管理，无需以 root 运行。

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

之后 Linux 执行 `bash desktop/start.sh`，Windows 运行 `desktop/start.bat`。启动器不自动创建环境或安装依赖。依赖安装中断时，重跑对应的 pip 命令即可。打包程序自带运行环境，无需执行这些源码安装步骤。

Linux Qt WebEngine 需要桌面图形库、NSS、音频基础库和中文字体。Ubuntu 24.04 可安装 `libegl1 libopengl0 libxkbcommon-x11-0 libxcb-cursor0 libnss3 libasound2t64 fonts-noto-cjk`。

## 连接

USB：在主机“设备设置”选择 USB直连，连接原生 USB 口，电脑端选择 USB直连后扫描并选择串口。外接单片机继续接 TX/RX 引脚。 默认只列出带 USB 信息的端口，并优先显示 ESP32 原生 USB 候选；需要时勾选“显示系统串口 / 缺少 USB 描述的端口”。扫描只读取端口信息，不打开串口，候选仍需连接验证。

1. 在设备上长按 K1 切到 BLE，或在数据连接前用 USB 管理命令设置 BLE；桌面程序选蓝牙，点击连接设备、扫描并连接。每台设备同一时间只连接一个上位机，请先断开手机 App。
2. 首次使用 Wi-Fi 时，进入设备设置点“扫描附近 Wi-Fi”，由电脑扫描并列出网络；选择网络、输入密码后，通过蓝牙连接设备保存。
3. 完成配网后，在设备上长按 K1 切换 Wi-Fi，或使用 USB 管理命令；桌面端对应设备也切换 Wi-Fi。电脑与设备处于同一局域网。可搜索或填写主机连接状态中的设备 IP。UDP 32323 发现失败时仍可手动连接 TCP 32323。
4. 可直接搜索局域网设备或手动填写设备 IP。每个设备标签页分别保存所选设备的 ID 和地址。

C5 配网请使用本程序的设备设置页。[终端 Wi-Fi 配网脚本](../docs/WIFI_PROVISION.md)保留了 v1 台架的固定设备 ID 和端口限制，不是通用 C5 入口，不要套用旧设备地址。

电脑最小化继续监控、续租；关闭整个窗口断开所有设备。电机查询及手动发送需要主动操作；重新连接不会自动恢复发送。

## 数据与边界

配置位于 Qt 的 `AppLocalDataLocation/Qianmo/CAN Scope Desktop` 对应用户目录（具体顺序由系统决定），每个设备标签页的 WebEngine profile 隔离 localStorage。连接信息保存在 `connection-N.json`，记录设备 ID、连接方式和地址；打开的设备编号保存在 `channels.txt`，共用的外观设置保存在 `appearance.json`。Linux 目录 0700、文件 0600，Windows 使用用户 AppData 目录的继承权限。这是本机文件存储，未做磁盘加密。JSON 配置/CSV 导出不包含这些连接凭据。

只加载仓库打包的本地页面；禁止页面联网、跳转和下载。后端使用命令白名单、独立命令队列、512 帧数据缓冲与单批界面回执，避免 UI 卡顿导致无限积压。CSV 是当前保留记录，不是无损全量记录。

## 打包

在各自目标系统、desktop 目录安装 `requirements-build.txt` 后执行 `python build.py`。产物为 `desktop/dist/CAN-Scope/`；Windows 内有 `CAN-Scope.exe`，Linux 内有 `CAN-Scope`。构建同时生成 Linux `.tar.gz` 或 Windows `.zip`，推荐分发压缩包，解压后运行。整个目录一起分发，不要仅复制可执行文件。Linux 若项目所在文件系统不保留可执行权限，请把 tar.gz 解压到支持 Unix 权限的本地目录。

PyInstaller 按当前系统构建；Linux 不能直接产出 Windows exe。仓库提供 `.github/workflows/desktop.yml`，在 Ubuntu 24.04 与 Windows Server 2022 各自测试、打包。主分支推送或手动运行时，安装包及 SHA-256 上传到对应运行的 Release 草稿，不自动正式发布；PR 只构建和测试。Actions 仅保存 3 天的测试截图、报告，这些诊断附件上传失败不会影响已验证安装包的交付。Linux 构建会依赖构建机的 glibc 版本；分发到其他发行版建议使用 CI 的 Ubuntu 构建或从源码启动。本地 Arch 构建不能视为所有 Linux 发行版通用包。

打包使用 Qt / PySide6、Bleak 等第三方组件，分发时保留其随包许可证和本项目 GPL-3.0 许可证。Windows 产物未代码签名。

## 验证

```bash
CAN_TEST_NO_KEY_FILES=1 python -m unittest discover -s desktop/tests -v
python desktop/main.py --smoke desktop/build/smoke.png
```

`--smoke` 用模拟数据走一遍主要页面，并在同一目录生成 `smoke-detail.png`、`smoke-live.png`、`smoke-app-settings.png`、`smoke-delete-dialog.png` 等截图，README 中的桌面截图即由此生成。在无显示器 Linux 环境可设 `QT_QPA_PLATFORM=offscreen`、`QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu`。测试使用临时用户数据，不连接真实 BLE 或 CAN 设备。TLS 测试验证连接协议与拆包/粘包。完整 TLS 集成测试会调用 openssl 生成临时私钥；设置 `CAN_TEST_NO_KEY_FILES=1` 时跳过这 3 项，避免创建私钥文件。

本次交付的验证范围以任务说明为准：自动测试和 Linux 界面启动不等于 Windows 蓝牙硬件或真实电机总线已经联调。

参考：[Qt 桌面部署](https://doc.qt.io/qtforpython-6/deployment/index.html)、[Bleak 支持平台](https://bleak.readthedocs.io/en/stable/)。

### 无线串口（v2）

最新源码共用 App 的 UART 页面。在主机“设备设置”切到 UART 后，通过原有蓝牙或 Wi-Fi 连接即可接收/发送 HEX 或 UTF-8 字节，在主机“设备设置”切回 CAN 后恢复 CAN 页面。C5 H1：TX=GPIO11、RX=GPIO12，默认 115200 / 8N1（v1 S3 的 43/44 不适用），接线和吞吐边界见 [无线串口说明](../docs/UART.md)。v2 从当前源码运行或在对应系统重新打包。

## v1 1.1.0 历史更新包（不作为 v2 下载）

Windows：解压 `CAN-Scope-Desktop-1.1.0-Windows-x64.zip`，运行目录中的 `CAN-Scope.exe`。Linux：解压 `CAN-Scope-Desktop-1.1.0-Linux-x64.tar.gz`，运行 `CAN-Scope/CAN-Scope`。完整目录一起保留，内含运行库，无需安装 Python。先退出旧版再启动新版；用户配置仍从原位置读取。SHA-256 校验文件与压缩包一起提供。

当前 v2mini 无本地显示，支持 K1/K2。长按 K1 约 1 秒切换通信模式，长按 K2 约 1 秒切换 CAN / UART。应用内“设备设置 → 远程设置”只读取或保存 CAN / UART 和 UART 波特率，不修改通信模式。需要在无按键时改通信模式时，用 [USB 管理命令](../docs/USB.md#无需实体按键的远程设置固件-1242)。UART 固定 H1（TX GPIO11 / RX GPIO12），GPIO0/1 为 K1/K2；详细针序和历史 v2 差异见 [硬件说明](../docs/ESP32_C5.md)。

源码启动器 `start.sh` / `start.bat` 默认仅使用本仓 `desktop/.venv`。可设置 `CAN_SCOPE_VENV` 指向已安装桌面依赖的虚拟环境（相对路径按调用时的目录解析）；不存在时明确报错，不自动安装或借用其他仓库。Linux 从选定 Python 查找 PySide6，并按 Qt 路径和 helper 内容隔离可执行缓存；Python、库、资源来自同一环境。
