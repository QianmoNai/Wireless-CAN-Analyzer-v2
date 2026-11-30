#pragma once
#include <stdbool.h>
#include <stdint.h>

// S3 GPIO3; C5 uses two CAN LEDs, one UART LED, a settings LED and an independent WS2812.
void board_status_led_init(void);
// Call from the CAN owner task. Counters must describe actual CAN RX/TX success,
// not commands queued for transmission or packets delivered to an App.
void board_status_led_update(bool connected, uint32_t rx_count,
                             uint32_t tx_count, uint32_t now_ms);
// Wi-Fi provisioning/association state: 0 idle, 1 connecting, 2 connected,
// 4 failed.  The C5 worker turns these into a visible color/blink and a
// bounded audible transition cue.

#include "sdkconfig.h"
enum { BOARD_ACTIVITY_CAN1, BOARD_ACTIVITY_CAN2, BOARD_ACTIVITY_UART, BOARD_ACTIVITY_COUNT };
enum { BOARD_FEEDBACK_CHANGED=1, BOARD_FEEDBACK_CLEAR, BOARD_FEEDBACK_ERROR };
#if CONFIG_IDF_TARGET_ESP32C5
// Atomic counters only, safe in CAN callbacks. Never drives a pin in an ISR.
void board_status_led_activity(unsigned channel);
// Coalesced error alert; worker rate-limits the passive buzzer.
void board_status_led_alert(void);
void board_status_led_pairing(bool active);
// Flash the WS2812 while the current BLE pairing waits for local approval.
void board_status_led_pairing_confirmation(bool pending);
void board_status_led_group(unsigned group, bool preview);
void board_status_led_group_link(bool enabled, bool connected);
void board_status_led_network(unsigned state);
// Short local feedback overlay for a physical key action. The status worker
// owns the WS2812 and buzzer timing; callers never touch either from a key ISR.
void board_status_led_feedback(unsigned code);
void board_status_led_sound(bool enabled);
// Request a short tone without overriding the mode indicators.
void board_status_led_beep(void);
#else
static inline void board_status_led_activity(unsigned channel) {(void)channel;}
static inline void board_status_led_alert(void) {}
static inline void board_status_led_pairing(bool active) {(void)active;}
static inline void board_status_led_pairing_confirmation(bool pending) {(void)pending;}
static inline void board_status_led_group(unsigned group, bool preview) {(void)group;(void)preview;}
static inline void board_status_led_group_link(bool enabled, bool connected) {(void)enabled;(void)connected;}
static inline void board_status_led_network(unsigned state) {(void)state;}
static inline void board_status_led_feedback(unsigned code) {(void)code;}
static inline void board_status_led_sound(bool enabled) {(void)enabled;}
static inline void board_status_led_beep(void) {}
#endif
