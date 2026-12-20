#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
test_build_dir="$(mktemp -d)"
trap 'rm -rf -- "$test_build_dir"' EXIT
compile_run() {
    local name="$1"; shift
    cc -std=c11 -Ifirmware/main -Itests/stubs "tests/$name.c" "$@" -o "$test_build_dir/$name"
    "$test_build_dir/$name"
}
python3 tests/test_board_pins.py
python3 tests/test_local_clear.py
python3 tests/test_usb_wifi_clear.py
python3 tests/test_network_status_fallback.py
QT_QPA_PLATFORM=offscreen python3 tests/test_usb_pairing_display.py
compile_run test_key_debounce -Wall -Wextra -Werror
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 -Itests/key_stubs -Itests/status_led_stubs -Itests/settings_stubs -Itests/usb_stubs -Ifirmware/main tests/test_board_keys.c -o "$test_build_dir/test_board_keys"
"$test_build_dir/test_board_keys"
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 \
    -Itests/connection_approval_stubs -Itests/mini_status_stubs -Itests/status_led_stubs -Ifirmware/main \
    tests/test_connection_approval.c firmware/main/connection_approval.c -o "$test_build_dir/test_connection_approval"
"$test_build_dir/test_connection_approval"
for identity_config in "ESP32C5 1" "ESP32C5 2" "ESP32S3 1" "ESP32 1"; do
    read -r identity_target identity_port <<< "$identity_config"
    cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_$identity_target=1 -DCONFIG_CAN_LOCAL_PORT="$identity_port" \
        -Itests/stubs -Ifirmware/main tests/test_device_info.c firmware/main/ack_delivery.c -o "$test_build_dir/test_device_info"
    "$test_build_dir/test_device_info"
done
for can_port in 1 2; do
    cc -std=c11 -Wall -Wextra -Werror -DCONFIG_CAN_LOCAL_PORT="$can_port" \
        -Itests/board_io_stubs -Ifirmware/main tests/test_board_can.c firmware/main/board_can.c -o "$test_build_dir/test_board_can"
    "$test_build_dir/test_board_can"
done
compile_run test_board_ui firmware/main/board_ui_model.c firmware/main/settings_model.c firmware/main/board_ui_render.c firmware/main/board_ui_font.c firmware/main/board_ui_data.c
compile_run test_board_ui_animation -Wall -Wextra -Werror firmware/main/board_ui_animation.c firmware/main/board_ui_model.c firmware/main/settings_model.c firmware/main/board_ui_render.c firmware/main/board_ui_font.c
for led_config in "1 1 0" "1 0 0" "0 1 0"; do
    read -r led_enabled led_s3 led_c5 <<< "$led_config"
    cc -std=c11 -Wall -Wextra -Werror -DCONFIG_CAN_STATUS_LED="$led_enabled" -DCONFIG_IDF_TARGET_ESP32S3="$led_s3" -DCONFIG_IDF_TARGET_ESP32C5="$led_c5" \
        -Itests/status_led_stubs -Ifirmware/main tests/test_board_status_led.c firmware/main/board_status_led.c \
        -o "$test_build_dir/test_board_status_led"
    "$test_build_dir/test_board_status_led"
done
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 -DCONFIG_CAN_STATUS_LED=1 \
    -Itests/mini_status_stubs -Itests/status_led_stubs -Ifirmware/main tests/test_board_mini_status.c -o "$test_build_dir/test_board_mini_status"
"$test_build_dir/test_board_mini_status"
for buzzer_target in ESP32S3 ESP32C5; do
    cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_$buzzer_target=1 -Itests/buzzer_stubs -Ifirmware/main tests/test_board_buzzer.c firmware/main/board_buzzer.c -o "$test_build_dir/test_board_buzzer"
    "$test_build_dir/test_board_buzzer"
