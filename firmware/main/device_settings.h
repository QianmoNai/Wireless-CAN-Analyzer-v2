#pragma once
#include "settings_protocol.h"

// Preserve the existing local_panel/settings NVS key across board upgrades.
// Remote settings work without a panel. Snapshot CAS is used by legacy S3 UI.
void device_settings_init(void);
uint32_t device_settings_read(ui_model_t *ui);
void device_settings_update(const ui_model_t *ui,uint32_t expected);
bool device_settings_save_failed(void);
// Returns the same ATT admission codes as other bridge commands. A valid
// request always fills reply; result 2 reports a durable-save failure.
int device_settings_command(const uint8_t packet[20],bridge_packet_t *reply);

enum { DEVICE_LOCAL_CYCLE, DEVICE_LOCAL_BLE, DEVICE_LOCAL_MUTE, DEVICE_LOCAL_DATA };
// Durable update under the shared settings mutex; false leaves live settings intact.
bool device_settings_local(unsigned action);
// Apply a paired peer's data-mode selection without sending it back.
bool device_settings_sync_data(bool uart);
