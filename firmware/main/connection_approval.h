#pragma once

#include <stdbool.h>
#include <stdint.h>

enum connection_approval_status {
    CONNECTION_APPROVAL_NONE,
    CONNECTION_APPROVAL_WAITING,
    CONNECTION_APPROVAL_ACCEPTED
};

// The transport keeps the returned request until it activates or abandons
// that session. Zero means another request is active or no ID is available.
uint32_t connection_approval_begin(void);
enum connection_approval_status connection_approval_status(uint32_t request);
void connection_approval_cancel(uint32_t request);

// The keys task remembers the request at the start of the chord. Releasing
// the chord can approve that request once, before its 60-second deadline.
uint32_t connection_approval_pending(void);
bool connection_approval_accept(uint32_t request);
