# Release 交付要求

> **Language.** This checklist is in Chinese. [English overview](../README.md) · [中文总览](../README.zh-CN.md) · [Index](README.md).

每次发布完整套件，必须提供可安装或可运行的附件：

1. Android：已签名、可直接安装的 APK，沿用现有签名以支持升级。签名密钥的备份和 CI 设置见 [ANDROID_SIGNING.md](ANDROID_SIGNING.md)，换新密钥（密钥轮换）是其中的可选步骤。
2. Linux：包含完整依赖目录的 x64 TAR.GZ，保留可执行权限。
3. Windows：包含 EXE 和完整依赖目录的 x64 ZIP。
4. ESP32-C5（v2）：包含 bootloader、分区表、应用 BIN、实际 flash_args、Linux/Windows 烧录脚本及中文地址说明的 ZIP。不能只提供 ELF 或源码；只采用 C5 构建的 `flash_args`（bootloader 偏移不同于 S3）；所有脚本必须显式 `--chip esp32c5` 并保留工具的芯片校验，不得使用 `--force` 绕过。不复用 v1 镜像、烧录地址或下载入口。默认分段烧录保留 NVS。
5. SHA256SUMS：覆盖所有完整安装包/固件包。Gitee 如使用分卷，还须包含分卷校验与合并说明。

上位机手动升级（见 [APP_UPDATE.md](APP_UPDATE.md)）只认最新的正式 Release，并按文件名识别附件，命名必须保持：

- Android：`CAN-Scope-v2-<versionName>.apk`，例如 `CAN-Scope-v2-2.0.6.apk`（设置正式密钥后 `build.sh` 直接输出这个文件名；调试包 `CAN-Scope-v2-debug.apk` 不能用于发布）。
- 桌面端：`build.py` 生成的 `CAN-Scope-Desktop-<版本>-Linux-x64.tar.gz` 与 `CAN-Scope-Desktop-<版本>-Windows-x64.zip`，压缩包内只有一个 `CAN-Scope/` 文件夹。
- 校验：上面每个安装包都要出现在 `SHA256SUMS` 中，或另附 `<安装包>.sha256`；缺少时程序拒绝自动下载。

发布说明分别标明 Android、Desktop、固件版本、对应提交、适用平台及验证范围。GitHub 和 Gitee 同步，保留仓库现有可见性。仅上传源码不能视为完成 Release。

发布前验证 APK 签名与版本、固件镜像/分区适配、两种桌面包的启动测试；发布后核对附件、文件大小、哈希（平台提供时）与标签提交。构建通过不等于手机安装、实板烧录或 CAN 实测通过。

## 版本号

- Android 与桌面端共用一个版本号（如 2.0.14）；ESP32-C5 固件单独编号（如 2.0.20），写在 `firmware/CMakeLists.txt` 的 C5 分支。
- Android `versionCode` = 主版本 × 10000 + 次版本 × 100 + 修订号，例如 2.0.14 → 20014。
- 改版本号的提交必须先合进 main，再从 main 上的这个提交打标签。不要从只存在于标签上的提交发布，否则之后从 main 构建的包版本会倒退，App 内升级会一直提示又拒绝安装。
- 改版本号时同步 `AndroidManifest.xml`、`desktop/can_scope/__init__.py`、`android/README.md`、`desktop/README.md` 和两份总 README；`python3 tests/test_versions.py` 会检查它们一致（已包含在 `scripts/test-host.sh`）。打标签前运行 `CAN_RELEASE_TAG=v<版本> python3 tests/test_versions.py`，确认标签与源码版本一致。
- 历史 v1 附件不作为 v2 下载。
