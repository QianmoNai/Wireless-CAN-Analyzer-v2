#pragma once
#include <stdatomic.h>
#include "esp_tls.h"

void firmware_ota_watch_boot(void);
void firmware_ota_can_ready(void);
void firmware_ota_server_ready(void);
void firmware_ota_session(esp_tls_t *tls, unsigned epoch, const atomic_uint *network_epoch);
