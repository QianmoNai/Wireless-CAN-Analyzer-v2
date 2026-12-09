#include "motor_guard.h"
#include <string.h>

static uint32_t guard_get_u32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static void guard_put_u32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }

void motor_guard_init(motor_guard_t *g) { memset(g, 0, sizeof(*g)); }

static uint8_t guard_armed_mask(const motor_guard_t *g)
{
    uint8_t mask = 0;
    for (unsigned i = 0; i < MOTOR_GUARD_SLOTS; i++)
        if (g->slot[i].armed) mask |= 1u << i;
    return mask;
}

static uint8_t guard_busy_count(const motor_guard_t *g)
{
    uint8_t count = 0;
    for (unsigned i = 0; i < MOTOR_GUARD_SLOTS; i++) count += g->slot[i].pending || g->slot[i].inflight;
    return count;
}

static void guard_status(const motor_guard_t *g, uint8_t reply[20], uint8_t result, uint8_t reason, uint32_t token)
{
    memset(reply, 0, 20);
    reply[0] = 1;
    reply[1] = MOTOR_GUARD_EVENT;
    reply[2] = result;
    reply[3] = guard_armed_mask(g);
    reply[4] = reason;
    reply[5] = guard_busy_count(g);
    reply[6] = g->sent;
    reply[7] = g->failed;
    guard_put_u32(reply + 8, MOTOR_GUARD_TIMEOUT_MS);
    guard_put_u32(reply + 16, token);
}

bool motor_guard_armed(const motor_guard_t *g) { return guard_armed_mask(g) != 0; }
bool motor_guard_busy(const motor_guard_t *g) { return guard_busy_count(g) != 0; }

bool motor_guard_pending_ready(const motor_guard_t *g, unsigned ready_mask)
{
    for (unsigned i = 0; i < MOTOR_GUARD_SLOTS; i++)
        if (g->slot[i].pending && (ready_mask & (1u << g->slot[i].channel))) return true;
    return false;
}

bool motor_guard_trip(motor_guard_t *g, uint8_t reason)
{
    if (!motor_guard_armed(g)) return false;
    if (!motor_guard_busy(g)) g->sent = g->failed = 0; /* a new trip, not one still sending */
    for (unsigned i = 0; i < MOTOR_GUARD_SLOTS; i++) {
        motor_guard_slot_t *s = &g->slot[i];
        if (!s->armed) continue;
        s->armed = false;
        s->pending = true;
        s->attempts = 0;
    }
    g->reason = reason;
    g->report = true;
    g->done = false;
    g->flush = true;
    return true;
}

void motor_guard_check(motor_guard_t *g, int64_t now_ms, bool connected)
{
    if (!motor_guard_armed(g)) return;
    if (!connected) motor_guard_trip(g, MOTOR_GUARD_REASON_LINK);
    else if (now_ms >= g->deadline_ms) motor_guard_trip(g, MOTOR_GUARD_REASON_TIMEOUT);
}

bool motor_guard_command(motor_guard_t *g, const uint8_t p[20], int64_t now_ms,
                         bool can_selected, uint8_t reply[20])
{
    if (p[0] != 1 || p[1] != MOTOR_GUARD_COMMAND) return false;
    uint32_t token = guard_get_u32(p + 16);
    uint8_t op = p[2];
    if (op == MOTOR_GUARD_OP_ARM) {
        unsigned index = p[3] & 0x0f, channel = p[3] >> 4;
        uint32_t id = guard_get_u32(p + 4);
        if (index >= MOTOR_GUARD_SLOTS || channel > 1 || !id || id > 0x7ff) return false;
        if (!can_selected) {
            guard_status(g, reply, MOTOR_GUARD_REJECTED, MOTOR_GUARD_REASON_UART, token);
            return true;
        }
        /* An expired lease cannot be extended by arming: trip it first. */
        motor_guard_check(g, now_ms, true);
        motor_guard_slot_t *s = &g->slot[index];
        /* The previous motor keeps its stop frame until it got a final CAN
         * result; the host retries the arm afterwards. */
        if (s->pending || s->inflight) {
            guard_status(g, reply, MOTOR_GUARD_REJECTED, MOTOR_GUARD_REASON_BUSY, token);
            return true;
        }
        s->armed = true;
        s->channel = channel;
        s->id = id;
        s->attempts = 0;
        memcpy(s->data, p + 8, 8);
        g->deadline_ms = now_ms + MOTOR_GUARD_TIMEOUT_MS;
        guard_status(g, reply, MOTOR_GUARD_OK, MOTOR_GUARD_REASON_NONE, token);
        return true;
    }
    if (p[3] || memcmp(p + 4, (uint8_t[12]){0}, 12)) return false;
    if (op == MOTOR_GUARD_OP_RENEW) {
        /* A late renewal finds the lease expired even if the owner has not
         * looked yet: it trips instead of extending. */
        motor_guard_check(g, now_ms, true);
        if (!motor_guard_armed(g)) {
            guard_status(g, reply, MOTOR_GUARD_TRIPPED, g->reason, token);
            return true;
        }
        g->deadline_ms = now_ms + MOTOR_GUARD_TIMEOUT_MS;
        guard_status(g, reply, MOTOR_GUARD_OK, MOTOR_GUARD_REASON_NONE, token);
        return true;
    }
    if (op == MOTOR_GUARD_OP_STOP) {
        motor_guard_trip(g, MOTOR_GUARD_REASON_STOP);
        g->report = false; /* the reply below is the trip report */
        guard_status(g, reply, MOTOR_GUARD_OK, MOTOR_GUARD_REASON_STOP, token);
        return true;
    }
    return false;
}

bool motor_guard_take(motor_guard_t *g, unsigned ready_mask, motor_guard_frame_t *frame)
{
    for (unsigned i = 0; i < MOTOR_GUARD_SLOTS; i++) {
        motor_guard_slot_t *s = &g->slot[i];
        if (!s->pending || !(ready_mask & (1u << s->channel))) continue;
        s->pending = false;
        s->inflight = true;
        frame->slot = i;
        frame->channel = s->channel;
        frame->id = s->id;
        frame->attempts = ++s->attempts;
        memcpy(frame->data, s->data, 8);
        return true;
    }
    return false;
}

void motor_guard_result(motor_guard_t *g, const motor_guard_frame_t *frame, bool success)
{
    motor_guard_slot_t *s = &g->slot[frame->slot];
    if (!s->inflight) return;
    s->inflight = false;
    if (success) {
        if (g->sent < 255) g->sent++;
    } else if (frame->attempts < MOTOR_GUARD_ATTEMPTS) {
        s->pending = true;
    } else if (g->failed < 255) {
        g->failed++;
    }
    if (!motor_guard_busy(g)) g->done = true;
}

bool motor_guard_take_flush(motor_guard_t *g)
{
    bool flush = g->flush;
    g->flush = false;
    return flush;
}

bool motor_guard_report(motor_guard_t *g, uint8_t reply[20])
{
    if (g->report) {
        g->report = false;
        guard_status(g, reply, MOTOR_GUARD_TRIPPED, g->reason, 0);
        return true;
    }
    if (g->done) {
        g->done = false;
        guard_status(g, reply, MOTOR_GUARD_DONE, g->reason, 0);
        return true;
    }
    return false;
}
