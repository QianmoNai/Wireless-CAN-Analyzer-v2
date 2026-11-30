#pragma once
#include "ble_bridge.h"
#include <stddef.h>
void network_init(void);
// 0 BLE, 1 LAN Wi-Fi, 2 dual A, 3 dual B, 4 native USB.
void network_set_mode(unsigned mode);
unsigned network_get_mode(void);
bool network_dual_mode(void);
bool network_wifi_mode(void);
bool network_usb_mode(void);
bool network_connected(void);
bool network_send(const bridge_packet_t *packet);
// Packet length is exactly 20 bytes.
int network_config_write(const uint8_t packet[20]);
int network_config_write_usb(const uint8_t packet[20]);
void network_usb_status(uint8_t out[20], uint32_t token);
size_t network_config_read(char *json, size_t capacity);
void network_config_disconnect(void);
// Thread-safe local display status. The legacy pairing field is UINT32_MAX.
void network_display(uint8_t *state, char ip[16], uint32_t *pairing);

// Physical K2 request; serializes with provisioning. Completion drives feedback.
bool network_factory_clear_local(void);
