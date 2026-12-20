#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
sdk_dir="${ANDROID_HOME:-$HOME/Android/Sdk}"
project_key="$(printf '%s' "$project_dir" | sha256sum | cut -c1-16)"
build_dir="${CAN_ANDROID_BUILD_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/can-scope-android/$project_key}"
key_dir="$HOME/.local/share/can-scope"
tools_dir="$sdk_dir/build-tools/35.0.0"
android_jar="$sdk_dir/platforms/android-35/android.jar"
# CAN_ANDROID_DIST_DIR lets a self-test publish somewhere other than the real
# android/dist, so it never replaces or deletes an APK already built there.
dist_dir="${CAN_ANDROID_DIST_DIR:-$project_dir/dist}"
mkdir -p "$build_dir" "$dist_dir" "$key_dir"
exec 9>"$build_dir/build.lock"
flock -n 9 || { printf 'Another Android build is using %s\n' "$build_dir" >&2; exit 1; }
# Deleted/renamed Java classes and obsolete multidex files must not enter an APK.
rm -rf -- "$build_dir/classes" "$build_dir/dex"
mkdir -p "$build_dir/classes" "$build_dir/dex"
"$tools_dir/aapt2" compile --dir "$project_dir/app/src/main/res" -o "$build_dir/resources.zip"
"$tools_dir/aapt2" link "$build_dir/resources.zip" -I "$android_jar" --manifest "$project_dir/app/src/main/AndroidManifest.xml" -A "$project_dir/app/src/main/assets" -o "$build_dir/base.apk"
mapfile -t sources < <(find "$project_dir/app/src/main/java" -name '*.java' -type f)
javac -encoding UTF-8 -source 8 -target 8 -Xlint:-options -classpath "$android_jar" -d "$build_dir/classes" "${sources[@]}"
jar cf "$build_dir/classes.jar" -C "$build_dir/classes" .
"$tools_dir/d8" --lib "$android_jar" --min-api 26 --output "$build_dir/dex" "$build_dir/classes.jar"
cp "$build_dir/base.apk" "$build_dir/unsigned.apk"
python3 - "$build_dir" <<'PYZIP'
import pathlib, sys, zipfile
build = pathlib.Path(sys.argv[1])
with zipfile.ZipFile(build / 'unsigned.apk', 'a', compression=zipfile.ZIP_DEFLATED) as apk:
    for dex in (build / 'dex').glob('classes*.dex'):
        apk.write(dex, dex.name)
PYZIP
"$tools_dir/zipalign" -f -p 4 "$build_dir/unsigned.apk" "$build_dir/aligned.apk"
manifest="$project_dir/app/src/main/AndroidManifest.xml"
if [[ -n "${CAN_ANDROID_RELEASE_KEYSTORE:-}" ]]; then
    # Release signing: the key is generated and kept by the owner (see
    # docs/ANDROID_SIGNING.md). This script never creates a release key, and
    # passwords reach apksigner through environment variables only.
    : "${CAN_ANDROID_RELEASE_KEY_ALIAS:?set CAN_ANDROID_RELEASE_KEY_ALIAS}"
    : "${CAN_ANDROID_RELEASE_STORE_PASS:?set CAN_ANDROID_RELEASE_STORE_PASS}"
    [[ -f "$CAN_ANDROID_RELEASE_KEYSTORE" ]] || { printf 'Release keystore not found: %s\n' "$CAN_ANDROID_RELEASE_KEYSTORE" >&2; exit 1; }
    release_key_pass=CAN_ANDROID_RELEASE_KEY_PASS
    [[ -n "${CAN_ANDROID_RELEASE_KEY_PASS:-}" ]] || release_key_pass=CAN_ANDROID_RELEASE_STORE_PASS
    release_signer=(--ks "$CAN_ANDROID_RELEASE_KEYSTORE" --ks-key-alias "$CAN_ANDROID_RELEASE_KEY_ALIAS" --ks-pass env:CAN_ANDROID_RELEASE_STORE_PASS --key-pass "env:$release_key_pass")
    if [[ -n "${CAN_ANDROID_SIGNING_LINEAGE:-}" ]]; then
        # Key rotation: Android 8 checks the v1/v2 signature, which stays on the
        # old key; Android 9+ reads the lineage and accepts the new key.
        : "${CAN_ANDROID_OLD_KEYSTORE:?set CAN_ANDROID_OLD_KEYSTORE when CAN_ANDROID_SIGNING_LINEAGE is set}"
        : "${CAN_ANDROID_OLD_STORE_PASS:?set CAN_ANDROID_OLD_STORE_PASS when CAN_ANDROID_SIGNING_LINEAGE is set}"
        [[ -f "$CAN_ANDROID_SIGNING_LINEAGE" ]] || { printf 'Signing lineage not found: %s\n' "$CAN_ANDROID_SIGNING_LINEAGE" >&2; exit 1; }
        [[ -f "$CAN_ANDROID_OLD_KEYSTORE" ]] || { printf 'Old keystore not found: %s\n' "$CAN_ANDROID_OLD_KEYSTORE" >&2; exit 1; }
        # An old JKS keeps its key password when only the store password was
        # changed; CAN_ANDROID_OLD_KEY_PASS covers that, else the store password.
        old_key_pass=CAN_ANDROID_OLD_KEY_PASS
        [[ -n "${CAN_ANDROID_OLD_KEY_PASS:-}" ]] || old_key_pass=CAN_ANDROID_OLD_STORE_PASS
        sign_args=(--lineage "$CAN_ANDROID_SIGNING_LINEAGE"
            --ks "$CAN_ANDROID_OLD_KEYSTORE" --ks-key-alias "${CAN_ANDROID_OLD_KEY_ALIAS:-androiddebugkey}" --ks-pass env:CAN_ANDROID_OLD_STORE_PASS --key-pass "env:$old_key_pass"
            --next-signer "${release_signer[@]}")
    else
        sign_args=("${release_signer[@]}")
    fi
    version_name="$(sed -n 's/.*android:versionName="\([^"]*\)".*/\1/p' "$manifest" | head -n 1)"
    [[ "$version_name" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { printf 'Cannot read versionName from %s\n' "$manifest" >&2; exit 1; }
    apk_name="CAN-Scope-v2-$version_name.apk"
else
    if [[ ! -f "$key_dir/debug.keystore" ]]; then
        keytool -genkeypair -keystore "$key_dir/debug.keystore" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=CAN Scope Development,O=Local Development,C=CN'
    fi
    sign_args=(--ks "$key_dir/debug.keystore" --ks-key-alias androiddebugkey --ks-pass pass:android --key-pass pass:android)
    apk_name="CAN-Scope-v2-debug.apk"
fi
"$tools_dir/apksigner" sign "${sign_args[@]}" --out "$build_dir/signed.apk" "$build_dir/aligned.apk"
"$tools_dir/apksigner" verify --verbose --print-certs "$build_dir/signed.apk"
publish_apk="$(mktemp "$dist_dir/.CAN-Scope-v2-XXXXXX.apk")"
trap 'rm -f -- "$publish_apk"' EXIT
cp -- "$build_dir/signed.apk" "$publish_apk"
mv -f -- "$publish_apk" "$dist_dir/$apk_name"
printf '\nAPK: %s\n' "$dist_dir/$apk_name"
