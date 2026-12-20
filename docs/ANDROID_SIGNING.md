# Android 正式签名

> **Language.** This guide is in Chinese. [Release checklist](RELEASING.md) · [Index](README.md).

v2.0.14 及之前公开发布的 APK 都用开发密钥签名。这个密钥由 `android/build.sh` 在构建那台电脑上自动生成（`~/.local/share/can-scope/debug.keystore`，别名 `androiddebugkey`，密码 `android`），证书为：

```
CN=CAN Scope Development, O=Local Development, C=CN
SHA-256: 9B:47:17:F4:AC:35:CA:7D:83:64:89:94:0E:92:3F:7F:1A:9B:F7:D9:97:38:68:1D:AD:2D:65:C6:0F:BC:D6:2E
```

Android 只允许签名证书相同的包覆盖升级。这个文件一旦丢失，已安装的用户就无法覆盖升级，只能卸载重装（App 数据会清空）。

**正常升级路径是沿用这把已验证的原签名**：找到它、离线备份、存进 CI secret，CI 就用它签发布包，老用户照常覆盖升级（第 1–5 步）。换成新密钥（密钥轮换）是单独的可选操作，见文末。

**密钥只由仓库主人生成和保管，脚本和 CI 都不会生成正式密钥，也不要把密钥文件提交进仓库**（`.gitignore` 已忽略 `*.jks`、`*.keystore`）。

## 1. 找到并核对原签名

在发布过 2.0.14 的电脑上找到 `~/.local/share/can-scope/debug.keystore`，核对指纹与上面一致：

```bash
keytool -list -v -keystore ~/.local/share/can-scope/debug.keystore -storepass android | grep SHA256
```

找不到或指纹不一致时，老用户无法覆盖升级，见文末「找不到原签名时」。

## 2. 离线备份

先复制一份，给副本换一个只用于这把密钥的强密码（建议用密码管理器生成，20 位以上）。原密码 `android` 写在本文和构建脚本里，不能起保护作用：

```bash
cp ~/.local/share/can-scope/debug.keystore can-scope-release.keystore
keytool -storepasswd -keystore can-scope-release.keystore -storepass android
keytool -list -keystore can-scope-release.keystore   # 用新密码能列出 androiddebugkey 即可
```

- 把 `can-scope-release.keystore` 存两份：一份在加密的 U 盘或移动硬盘，一份在另一个地点（例如密码管理器的附件）。
- 密码存在密码管理器里，不要和密钥文件放在同一个 U 盘的明文里。
- 不要放进网盘同步目录、聊天记录或仓库。
- 换密码不改变证书，签出的包与 2.0.14 相同，可以覆盖升级。

## 3. 存进 GitHub Secrets

在仓库 Settings → Secrets and variables → Actions 新建下列 secret（也可以用 `gh secret set`）：

| Secret | 内容 |
|---|---|
| `ANDROID_RELEASE_KEYSTORE_B64` | `base64 -w0 can-scope-release.keystore` 的输出 |
| `ANDROID_RELEASE_KEY_ALIAS` | `androiddebugkey` |
| `ANDROID_RELEASE_STORE_PASS` | 第 2 步设的新密码 |
| `ANDROID_RELEASE_KEY_PASS` | 一般不填，与密钥库密码相同。若构建报密钥密码错误（旧格式密钥库换密码时不改密钥密码），填 `android` |

Pull request 拿不到 secrets，只构建调试包。main 上的推送或手动运行 “Host and desktop checks” 时，Android 任务会额外构建 `CAN-Scope-v2-<versionName>.apk`，作为 `android-release-apk` 产物保存 7 天；用完的密钥文件在同一个任务里删除。

## 4. 本地构建正式包

```bash
export CAN_ANDROID_RELEASE_KEYSTORE=/path/to/can-scope-release.keystore
export CAN_ANDROID_RELEASE_KEY_ALIAS=androiddebugkey
read -rs CAN_ANDROID_RELEASE_STORE_PASS; export CAN_ANDROID_RELEASE_STORE_PASS
bash android/build.sh
```

输出 `android/dist/CAN-Scope-v2-<versionName>.apk`，已按发布命名。密码只通过环境变量交给 `apksigner`，不出现在命令行参数里。不设 `CAN_ANDROID_RELEASE_KEYSTORE` 时照旧输出调试包 `CAN-Scope-v2-debug.apk`。设了 `CAN_ANDROID_DIST_DIR` 时，APK 写到那个目录而不是 `android/dist`。

## 5. 发布前验证