done
cc -std=c11 -Wall -Wextra -Werror -Itests/uart_stubs -Itests/dual_stubs -Ifirmware/main tests/test_uart_bridge.c firmware/main/wifi_uart_diag.c -o "$test_build_dir/test_uart_bridge"
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_BLE_TEST_DIAGNOSTICS=1 -Itests/uart_stubs -Itests/dual_stubs -Ifirmware/main tests/test_uart_bridge.c firmware/main/wifi_uart_diag.c -o "$test_build_dir/test_uart_bridge_diag"
"$test_build_dir/test_uart_bridge_diag"
"$test_build_dir/test_uart_bridge"
cc -std=c11 -Wall -Wextra -Werror -Itests/usb_stubs -Ifirmware/main tests/test_usb_link.c firmware/main/ack_delivery.c -o "$test_build_dir/test_usb_link"
"$test_build_dir/test_usb_link"
compile_run test_usb_protocol -Wall -Wextra -Werror
python3 tests/test_usb_crc.py
for settings_target in ESP32S3 ESP32C5; do
    cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_$settings_target=1 -Itests/settings_stubs -Itests/usb_stubs -Ifirmware/main tests/test_device_settings.c firmware/main/settings_model.c -o "$test_build_dir/test_device_settings"
    "$test_build_dir/test_device_settings"
