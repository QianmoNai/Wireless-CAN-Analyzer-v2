#pragma once

#include <assert.h>
#include <stdbool.h>

typedef struct {
    bool locked;
} portMUX_TYPE;

#define portMUX_INITIALIZER_UNLOCKED { false }

extern unsigned approval_host_test_critical_depth;

static inline void portENTER_CRITICAL(portMUX_TYPE *lock)
{
    assert(!lock->locked);
    lock->locked = true;
    ++approval_host_test_critical_depth;
}

static inline void portEXIT_CRITICAL(portMUX_TYPE *lock)
{
    assert(lock->locked && approval_host_test_critical_depth);
    lock->locked = false;
    --approval_host_test_critical_depth;
}
