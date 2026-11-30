// Exercise the production coordinator without a radio, a GPIO, or FreeRTOS.
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "connection_approval.h"

unsigned approval_host_test_critical_depth;
static int64_t now;
static bool indicating;

int64_t esp_timer_get_time(void)
{
    return now;
}

void board_status_led_pairing_confirmation(bool pending)
{
    assert(approval_host_test_critical_depth == 1);
    assert(indicating != pending);
    indicating = pending;
}

static void test_single_owner(void)
{
    assert(!connection_approval_pending());
    assert(connection_approval_status(0) == CONNECTION_APPROVAL_NONE);
    assert(!connection_approval_accept(0));
    uint32_t first = connection_approval_begin();
    assert(first && indicating && connection_approval_pending() == first);
    assert(connection_approval_status(first) == CONNECTION_APPROVAL_WAITING);
    assert(!connection_approval_begin());

    assert(connection_approval_accept(first));
    assert(!indicating && !connection_approval_pending());
    assert(connection_approval_status(first) == CONNECTION_APPROVAL_ACCEPTED);
    assert(!connection_approval_accept(first));
    assert(!connection_approval_begin());
    connection_approval_cancel(first);
    assert(connection_approval_status(first) == CONNECTION_APPROVAL_NONE);

    uint32_t next = connection_approval_begin();
    assert(next && next != first);
    connection_approval_cancel(first);
    assert(!connection_approval_accept(first));
    assert(indicating && connection_approval_pending() == next);
    connection_approval_cancel(next);
    assert(!indicating && !connection_approval_pending());
}

static void test_expiration(void)
{
    const int64_t window_us = 60000000;
    now = 73000;
    uint32_t first = connection_approval_begin();
    assert(first && indicating);
    now += window_us - 1;
    assert(connection_approval_status(first) == CONNECTION_APPROVAL_WAITING);
    ++now;
    assert(!connection_approval_accept(first));
    assert(!indicating && !connection_approval_pending());
    assert(connection_approval_status(first) == CONNECTION_APPROVAL_NONE);

    uint32_t accepted = connection_approval_begin();
    assert(accepted != first);
    now += window_us - 1;
    assert(connection_approval_accept(accepted));
    assert(connection_approval_status(accepted) == CONNECTION_APPROVAL_ACCEPTED);
    ++now;
    assert(connection_approval_status(accepted) == CONNECTION_APPROVAL_NONE);

    uint32_t old = connection_approval_begin();
    now += window_us;
    uint32_t replacement = connection_approval_begin();
    assert(replacement && replacement != old && indicating);
    assert(!connection_approval_accept(old));
    connection_approval_cancel(old);
    assert(connection_approval_pending() == replacement);
    connection_approval_cancel(replacement);
    assert(!indicating);
}

int main(void)
{
    test_single_owner();
    test_expiration();
    assert(!approval_host_test_critical_depth);
    puts("Connection approval: exclusive requests, one-shot acceptance, stale input and expiry PASS");
}
