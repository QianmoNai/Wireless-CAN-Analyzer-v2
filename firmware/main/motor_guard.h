#pragma once
/* Developer-mode motor guard: host-armed stop frames sent by the CAN owner
 * when the host stops renewing its lease, the link drops, or a stop is
 * requested. Pure state machine; the caller owns locking and CAN TX. */
#include <stdbool.h>
#include <stdint.h>

#define MOTOR_GUARD_COMMAND 0x24
#define MOTOR_GUARD_EVENT 0x25
#define MOTOR_GUARD_SLOTS 4
#define MOTOR_GUARD_TIMEOUT_MS 300
#define MOTOR_GUARD_ATTEMPTS 3

enum { MOTOR_GUARD_OP_ARM = 1, MOTOR_GUARD_OP_RENEW = 2, MOTOR_GUARD_OP_STOP = 3 };
enum { MOTOR_GUARD_OK = 0, MOTOR_GUARD_TRIPPED = 1, MOTOR_GUARD_REJECTED = 2 };
enum {
    MOTOR_GUARD_REASON_NONE = 0,
    MOTOR_GUARD_REASON_TIMEOUT = 1,   /* no renew within MOTOR_GUARD_TIMEOUT_MS */
    MOTOR_GUARD_REASON_LINK = 2,      /* host link lost or session reset */
    MOTOR_GUARD_REASON_STOP = 3,      /* host stop (guard op 3 or command 0x21) */
    MOTOR_GUARD_REASON_UART = 4,      /* data lane switched to UART */
};

typedef struct {
    bool armed, pending;
    uint8_t channel, attempts; /* channel 0 = CAN1, 1 = CAN2 */
    uint32_t id;
    uint8_t data[8];
} motor_guard_slot_t;

typedef struct {
    motor_guard_slot_t slot[MOTOR_GUARD_SLOTS];
    int64_t deadline_ms;
    uint8_t reason;       /* last trip reason, reported once */
    bool report;          /* a trip status event is waiting to be published */
    bool flush;           /* queued CAN commands must be discarded once */
} motor_guard_t;

typedef struct {
    uint8_t slot, channel, attempts;
    uint32_t id;
    uint8_t data[8];
} motor_guard_frame_t;

void motor_guard_init(motor_guard_t *g);
/* Validates and applies a 20-byte command 0x24, filling the 20-byte status
 * event. Returns false for malformed packets (no state change, no event). */
bool motor_guard_command(motor_guard_t *g, const uint8_t p[20], int64_t now_ms,
                         bool can_selected, uint8_t reply[20]);
bool motor_guard_armed(const motor_guard_t *g);
bool motor_guard_pending(const motor_guard_t *g);
/* Moves every armed slot to pending stop frames; returns true if any. */
bool motor_guard_trip(motor_guard_t *g, uint8_t reason);
/* Trips on lease expiry or lost link; then pops the next stop frame whose
 * channel bit is set in ready_mask (bit0 CAN1, bit1 CAN2). Frames for a
 * recovering channel stay pending. */
bool motor_guard_take(motor_guard_t *g, int64_t now_ms, bool connected, unsigned ready_mask,
                      motor_guard_frame_t *frame);
/* Re-queues a stop frame whose CAN TX failed, up to MOTOR_GUARD_ATTEMPTS. */
void motor_guard_failed(motor_guard_t *g, const motor_guard_frame_t *frame);
/* True once after any trip: the owner discards queued CAN commands so a
 * setpoint queued before the trip cannot follow the stop frame. */
bool motor_guard_take_flush(motor_guard_t *g);
/* Fills the asynchronous trip report (token 0) once per trip. */
bool motor_guard_report(motor_guard_t *g, uint8_t reply[20]);
