#!/usr/bin/env bash
# Exercise android/build.sh release signing with real apksigner and two
# throwaway keys made here (never the owner's keys): a plain release build and
# a key-rotation build whose v1/v2 signer stays on the old key.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
tools_dir="${ANDROID_HOME:?set ANDROID_HOME}/build-tools/35.0.0"
work="$(mktemp -d)"; trap 'rm -rf -- "$work"' EXIT
umask 077
for name in old new; do
    keytool -genkeypair -keystore "$work/$name.jks" -storepass "throwaway-$name" -keypass "throwaway-$name" -alias "$name" \
        -keyalg RSA -keysize 2048 -validity 1 -dname "CN=Throwaway $name" >/dev/null 2>&1
done
version="$(sed -n 's/.*android:versionName="\([^"]*\)".*/\1/p' android/app/src/main/AndroidManifest.xml | head -n 1)"
apk="android/dist/CAN-Scope-v2-$version.apk"
export CAN_ANDROID_BUILD_DIR="$work/build" CAN_ANDROID_RELEASE_KEYSTORE="$work/new.jks" CAN_ANDROID_RELEASE_KEY_ALIAS=new CAN_ANDROID_RELEASE_STORE_PASS=throwaway-new
bash android/build.sh >/dev/null
"$tools_dir/apksigner" verify --print-certs "$apk" | grep -q 'CN=Throwaway new'
echo "Release signing OK: $apk"
"$tools_dir/apksigner" rotate --out "$work/lineage" \
    --old-signer --ks "$work/old.jks" --ks-key-alias old --ks-pass pass:throwaway-old \
    --new-signer --ks "$work/new.jks" --ks-key-alias new --ks-pass pass:throwaway-new
export CAN_ANDROID_SIGNING_LINEAGE="$work/lineage" CAN_ANDROID_OLD_KEYSTORE="$work/old.jks" CAN_ANDROID_OLD_KEY_ALIAS=old CAN_ANDROID_OLD_STORE_PASS=throwaway-old
bash android/build.sh >/dev/null
certs="$("$tools_dir/apksigner" verify --verbose --print-certs "$apk")"
grep -q 'Verified using v3 scheme (APK Signature Scheme v3): true' <<<"$certs"
grep -q 'CN=Throwaway old' <<<"$certs"
"$tools_dir/apksigner" lineage --in "$apk" --print-certs | grep -q 'CN=Throwaway old'
"$tools_dir/apksigner" lineage --in "$apk" --print-certs | grep -q 'CN=Throwaway new'
rm -f -- "$apk"
echo "Key rotation signing OK: old and new certificates in the APK lineage"