- `apksigner verify --verbose --print-certs CAN-Scope-v2-<版本>.apk` 显示的证书 SHA-256 与本文开头一致。
- 在装着 2.0.14 的手机上覆盖安装，并试一次 App 内「软件更新」选本地 APK。
- CI 每次都用两把临时密钥跑一遍 `scripts/android-signing-check.sh`，检查正式签名和密钥轮换流程。它只在临时目录里构建，不会覆盖或删除 `android/dist` 里已有的 APK。

## 可选：换成新密钥（密钥轮换）

只在确实需要更换签名时做，例如原密钥可能泄露。沿用原签名时跳过本节。轮换后只要 App 还支持 Android 8（`minSdk 26`），每次发布仍要用原密钥：Android 8 不认识密钥轮换，只校验原密钥的签名。

### R1. 生成新密钥

在自己的电脑上运行，按提示输入一个只用于这把密钥的强密码：

```bash
keytool -genkeypair -v -keystore can-scope-new.jks -alias canscope \
  -keyalg RSA -keysize 4096 -validity 36500 \
  -dname "CN=CAN Scope v2, O=QianmoNai, C=CN"
```

密钥库密码和密钥密码可以相同；不同时，`ANDROID_RELEASE_KEY_PASS` 填密钥密码。新密钥按第 2 步同样离线备份两份。

### R2. 生成轮换证明（lineage）

这一步证明新密钥由原密钥授权，Android 9 及以上的手机据此接受新签名的升级包。干净检出里没有 `android/signing` 目录，先创建：

```bash
mkdir -p android/signing
apksigner rotate --out android/signing/lineage \
  --old-signer --ks can-scope-release.keystore --ks-key-alias androiddebugkey \
  --new-signer --ks can-scope-new.jks --ks-key-alias canscope
```

`apksigner` 先用密钥库密码解锁私钥；旧格式（JKS）密钥库按第 2 步只换了库密码时，私钥密码还是原来的 `android`，它会再提示输入私钥密码。

`android/signing/lineage` 只含两个证书的公开信息和授权签名，没有私钥，可以提交进仓库。CI 看到这个文件就会自动按轮换方式签名。

### R3. 更新 GitHub Secrets

| Secret | 内容 |
|---|---|
| `ANDROID_RELEASE_KEYSTORE_B64` | `base64 -w0 can-scope-new.jks` 的输出 |
| `ANDROID_RELEASE_KEY_ALIAS` | `canscope` |
| `ANDROID_RELEASE_STORE_PASS` / `ANDROID_RELEASE_KEY_PASS` | 新密钥的密码 |
| `ANDROID_OLD_KEYSTORE_B64` | `base64 -w0 can-scope-release.keystore` 的输出（原签名） |
| `ANDROID_OLD_STORE_PASS` | 原签名副本在第 2 步设的密码 |
| `ANDROID_OLD_KEY_PASS` | 一般不填，与 `ANDROID_OLD_STORE_PASS` 相同。原签名副本是旧格式（JKS）、第 2 步只换了库密码时，填原私钥密码 `android` |

本地构建时在第 4 步的基础上，把 `CAN_ANDROID_RELEASE_*` 换成新密钥，再加：

```bash
export CAN_ANDROID_SIGNING_LINEAGE="$PWD/android/signing/lineage"
export CAN_ANDROID_OLD_KEYSTORE=/path/to/can-scope-release.keystore
export CAN_ANDROID_OLD_KEY_ALIAS=androiddebugkey
read -rs CAN_ANDROID_OLD_STORE_PASS; export CAN_ANDROID_OLD_STORE_PASS
# 只在原签名的私钥密码与库密码不同（见上表）时需要：
read -rs CAN_ANDROID_OLD_KEY_PASS; export CAN_ANDROID_OLD_KEY_PASS
```

想确认两个密码是否相同，运行 `keytool -keypasswd -keystore can-scope-release.keystore -alias androiddebugkey` 并输入库密码：接着问 “New key password” 说明两者相同；接着问 “Enter key password” 说明私钥密码不同。看到第二个问题就按 Ctrl+C 退出，不会改动密钥库。（PKCS12 格式两者总是相同，这个命令会直接报错。）

### R4. 轮换后验证

`apksigner verify --verbose --print-certs` 和 `apksigner lineage --in CAN-Scope-v2-<版本>.apk --print-certs`：v1/v2 仍由原证书签名（Android 8 用），lineage 里有新旧两张证书。build-tools 33 起 `apksigner` 默认从 Android 13 开始启用新密钥，更早的系统继续校验原密钥，两种情况 App 内升级都能通过。有 Android 8 的手机最好也试一次覆盖安装。

## 找不到原签名时

没法沿用，也没法轮换。按 R1 生成新密钥，按第 2–5 步备份、存进 secrets 和构建（别名填 `canscope`），不提交 lineage。发布说明里告诉用户先导出配置、卸载旧版再安装。
