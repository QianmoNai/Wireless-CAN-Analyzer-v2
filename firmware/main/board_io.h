#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

// Initialize once in app_main before starting the LED/UI tasks. On C5 a low
// priority worker owns polling/LED traffic so the CAN owner never waits on I2C.
esp_err_t board_io_init(void);
bool board_io_inputs(uint8_t *inputs);
esp_err_t board_io_lcd_reset(bool released);
esp_err_t board_io_status_led(bool on);
