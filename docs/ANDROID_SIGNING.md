# Android 正式签名

> **Language.** This guide is in Chinese. [Release checklist](RELEASING.md) · [Index](README.md).

v2.0.14 及之前公开发布的 APK 都用开发密钥签名。这个密钥由 `android/build.sh` 在构建那台电脑上自动生成（`~/.local/share/can-scope/debug.keystore`，别名 `androiddebugkey`，密码 `android`），证书为：

```
CN=CAN Scope Development, O=Local Development, C=CN
SHA-256: 9B:47:17:F4:AC:35:CA:7D:83:64:89:94:0E:92:3F:7F:1A:9B:F7:D9:97:38:68:1D:AD:2D:65:C6:0F:BC:D6:2E
```

这个文件一旦丢失，已安装的用户就无法覆盖升级，只能卸载重装（App 数据会清空）。下面的步骤把发布签名换成仓库主人自己保管的正式密钥，并用 Android 的密钥轮换让老用户无感升级。**密钥只由仓库主人生成和保管，脚本和 CI 都不会生成正式密钥，也不要把密钥文件提交进仓库**（`.gitignore` 已忽略 `*.jks`、`*.keystore`）。

## 1. 先找到并备份旧的开发密钥

在发布过 2.0.14 的电脑上找到 `~/.local/share/can-scope/debug.keystore`，核对指纹与上面一致：

```bash
keytool -list -v -keystore ~/.local/share/can-scope/debug.keystore -storepass android | grep SHA256
```

一致就把它复制两份离线备份（见第 3 步）。只要 App 还支持 Android 8（`minSdk 26`），每次发布都还要用它：Android 8 不认识密钥轮换，只校验旧密钥的签名。

找不到或指纹不一致时，没法轮换。跳过第 4 步，直接用新密钥发布，并在发布说明里告诉用户先导出配置、卸载旧版再安装。

## 2. 生成正式密钥

在自己的电脑上运行，按提示输入一个只用于这把密钥的强密码（建议用密码管理器生成，20 位以上）：

```bash
keytool -genkeypair -v -keystore can-scope-release.jks -alias canscope \
  -keyalg RSA -keysize 4096 -validity 36500 \
  -dname "CN=CAN Scope v2, O=QianmoNai, C=CN"
```

密钥库密码和密钥密码可以相同；不同时，下面的 `ANDROID_RELEASE_KEY_PASS` 填密钥密码。

## 3. 离线备份

- 把 `can-scope-release.jks` 和旧的 `debug.keystore` 各存两份：一份在加密的 U 盘或移动硬盘，一份在另一个地点（例如密码管理器的附件）。
- 密码存在密码管理器里，不要和密钥文件放在同一个 U 盘的明文里。
- 不要放进网盘同步目录、聊天记录或仓库。

## 4. 生成轮换证明（lineage）

这一步证明新密钥由旧密钥授权，Android 9 及以上的手机据此接受新签名的升级包：

```bash
apksigner rotate --out android/signing/lineage \
  --old-signer --ks ~/.local/share/can-scope/debug.keystore --ks-key-alias androiddebugkey --ks-pass pass:android \
  --new-signer --ks can-scope-release.jks --ks-key-alias canscope
```

`android/signing/lineage` 只含两个证书的公开信息和授权签名，没有私钥，可以提交进仓库。CI 看到这个文件就会自动按轮换方式签名。

## 5. 存进 GitHub Secrets

在仓库 Settings → Secrets and variables → Actions 新建下列 secret（也可以用 `gh secret set`）：

| Secret | 内容 |
|---|---|
| `ANDROID_RELEASE_KEYSTORE_B64` | `base64 -w0 can-scope-release.jks` 的输出 |
| `ANDROID_RELEASE_KEY_ALIAS` | `canscope` |
| `ANDROID_RELEASE_STORE_PASS` | 密钥库密码 |
| `ANDROID_RELEASE_KEY_PASS` | 密钥密码；与密钥库密码相同时可不填 |
| `ANDROID_OLD_KEYSTORE_B64` | `base64 -w0 ~/.local/share/can-scope/debug.keystore` 的输出（提交了 lineage 才需要） |
| `ANDROID_OLD_STORE_PASS` | `android`（提交了 lineage 才需要） |

Pull request 拿不到 secrets，只构建调试包。main 上的推送或手动运行 “Host and desktop checks” 时，Android 任务会额外构建 `CAN-Scope-v2-<versionName>.apk`，作为 `android-release-apk` 产物保存 7 天；用完的密钥文件在同一个任务里删除。

## 6. 本地构建正式包

```bash
export CAN_ANDROID_RELEASE_KEYSTORE=/path/to/can-scope-release.jks
export CAN_ANDROID_RELEASE_KEY_ALIAS=canscope
read -rs CAN_ANDROID_RELEASE_STORE_PASS; export CAN_ANDROID_RELEASE_STORE_PASS
# 有轮换证明时再加：
export CAN_ANDROID_SIGNING_LINEAGE="$PWD/android/signing/lineage"
export CAN_ANDROID_OLD_KEYSTORE=~/.local/share/can-scope/debug.keystore
export CAN_ANDROID_OLD_STORE_PASS=android
bash android/build.sh
```

输出 `android/dist/CAN-Scope-v2-<versionName>.apk`，已按发布命名。密码只通过环境变量交给 `apksigner`，不出现在命令行参数里。不设 `CAN_ANDROID_RELEASE_KEYSTORE` 时照旧输出调试包 `CAN-Scope-v2-debug.apk`。

## 7. 发布前验证

- `apksigner verify --verbose --print-certs CAN-Scope-v2-<版本>.apk` 和 `apksigner lineage --in CAN-Scope-v2-<版本>.apk --print-certs`：有轮换时 v1/v2 仍由旧证书签名（Android 8 用），lineage 里有新旧两张证书。build-tools 33 起 `apksigner` 默认从 Android 13 开始启用新密钥，更早的系统继续校验旧密钥，两种情况 App 内升级都能通过。CI 每次都用两把临时密钥跑一遍 `scripts/android-signing-check.sh`，检查这套流程。
- 在装着 2.0.14 的手机上覆盖安装，并试一次 App 内「软件更新」选本地 APK；有 Android 8 的手机最好也试一次。
