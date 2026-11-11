#pragma once
#include "sdkconfig.h"

// Chip GPIO numbers, not U1 header positions. C5 wiring: LCEDA v2 main branch,
// SCH_PAGE ticket 38950, 2026-11-08 14:38:55. See docs/ESP32_C5.md.
#if CONFIG_IDF_TARGET_ESP32C5
#define BOARD_CAN1_TX 3
#define BOARD_CAN1_RX 4
#define BOARD_CAN2_TX 6
#define BOARD_CAN2_RX 7
#if CONFIG_CAN_LOCAL_PORT == 2
#define BOARD_CAN_TX BOARD_CAN2_TX
#define BOARD_CAN_RX BOARD_CAN2_RX
#define BOARD_CAN_UNUSED_TX BOARD_CAN1_TX
#else
#define BOARD_CAN_TX BOARD_CAN1_TX
#define BOARD_CAN_RX BOARD_CAN1_RX
#define BOARD_CAN_UNUSED_TX BOARD_CAN2_TX
#endif
#define BOARD_CAN_STB -1 // U2/U3 S pin 7 is wired to GND: always normal mode.
#define BOARD_UART_TX 11
#define BOARD_UART_RX 12
#define BOARD_USB_DM 13 // Chip fixed; U1 module's internal USB is not drawn.
#define BOARD_USB_DP 14
#define BOARD_STATUS_LED -1 // No direct GPIO LED; U6 P7 -> LED1, active low.
#define BOARD_BT1 5
#define BOARD_BT2 -1
#define BOARD_BT3 -1
#define BOARD_I2C_SDA 0
#define BOARD_I2C_SCL 1
#define BOARD_TCA9534_ADDR 0x20 // A2/A1/A0 grounded, TCA9534 (not 9534A).
#define BOARD_TCA_INPUT_MASK 0x07
#define BOARD_TCA_LCD_RESET 3
#define BOARD_TCA_LED1 7
#define BOARD_BACKLIGHT 2
#define BOARD_LCD_RESET -1 // U6 P3 RESETs; external active-low reset.
#define BOARD_LCD_DC 8
#define BOARD_LCD_CS -1 // U4 pin 8 is grounded; dedicated SPI2 bus.
#define BOARD_LCD_MOSI 9
#define BOARD_LCD_CLOCK 10
#define BOARD_BUZZER 15
#elif CONFIG_IDF_TARGET_ESP32S3
#define BOARD_CAN_TX 4
#define BOARD_CAN_RX 5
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
// All routed application GPIOs are unique. Reserve both CAN ports and the
// I2C bus even with panel/LED disabled; never shift the -1 (absent) sentinels.
#define BOARD_PIN_BIT(pin) (1ULL << (pin))
#define BOARD_ACTIVE_PINS (BOARD_PIN_BIT(BOARD_CAN1_TX) | BOARD_PIN_BIT(BOARD_CAN1_RX) | \
    BOARD_PIN_BIT(BOARD_CAN2_TX) | BOARD_PIN_BIT(BOARD_CAN2_RX) | \
    BOARD_PIN_BIT(BOARD_UART_TX) | BOARD_PIN_BIT(BOARD_UART_RX) | \
    BOARD_PIN_BIT(BOARD_I2C_SDA) | BOARD_PIN_BIT(BOARD_I2C_SCL) | BOARD_PIN_BIT(BOARD_BT1) | \
    BOARD_PIN_BIT(BOARD_BACKLIGHT) | BOARD_PIN_BIT(BOARD_LCD_DC) | BOARD_PIN_BIT(BOARD_LCD_MOSI) | \
    BOARD_PIN_BIT(BOARD_LCD_CLOCK) | BOARD_PIN_BIT(BOARD_BUZZER))
_Static_assert(__builtin_popcountll(BOARD_ACTIVE_PINS) == 14, "Board GPIO assignments overlap");
_Static_assert((BOARD_ACTIVE_PINS & ((0x7fULL << 16) | (3ULL << 13))) == 0 &&
               (BOARD_ACTIVE_PINS >> 29) == 0, "Board GPIO uses flash/PSRAM, USB or invalid pads");
#endif
