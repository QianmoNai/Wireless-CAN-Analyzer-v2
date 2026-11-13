#pragma once
#include "sdkconfig.h"
#if CONFIG_IDF_TARGET_ESP32C5
void board_keys_init(void);
#else
static inline void board_keys_init(void) {}
#endif
