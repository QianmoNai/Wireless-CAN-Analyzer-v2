#include "connection_approval.h"
#include "board_status_led.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"

static portMUX_TYPE approval_lock = portMUX_INITIALIZER_UNLOCKED;
static uint32_t last_request;

static struct {
    uint32_t request;
    int64_t deadline_us;
    enum connection_approval_status status;
} approval;

static void clear_approval(void)
{
    if (approval.status == CONNECTION_APPROVAL_WAITING)
        board_status_led_pairing_confirmation(false);
    approval.request = 0;
    approval.status = CONNECTION_APPROVAL_NONE;
}

static void expire_approval(int64_t now)
{
    if (approval.request && now >= approval.deadline_us)
        clear_approval();
}

uint32_t connection_approval_begin(void)
{
    uint32_t request = 0;
    portENTER_CRITICAL(&approval_lock);
    int64_t now = esp_timer_get_time();
    expire_approval(now);
    if (!approval.request && last_request != UINT32_MAX) {
        request = ++last_request;
        approval.request = request;
        approval.status = CONNECTION_APPROVAL_WAITING;
        approval.deadline_us = now + 60 * 1000000LL;
        board_status_led_pairing_confirmation(true);
    }
    portEXIT_CRITICAL(&approval_lock);
    return request;
}

enum connection_approval_status connection_approval_status(uint32_t request)
{
    portENTER_CRITICAL(&approval_lock);
    expire_approval(esp_timer_get_time());
    enum connection_approval_status status = approval.request == request
        ? approval.status : CONNECTION_APPROVAL_NONE;
    portEXIT_CRITICAL(&approval_lock);
    return status;
}

void connection_approval_cancel(uint32_t request)
{
    portENTER_CRITICAL(&approval_lock);
    if (request && approval.request == request)
        clear_approval();
    portEXIT_CRITICAL(&approval_lock);
}

uint32_t connection_approval_pending(void)
{
    portENTER_CRITICAL(&approval_lock);
    expire_approval(esp_timer_get_time());
    uint32_t request = approval.status == CONNECTION_APPROVAL_WAITING ? approval.request : 0;
    portEXIT_CRITICAL(&approval_lock);
    return request;
}

bool connection_approval_accept(uint32_t request)
{
    portENTER_CRITICAL(&approval_lock);
    expire_approval(esp_timer_get_time());
    bool accepted = request && approval.request == request &&
        approval.status == CONNECTION_APPROVAL_WAITING;
    if (accepted) {
        approval.status = CONNECTION_APPROVAL_ACCEPTED;
        board_status_led_pairing_confirmation(false);
    }
    portEXIT_CRITICAL(&approval_lock);
    return accepted;
}
