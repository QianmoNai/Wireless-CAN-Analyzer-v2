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
/* Event byte 2. DONE follows a trip once every stop frame got a final CAN
 * result: byte 6 frames ACKed, byte 7 frames abandoned after retries. */
enum { MOTOR_GUARD_OK = 0, MOTOR_GUARD_TRIPPED = 1, MOTOR_GUARD_REJECTED = 2, MOTOR_GUARD_DONE = 3 };
enum {
    MOTOR_GUARD_REASON_NONE = 0,
    MOTOR_GUARD_REASON_TIMEOUT = 1,   /* no renew within MOTOR_GUARD_TIMEOUT_MS */
    MOTOR_GUARD_REASON_LINK = 2,      /* host link lost or session reset */
    MOTOR_GUARD_REASON_STOP = 3,      /* host stop (guard op 3, command 0x21, rename) */
    MOTOR_GUARD_REASON_UART = 4,      /* data lane switched to UART */
    MOTOR_GUARD_REASON_BUSY = 5,      /* arm refused: this slot's previous stop frame is unfinished */
};

typedef struct {
    bool armed, pending, inflight;
    uint8_t channel, attempts; /* channel 0 = CAN1, 1 = CAN2 */
    uint32_t id;
    uint8_t data[8];
} motor_guard_slot_t;

/* Heartbeat timing of the latest lease, in device uptime ms (0 = not yet).
 * Kept after a trip until the next accepted arm so a diagnostic read can
 * tell a first heartbeat that never arrived from a gap during control. */
typedef struct {
    uint32_t arm_ms;         /* last accepted arm */
    uint32_t first_renew_ms; /* first renewal that extended this lease */
    uint32_t last_renew_ms;  /* latest renewal that extended this lease */
    uint32_t renews;         /* renewals that extended this lease */
    uint32_t max_gap_ms;     /* longest arm/renew to renew interval that still extended it */
    uint32_t trip_ms;        /* trip seen by the owner check or a renewal/arm/stop command */
    uint32_t trip_reason;    /* MOTOR_GUARD_REASON_* of the trip ending this lease */
    uint32_t late_renew_ms;  /* first renewal that arrived after a timeout trip */
} motor_guard_timing_t;

typedef struct {
    motor_guard_slot_t slot[MOTOR_GUARD_SLOTS];
    motor_guard_timing_t timing;
    int64_t deadline_ms;
    uint8_t reason;       /* last trip reason */
    uint8_t sent, failed; /* stop-frame results of the current trip */
    bool report;          /* a trip status event is waiting to be published */
    bool done;            /* a completion event is waiting to be published */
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
/* Stop frames waiting for TX, or in flight awaiting their CAN result. */
bool motor_guard_busy(const motor_guard_t *g);
/* Stop frames waiting for TX on a channel whose bit is set (bit0 CAN1). */
bool motor_guard_pending_ready(const motor_guard_t *g, unsigned ready_mask);
/* Moves every armed slot to pending stop frames; returns true if any. */
bool motor_guard_trip(motor_guard_t *g, uint8_t reason);
/* Trips on lease expiry or lost link. Call every owner iteration, also
 * while a CAN TX is outstanding. */
void motor_guard_check(motor_guard_t *g, int64_t now_ms, bool connected);
/* Pops the next pending stop frame on a ready channel and marks it in flight. */
bool motor_guard_take(motor_guard_t *g, unsigned ready_mask, motor_guard_frame_t *frame);
/* Final CAN result of a taken frame; a failure is retried up to
 * MOTOR_GUARD_ATTEMPTS attempts in total. */
void motor_guard_result(motor_guard_t *g, const motor_guard_frame_t *frame, bool success);
/* True once after any trip: the owner discards queued CAN commands so a
 * setpoint queued before the trip cannot follow the stop frame. */
bool motor_guard_take_flush(motor_guard_t *g);
/* Fills the next asynchronous event (token 0): trip, then completion.
 * A trip event (status 1) carries the lease's heartbeat summary: u16@12 ms
 * from the arm to the first renewal (0xFFFF none), u16@14 renewals. */
bool motor_guard_report(motor_guard_t *g, uint8_t reply[20]);
