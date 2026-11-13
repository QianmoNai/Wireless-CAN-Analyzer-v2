#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

// C5: passive 3 kHz on GPIO8. S3 retains its active buzzer drive.
// LEDC timer/channel 1; initialization is silent.
esp_err_t board_buzzer_init(void);
esp_err_t board_buzzer_set(bool enabled, uint8_t volume);
void board_buzzer_stop(void);
