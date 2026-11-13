#pragma once
#include "sdkconfig.h"

// Chip GPIO numbers, not U1 header positions. v2mini EDA review ticket 46528,
// 2026-11-13 18:05:01 +08:00. LED functions follow the latest user pin assignment.
#if CONFIG_IDF_TARGET_ESP32C5
#define BOARD_CAN1_TX 3
#define BOARD_CAN1_RX 4
#define BOARD_CAN2_TX 9
#define BOARD_CAN2_RX 10
#if CONFIG_CAN_LOCAL_PORT == 2
#define BOARD_CAN_TX BOARD_CAN2_TX
#define BOARD_CAN_RX BOARD_CAN2_RX
#define BOARD_CAN_UNUSED_TX BOARD_CAN1_TX
#else
#define BOARD_CAN_TX BOARD_CAN1_TX
#define BOARD_CAN_RX BOARD_CAN1_RX
#define BOARD_CAN_UNUSED_TX BOARD_CAN2_TX
#endif
#define BOARD_CAN_STB -1 // Both transceiver S pins are grounded.
#define BOARD_UART_TX 11 // H2.4 TX2; also the chip's default UART0 TX pad.
#define BOARD_UART_RX 12 // H2.3 RX2; module USB-UART wiring is not shown.
#define BOARD_UART_PORT 1 // The implementation uses UART1 with the GPIO matrix.
#define BOARD_USB_DM 13 // Fixed USB pads; module internal wiring is not shown.
#define BOARD_USB_DP 14
#define BOARD_LED_CAN1 2 // LED-C1, active-high
#define BOARD_LED_CAN2 7 // LED-C2, active-high; strapping-related, output only after boot
#define BOARD_LED_UART 6 // LED-U, H2 activity, active-high
#define BOARD_LED_SETTINGS 5 // LED-S, active-high
#define BOARD_KEY_K1 0 // active-low to GND, internal pull-up
#define BOARD_KEY_K2 1 // active-low to GND, internal pull-up
#define BOARD_WS2812 15
#define BOARD_BUZZER 8 // Passive 3 kHz buzzer via AO3400A.
#elif CONFIG_IDF_TARGET_ESP32S3
#define BOARD_CAN_TX 4
#define BOARD_CAN_RX 5
#define BOARD_UART_PORT 1
#define BOARD_UART_TX 43
#define BOARD_UART_RX 44
#define BOARD_USB_DM 19
#define BOARD_USB_DP 20
#define BOARD_STATUS_LED 3
#define BOARD_BT1 1
#define BOARD_BT2 2
#define BOARD_BT3 7
#define BOARD_BACKLIGHT 6
#define BOARD_LCD_RESET 8
#define BOARD_LCD_DC 9
#define BOARD_LCD_CS 10
#define BOARD_LCD_MOSI 11
#define BOARD_LCD_CLOCK 12
#define BOARD_BUZZER 13
#else // Legacy ESP32: no local panel, native USB or UART bridge.
#define BOARD_CAN_TX 21
#define BOARD_CAN_RX 22
#define BOARD_BUZZER -1
#endif

#if CONFIG_IDF_TARGET_ESP32C5
#define BOARD_PIN_BIT(pin) (1ULL << (pin))
#define BOARD_ACTIVE_PINS (BOARD_PIN_BIT(BOARD_CAN1_TX) | BOARD_PIN_BIT(BOARD_CAN1_RX) | \
    BOARD_PIN_BIT(BOARD_CAN2_TX) | BOARD_PIN_BIT(BOARD_CAN2_RX) | \
    BOARD_PIN_BIT(BOARD_UART_TX) | BOARD_PIN_BIT(BOARD_UART_RX) | \
    BOARD_PIN_BIT(BOARD_LED_CAN1) | BOARD_PIN_BIT(BOARD_LED_UART) | \
    BOARD_PIN_BIT(BOARD_LED_CAN2) | BOARD_PIN_BIT(BOARD_WS2812) | \
    BOARD_PIN_BIT(BOARD_BUZZER) | BOARD_PIN_BIT(BOARD_KEY_K1) | \
    BOARD_PIN_BIT(BOARD_KEY_K2) | BOARD_PIN_BIT(BOARD_LED_SETTINGS))
_Static_assert(__builtin_popcountll(BOARD_ACTIVE_PINS) == 14, "Board GPIO assignments overlap");
_Static_assert(BOARD_ACTIVE_PINS == 0x9fffULL, "v2mini must reserve USB13/14 and storage pads");
_Static_assert(BOARD_LED_CAN2 == 7 && BOARD_LED_SETTINGS == 5 &&
               BOARD_KEY_K1 == 0 && BOARD_KEY_K2 == 1,
               "v2mini LED-C2 uses strap GPIO7 and LED-S uses GPIO5");
_Static_assert(BOARD_UART_PORT == 1 && BOARD_UART_TX == 11 && BOARD_UART_RX == 12,
               "UART1 is always routed to H2");
#endif
