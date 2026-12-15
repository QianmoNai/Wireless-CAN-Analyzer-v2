#!/usr/bin/env bash
# Installs the debug APK on a running emulator or device, starts it, and fails if
# the app crashes or is gone a few seconds later. Host tests run on the JVM and
# cannot see Android-only runtime failures, such as a regex flag that Android's
# ICU-backed java.util.regex rejects (the Android 11 start-up crash in I18n).
set -euo pipefail
apk="${1:-android/dist/CAN-Scope-v2-debug.apk}"
pkg=dev.qianmo.canview.v2
activity=dev.qianmo.canview.MainActivity
wait_s="${CAN_LAUNCH_WAIT:-15}"

adb wait-for-device
adb shell getprop ro.build.version.release | sed 's/^/Android /'
# -g grants the runtime permissions, so no permission dialog stands in front of the app.
adb install -r -g "$apk"
adb logcat -c || true

fail=0
for run in 1 2; do
    adb shell am force-stop "$pkg"
    adb shell am start -W -n "$pkg/$activity"
    sleep "$wait_s"
    if [[ -z "$(adb shell pidof "$pkg" | tr -d '\r')" ]]; then
        printf 'FAIL: %s is not running %ss after start %s\n' "$pkg" "$wait_s" "$run" >&2
        fail=1
    fi
done

crash="$(adb logcat -d -b crash 2>/dev/null || true)"
if grep -q "$pkg" <<<"$crash"; then
    printf 'FAIL: crash log for %s:\n%s\n' "$pkg" "$crash" >&2
    fail=1
fi
if [[ "$fail" != 0 ]]; then
    adb logcat -d -t 300 '*:E' >&2 || true
    exit 1
fi
printf 'PASS: %s started twice and kept running.\n' "$pkg"
