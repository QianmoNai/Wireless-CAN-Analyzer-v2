#pragma once
#include "esp_err.h"
#define GPIO_MODE_OUTPUT 2
esp_err_t gpio_set_level(int pin,unsigned value);
esp_err_t gpio_set_direction(int pin,int mode);