done
compile_run test_network_protocol firmware/main/network_protocol.c
compile_run test_network_diagnostics -Wall -Wextra -Werror firmware/main/network_diagnostics.c
compile_run test_wifi_uart_diag -Wall -Wextra -Werror firmware/main/wifi_uart_diag.c
python3 firmware/tests/wifi_txtest/test_scan.py
python3 tests/test_wifi_can_options.py
python3 tests/test_wifi_can_power.py
python3 tests/test_can_hardware_bench.py
python3 tests/test_linux_tcp_info.py
cc -std=c11 -Wall -Wextra -Werror -Ifirmware/main tests/test_dual_protocol.c tests/dual_crypto_host.c firmware/main/dual_protocol.c firmware/main/dual_session.c -lcrypto -o "$test_build_dir/test_dual_protocol"
"$test_build_dir/test_dual_protocol"
cc -std=c11 -Wall -Wextra -Werror -Ddual_mac=real_dual_mac -Ifirmware/main -c tests/dual_crypto_host.c -o "$test_build_dir/dual_cache_crypto.o"
cc -std=c11 -Wall -Wextra -Werror -Ifirmware/main tests/test_dual_session_cache.c "$test_build_dir/dual_cache_crypto.o" firmware/main/dual_protocol.c firmware/main/dual_session.c -lcrypto -o "$test_build_dir/test_dual_session_cache"
"$test_build_dir/test_dual_session_cache"
compile_run test_dual_can_retry -Wall -Wextra -Werror
cc -std=c11 -Wall -Wextra -Werror -Itests/dual_stubs -Itests/status_led_stubs -Ifirmware/main tests/test_dual_runtime.c tests/dual_runtime_a.c tests/dual_runtime_b.c tests/dual_crypto_host.c firmware/main/dual_protocol.c firmware/main/dual_session.c -lcrypto -o "$test_build_dir/test_dual_runtime"
"$test_build_dir/test_dual_runtime"
"$test_build_dir/test_dual_runtime" --group-boot
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 -Itests/dual_stubs -Itests/status_led_stubs -Ifirmware/main tests/test_dual_runtime.c tests/dual_runtime_a.c tests/dual_runtime_b.c tests/dual_crypto_host.c firmware/main/dual_protocol.c firmware/main/dual_session.c -lcrypto -o "$test_build_dir/test_dual_mini"
"$test_build_dir/test_dual_mini"
"$test_build_dir/test_dual_mini" --group-boot
cc -std=c11 -Wall -Wextra -Werror -DCAN_DUAL_UART_LOOPBACK_TEST=1 -Itests/dual_stubs -Itests/status_led_stubs -Ifirmware/main tests/test_dual_runtime.c tests/dual_runtime_a.c tests/dual_runtime_b.c tests/dual_crypto_host.c firmware/main/dual_protocol.c firmware/main/dual_session.c -lcrypto -o "$test_build_dir/test_dual_uart_loopback"
"$test_build_dir/test_dual_uart_loopback"
compile_run test_firmware -DCONFIG_IDF_TARGET_ESP32S3=1
compile_run test_firmware -DCONFIG_IDF_TARGET_ESP32C5=1
compile_run test_firmware -DCONFIG_IDF_TARGET_ESP32C5=1 -DCONFIG_CAN_LOCAL_PORT=2
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 -Itests/uart_stubs -Itests/dual_stubs -Ifirmware/main tests/test_uart_bridge.c firmware/main/wifi_uart_diag.c -o "$test_build_dir/test_uart_c5"
"$test_build_dir/test_uart_c5"
cc -std=c11 -Wall -Wextra -Werror -DCONFIG_IDF_TARGET_ESP32C5=1 -Itests/usb_stubs -Ifirmware/main tests/test_usb_link.c firmware/main/ack_delivery.c -o "$test_build_dir/test_usb_c5"
"$test_build_dir/test_usb_c5"
compile_run test_home_status firmware/main/home_status.c
bash fixtures/stm32-h723/tests/run.sh
compile_run test_home_temperatures firmware/main/home_status.c
compile_run test_can_load firmware/main/can_load.c
compile_run test_can_rates firmware/main/can_rates.c
compile_run test_ack_delivery firmware/main/ack_delivery.c
compile_run test_motor_guard -Wall -Wextra -Werror firmware/main/motor_guard.c
compile_run test_feedback_poll firmware/main/feedback_poll.c firmware/main/ack_delivery.c
compile_run test_notify_resource firmware/main/notify_resource.c firmware/main/ack_delivery.c
compile_run test_network_read -Wall -Wextra -Werror firmware/main/network_read.c
compile_run test_notify_schedule -Wall -Wextra -Werror firmware/main/notify_schedule.c
compile_run test_ble_connection_policy -Wall -Wextra -Werror firmware/main/ble_connection_policy.c
cc -std=c11 -Itests/name_stubs -Ifirmware/main tests/test_name_store.c firmware/main/name_store.c -o "$test_build_dir/test_name_store"
"$test_build_dir/test_name_store"
python3 tests/test_query_tx_filter.py
python3 tests/test_uart_downstream.py
python3 scripts/dual-uart-measure.py --self-test
python3 tests/test_build_scripts.py
python3 tests/test_versions.py
python3 tests/test_asset_routes.py
python3 tests/test_request_codes.py
python3 tests/test_android_motor_clock.py
python3 tests/test_android_keep_links.py
python3 tests/test_panel_font.py
python3 tests/test_panel_dma.py
python3 tests/test_serial_hardware.py
python3 tests/test_ble_stress.py
python3 tests/test_ble_startup_hardware.py
python3 tests/test_fixture_requests.py
python3 tests/test_hardware_bench_lock.py
python3 tests/test_usb_management.py
python3 tests/test_usb_delivery_loss_hardware.py
python3 tests/test_ble_connection_glue.py
python3 tests/test_ble_can_batch.py
python3 tests/test_wifi_handoff.py
python3 tests/test_network_discovery.py
python3 tests/test_wifi_tx_power.py
python3 tests/test_wifi_socket_diag.py
python3 tests/test_wifi_batch.py
python3 tests/test_wifi_tls_flow.py
PYTHONPATH=desktop python3 -m unittest discover -s desktop/tests -p 'test_pairing_settings.py'
PYTHONPATH=desktop python3 -m unittest discover -s desktop/tests -p 'test_i18n.py'
PYTHONPATH=desktop python3 -m unittest discover -s desktop/tests -p 'test_fault_log.py'
python3 tests/test_transport_drop_ownership.py
python3 tests/test_wifi_tls_check.py
node tests/test_imu.js
node tests/test_motor_catalog.js
node tests/test_motor_receive.js
cc -std=c11 -Wall -Wextra -Werror -Ifirmware/main -Itests/stubs tests/test_dm_protocol.c firmware/main/home_status.c -o "$test_build_dir/test_dm_protocol"
node tests/test_dm_protocol.js "$test_build_dir/test_dm_protocol"
node tests/test_history.js
node tests/test_can_monitor.cjs
node tests/test_can_render.cjs
node tests/test_motor_curve.cjs
node tests/test_motor_samples.cjs
node tests/test_motor_query.cjs
node tests/test_desktop_query_metrics.cjs
node tests/test_desktop_manual_result.cjs
node tests/test_desktop_appearance.cjs
node tests/test_desktop_motor_control.cjs
node tests/test_desktop_motor_sort.cjs
node tests/test_android_developer_mode.cjs
node tests/test_motor_visual_control.cjs
node tests/test_control_tuning_backup.cjs
node tests/test_device_info.cjs
node tests/test_android_firmware_ota.cjs
node tests/test_android_manual_fd.cjs
node tests/test_uart_ui.cjs
node tests/test_uart_motor.cjs
node tests/test_uart_render.cjs
node tests/test_uart_waveform.cjs
node tests/test_theme_sync.cjs
node tests/test_home_settings.cjs
node tests/test_keyboard_tabs.cjs
node tests/test_glass_chrome.cjs
python3 tests/test_appearance_assets.py
node tests/test_i18n.cjs
node tests/test_i18n_pages.cjs
node tests/test_select_sheet.cjs
java_src=android/app/src/main/java/dev/qianmo/canview
javac -encoding UTF-8 -d "$test_build_dir/java" \
    "$java_src/LanIngress.java" "$java_src/WebConfirm.java" "$java_src/LanWriteSlot.java" "$java_src/PickerGrace.java" "$java_src/ScreenHold.java" "$java_src/LanTransport.java" "$java_src/MonitorCommands.java" "$java_src/CanWriteQueue.java" "$java_src/CanTxResult.java" "$java_src/FeedbackQueries.java" "$java_src/HomeTelemetry.java" \
    "$java_src/PollingStatus.java" "$java_src/ReconnectHistory.java" "$java_src/TelemetryInbox.java" "$java_src/ConnectionPriority.java" "$java_src/BleNotifications.java" "$java_src/LanSubnet.java" "$java_src/ThemeColors.java" "$java_src/MotorControl.java" "$java_src/MotorSession.java" "$java_src/HostWifi.java" "$java_src/AppUpdate.java" "$java_src/FirmwareOta.java" "$java_src/FirmwareTarget.java" "$java_src/RequestCodes.java" "$java_src/I18n.java" tests/*Test.java
for name in LanIngressTest WebConfirmTest FeedbackQueriesTest HomeTelemetryTest MonitorCommandsTest LanWriteSlotTest PickerGraceTest ScreenHoldTest CanWriteQueueTest PollingStatusTest ReconnectHistoryTest TelemetryInboxTest ConnectionPriorityTest BleNotificationsTest LanSubnetTest LanDiscoveryTest LanPacketReadTest ThemeColorsTest MotorControlTest HostWifiTest AppUpdateTest FirmwareTargetTest I18nTest AndroidRegexTest; do
    java -cp "$test_build_dir/java" "dev.qianmo.canview.$name"
done

if [[ "${CAN_TEST_NO_KEY_FILES:-0}" == 1 ]]; then
    printf 'SKIP: Java TLS keystore integration (CAN_TEST_NO_KEY_FILES=1); no private key file generated\n'
else
keytool -genkeypair -alias test -keyalg EC -groupname secp256r1 -dname "CN=localhost" -validity 1 -storetype PKCS12 -keystore "$test_build_dir/test.p12" -storepass testpass -keypass testpass >/dev/null 2>&1
java -cp "$test_build_dir/java" dev.qianmo.canview.LanTransportTest "$test_build_dir/test.p12"
java -cp "$test_build_dir/java" dev.qianmo.canview.FirmwareOtaTest "$test_build_dir/test.p12"
fi
