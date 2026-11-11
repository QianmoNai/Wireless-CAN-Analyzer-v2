#pragma once
#include <stdbool.h>
#include <stdint.h>

// S3 GPIO3 active high; C5 U6 P7/LED1 active low. Independent of LCD task.
void board_status_led_init(void);
// Call from the CAN owner task. Counters must describe actual CAN RX/TX success,
// not commands queued for transmission or packets delivered to an App.
void board_status_led_update(bool connected, uint32_t rx_count,
                             uint32_t tx_count, uint32_t now_ms);
