#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "mbedtls/ssl.h"
extern char network_fingerprint[65];
int network_select_certificate(mbedtls_ssl_context *ssl);
extern uint8_t network_token[32];
bool network_identity_init(void);
