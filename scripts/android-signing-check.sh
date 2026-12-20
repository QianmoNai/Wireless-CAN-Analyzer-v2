#!/usr/bin/env bash
# Exercise android/build.sh release signing with real apksigner and two
# throwaway keys made here (never the owner's keys): a plain release build, a
# build that must fail on a wrong password, and a key-rotation build whose
# v1/v2 signer stays on the old key. The old key is an old-style JKS whose key
# password differs from its store password, as after changing only the store
# password; rotation must fail without CAN_ANDROID_OLD_KEY_PASS and pass with it. Every build and APK goes to a temporary
# folder; an APK already in android/dist must come through unchanged, whether
# this check passes or fails.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
tools_dir="${ANDROID_HOME:?set ANDROID_HOME}/build-tools/35.0.0"
version="$(sed -n 's/.*android:versionName="\([^"]*\)".*/\1/p' android/app/src/main/AndroidManifest.xml | head -n 1)"
real_apk="android/dist/CAN-Scope-v2-$version.apk"
fingerprint() { if [[ -e "$real_apk" ]]; then sha256sum -- "$real_apk"; else echo absent; fi; }
before="$(fingerprint)"
work="$(mktemp -d)"
finish() {
    status=$?
    rm -rf -- "$work"
    if [[ "$(fingerprint)" != "$before" ]]; then
        printf 'Signing self-test changed %s\n' "$real_apk" >&2
        status=1
    fi
    exit "$status"
}
trap finish EXIT
umask 077
keytool -genkeypair -keystore "$work/new.jks" -storepass throwaway-new -keypass throwaway-new -alias new \
    -keyalg RSA -keysize 2048 -validity 1 -dname "CN=Throwaway new" >/dev/null 2>&1
keytool -genkeypair -storetype JKS -keystore "$work/old.jks" -storepass throwaway-old -keypass throwaway-old-key -alias old \
    -keyalg RSA -keysize 2048 -validity 1 -dname "CN=Throwaway old" >/dev/null 2>&1
apk="$work/dist/CAN-Scope-v2-$version.apk"
export CAN_ANDROID_BUILD_DIR="$work/build" CAN_ANDROID_DIST_DIR="$work/dist"
export CAN_ANDROID_RELEASE_KEYSTORE="$work/new.jks" CAN_ANDROID_RELEASE_KEY_ALIAS=new CAN_ANDROID_RELEASE_STORE_PASS=throwaway-new
bash android/build.sh >/dev/null
"$tools_dir/apksigner" verify --print-certs "$apk" | grep -q 'CN=Throwaway new'
echo "Release signing OK: $(basename -- "$apk")"
signed="$(sha256sum < "$apk")"
if CAN_ANDROID_RELEASE_STORE_PASS=wrong bash android/build.sh >/dev/null 2>&1; then
    echo 'A wrong keystore password must fail the build' >&2; exit 1
fi
[[ "$(sha256sum < "$apk")" == "$signed" ]] || { echo 'A failed build replaced the last good APK' >&2; exit 1; }
echo "Wrong password fails and leaves the last good APK in place"
"$tools_dir/apksigner" rotate --out "$work/lineage" \
    --old-signer --ks "$work/old.jks" --ks-key-alias old --ks-pass pass:throwaway-old --key-pass pass:throwaway-old-key \
    --new-signer --ks "$work/new.jks" --ks-key-alias new --ks-pass pass:throwaway-new
export CAN_ANDROID_SIGNING_LINEAGE="$work/lineage" CAN_ANDROID_OLD_KEYSTORE="$work/old.jks" CAN_ANDROID_OLD_KEY_ALIAS=old CAN_ANDROID_OLD_STORE_PASS=throwaway-old
if bash android/build.sh >/dev/null 2>&1; then
    echo 'Rotation must fail when the old key password differs and CAN_ANDROID_OLD_KEY_PASS is not set' >&2; exit 1
fi
[[ "$(sha256sum < "$apk")" == "$signed" ]] || { echo 'A failed rotation build replaced the last good APK' >&2; exit 1; }
export CAN_ANDROID_OLD_KEY_PASS=throwaway-old-key
bash android/build.sh >/dev/null
certs="$("$tools_dir/apksigner" verify --verbose --print-certs "$apk")"
grep -q 'Verified using v3 scheme (APK Signature Scheme v3): true' <<<"$certs"
grep -q 'CN=Throwaway old' <<<"$certs"
"$tools_dir/apksigner" lineage --in "$apk" --print-certs | grep -q 'CN=Throwaway old'
"$tools_dir/apksigner" lineage --in "$apk" --print-certs | grep -q 'CN=Throwaway new'
echo "Key rotation signing OK: old and new certificates in the APK lineage"
