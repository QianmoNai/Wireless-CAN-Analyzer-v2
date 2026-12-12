#include "sdkconfig.h"
#include <inttypes.h>
#include <stdatomic.h>
#include <string.h>
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_twai.h"
#include "esp_twai_onchip.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "ble_bridge.h"
#include "feedback_poll.h"
#include "can_load.h"
#include "can_rates.h"
#if CONFIG_CAN_LOCAL_PANEL
#include "board_ui.h"
#endif
#include "device_settings.h"
#include "board_status_led.h"
#include "board_keys.h"
#include "board_can.h"
#if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C5
#include "firmware_ota.h"
#include "hal/twaifd_ll.h"
#endif
#include "uart_bridge.h"
#include "dual_link.h"
#include "dual_can_retry.h"
#include "network_link.h"
#include "can_monitor.h"
#include "device_info.h"
#include "esp_app_desc.h"
_Static_assert((unsigned)DUAL_CAN_RETRY_ARB==(unsigned)POLL_ERR_ARB,
               "Dual retry requires the CAN owner's pure arbitration bit");
static void publish_local_and_ble(const bridge_packet_t *packet)
{
#if CONFIG_CAN_LOCAL_PANEL
    board_ui_observe(packet);
#endif
    ble_bridge_publish(packet);
}
static TaskHandle_t owner_task;
static void poll_wake(void *arg) { xTaskNotifyGive(owner_task); }

#include "board_pins.h"
#define CAN_TX_GPIO BOARD_CAN_TX
#define CAN_RX_GPIO BOARD_CAN_RX
#if CONFIG_IDF_TARGET_ESP32C5
#define CAN_NODE_COUNT 2
#else
#define CAN_NODE_COUNT 1
#endif
#if CONFIG_IDF_TARGET_ESP32C5
#define CAN_CLOCK_SOURCE TWAI_CLK_SRC_PLL_F80M
#else
#define CAN_CLOCK_SOURCE TWAI_CLK_SRC_APB
#endif
#define CAN_BITRATE 1000000
#define CAN_TX_ID 0x123
static const char *TAG = "can_demo";
static QueueHandle_t rx_queue, tx_done_queue, command_queue, query_command_queue;
static atomic_uint rx_count, rx_dropped;
void can_monitor_drop_counters(uint32_t counters[3])
{
    counters[0] = ble_bridge_dropped();
    counters[1] = atomic_load(&rx_dropped);
    counters[2] = dual_link_dropped();
}
static can_load_t bus_load;
static can_port_rx_load_t port_rx_load[CAN_NODE_COUNT];
static unsigned can_fd_len(uint16_t dlc){return dlc<=8?dlc:dlc<=12?(dlc-8)*4+8:dlc==13?32:dlc==14?48:64;}
static _Atomic uint32_t inflight_frame_bits;
static uint32_t tx_count, tx_failed, tx_arbitration;
// Type 3 byte2 marker: queued frame cancelled before it reached the bus.
#define TX_CANCELLED_FLAGS 0xC0
// Only pure arbitration loss is excluded. Mixed/unknown errors remain failures.
static void count_tx(bool success, uint8_t errors)
{
    if(success)tx_count++;
    else if(errors==POLL_ERR_ARB)tx_arbitration++;
    else tx_failed++;
}
static atomic_uint active_tx_errors;
static atomic_bool tx_inflight;
static uint8_t fd_data[64], fd_count, fd_index, fd_len, fd_dlc, fd_flags, fd_channel;
static uint32_t fd_id, fd_token;
static bool fd_tx_active;

// The CAN owner consumes fragments in order. fd_count is nonzero only while
// assembling. The completed metadata and buffer stay valid through TX done.
static bool fd_accept_fragment(const bridge_packet_t *packet)
{
    const uint8_t *p = packet->bytes;
    unsigned index = p[8], count = p[9], length = p[10];
    if (index == 0) {
        fd_count = 0;
        if (p[3] > 15 || length != can_fd_len(p[3]) ||
            count != (length ? (length + 3) / 4 : 1) ||
            p[11] != 1 + ((p[2] >> 5) & 1) || !(p[2] & 4) ||
            (p[2] & 0xc0) || ((p[2] & 2) && length))
            return false;
        fd_index = 0;
        fd_count = count;
        fd_len = length;
        fd_dlc = p[3];
        fd_flags = p[2];
        fd_channel = p[11];
        fd_id = wire_u32(p + 4);
        fd_token = wire_u32(p + 16);
    }
    if (!fd_count || index != fd_index || count != fd_count || length != fd_len ||
        p[2] != fd_flags || p[3] != fd_dlc || p[11] != fd_channel ||
        wire_u32(p + 4) != fd_id || wire_u32(p + 16) != fd_token)
        return false;
    unsigned offset = index * 4;
    unsigned remaining = length - offset;
    memcpy(fd_data + offset, p + 12, remaining < 4 ? remaining : 4);
    if (++fd_index != fd_count)
        return false;
    fd_count = 0;
    return true;
}

typedef struct { bool success; uint8_t errors; } tx_result_t;
static bool on_error(twai_node_handle_t node, const twai_error_event_data_t *event, void *ctx)
{
#if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C5
    // Nodes are allocated in controller order; ctx is the one-based CAN port.
    // IDF 6.0.2 clears INT_STAT before this callback. While DOR remains set
    // the peripheral immediately raises DOI again and can starve the RTOS.
    twaifd_dev_t *hw = TWAIFD_LL_GET_HW((uintptr_t)ctx - 1);
    if (hw->status.val & TWAIFD_DOR) {
        twaifd_ll_set_operate_cmd(hw, TWAIFD_LL_HW_CMD_CLR_OVERRUN);
        twaifd_ll_clr_intr_status(hw, TWAIFD_LL_INTR_DATA_OVERRUN);
    }
#endif
    if(atomic_load(&tx_inflight)) {
        uint8_t flags=(event->err_flags.arb_lost?POLL_ERR_ARB:0)
            |(event->err_flags.ack_err?POLL_ERR_ACK:0)|(event->err_flags.bit_err?POLL_ERR_BIT:0)
            |(event->err_flags.form_err?POLL_ERR_FORM:0)|(event->err_flags.stuff_err?POLL_ERR_STUFF:0);
        atomic_fetch_or(&active_tx_errors,flags);
    }
    return false;
}
typedef struct { uint32_t timestamp; uint8_t channel; twai_frame_header_t header; uint8_t data[64]; } rx_message_t;

static bool on_rx(twai_node_handle_t node, const twai_rx_done_event_data_t *event, void *ctx)
{
    rx_message_t message = {0};
    twai_frame_t frame = {.buffer = message.data, .buffer_len = sizeof(message.data)};
    BaseType_t wake = pdFALSE;
    frame.buffer_len = sizeof(message.data);
    if (twai_node_receive_from_isr(node, &frame) == ESP_OK) {
        board_status_led_activity((unsigned)(uintptr_t)ctx-1);
        unsigned port = (unsigned)(uintptr_t)ctx;
        if (port && port <= CAN_NODE_COUNT)
            can_port_rx_record(&port_rx_load[port-1], frame.header.fdf, frame.header.ide, frame.header.rtr, frame.header.dlc);
        if(uart_bridge_selected())return false;
        atomic_fetch_add(&rx_count, 1);
        can_load_rx(&bus_load, frame.header.ide, frame.header.rtr, frame.header.dlc);
        message.header = frame.header;message.timestamp=(uint32_t)(esp_timer_get_time()/1000);
        message.channel=(uint8_t)(uintptr_t)ctx;
        if (xQueueSendFromISR(rx_queue, &message, &wake) != pdTRUE)
            atomic_fetch_add(&rx_dropped, 1);
    }
    return wake == pdTRUE;
}
static bool on_tx(twai_node_handle_t node, const twai_tx_done_event_data_t *event, void *ctx)
{
    BaseType_t wake = pdFALSE;
    if(event->is_tx_success)board_status_led_activity((unsigned)(uintptr_t)ctx-1);
    else board_status_led_alert();
    // All TX origins (including firmware-side queries) share this completion.
    // Consume the in-flight estimate exactly once, even if completion is late.
    can_load_tx_result(&bus_load, atomic_exchange(&inflight_frame_bits, 0), event->is_tx_success);
    atomic_store(&tx_inflight,false);
    tx_result_t result={.success=event->is_tx_success,.errors=atomic_exchange(&active_tx_errors,0)};
    xQueueSendFromISR(tx_done_queue, &result, &wake);
    if(owner_task) vTaskNotifyGiveFromISR(owner_task, &wake);
    return wake == pdTRUE;
}
enum { RX_BUSY_US = 10000 };
static void rx_task(void *arg)
{
    rx_message_t message;
    int64_t busy_us = 0;
    for (;;) {
        int64_t started = esp_timer_get_time();
        if (xQueueReceive(rx_queue, &message, 0) != pdTRUE) {
            busy_us = 0;
            if (xQueueReceive(rx_queue, &message, portMAX_DELAY) != pdTRUE) continue;
            started = esp_timer_get_time();
        }
        if (!uart_bridge_selected()) {
            unsigned len = message.header.rtr ? 0 : (message.header.fdf ? can_fd_len(message.header.dlc) : message.header.dlc);
            if (len > 64) len = 64;
            if(message.header.fdf){
                unsigned count=(len+3)/4;if(!count)count=1;
                for(unsigned i=0;i<count;i++){
                    bridge_packet_t packet={.bytes={1,0x1d}};
                    packet.bytes[2]=(message.header.ide?1:0)|(message.header.rtr?2:0)|4|((message.channel-1)<<5);
#if CONFIG_IDF_TARGET_ESP32C5
                    packet.bytes[2]|=(message.header.brs?8:0)|(message.header.esi?16:0);
#endif
                    packet.bytes[3]=message.header.dlc;wire_put_u32(packet.bytes+4,message.header.id);
                    packet.bytes[8]=i;packet.bytes[9]=count;packet.bytes[10]=len;packet.bytes[11]=message.channel;
                    memcpy(packet.bytes+12,message.data+i*4,(len>i*4?((len-i*4)>4?4:len-i*4):0));wire_put_u32(packet.bytes+16,message.timestamp);
                    if(network_dual_mode()) dual_link_can_rx(packet.bytes);
                    publish_local_and_ble(&packet);
                }
            }else{
                bridge_packet_t packet={.bytes={1,1}};
                packet.bytes[2]=(message.header.ide?1:0)|(message.header.rtr?2:0)|((message.channel-1)<<5);packet.bytes[3]=message.header.dlc;wire_put_u32(packet.bytes+4,message.header.id);
                memcpy(packet.bytes+8,message.data,message.header.rtr?0:message.header.dlc);wire_put_u32(packet.bytes+16,message.timestamp);
                if(network_dual_mode()) dual_link_can_rx(packet.bytes);
                publish_local_and_ble(&packet);
            }
        }
        busy_us += esp_timer_get_time() - started;
        if (busy_us >= RX_BUSY_US) {
            // A continuously replenished RX queue must leave CPU time for
            // transport notifications, UART reconfiguration and the idle task.
            // Finish every FD frame's fragments before yielding.
            vTaskDelay(1);
            busy_us = 0;
        }
    }
}
static void report_tx(const bridge_packet_t *command, bool success, uint8_t errors, bool log_frame)
{
    if(fd_tx_active && (command->bytes[2] & 4)){
        unsigned count=(fd_len+3)/4;if(!count)count=1;
        for(unsigned i=0;i<count;i++){
            bridge_packet_t event={.bytes={1,0x1d}};event.bytes[2]=fd_flags|0x80|(success?0:0x40);event.bytes[3]=fd_dlc;wire_put_u32(event.bytes+4,fd_id);
            event.bytes[8]=i;event.bytes[9]=count;event.bytes[10]=fd_len;event.bytes[11]=fd_channel;memcpy(event.bytes+12,fd_data+i*4,(fd_len>i*4?((fd_len-i*4)>4?4:fd_len-i*4):0));wire_put_u32(event.bytes+16,fd_token);publish_local_and_ble(&event);
        }
        count_tx(success,errors);
        /* A completion is terminal for the reassembled FD command.  Clear
         * this before the next owner-loop iteration so a direct completion
         * (and the host test harness) cannot accidentally classify a later
         * classic result as FD. */
        fd_tx_active=false;
        return;
    }
    /* Retries reuse the command. Format a separate completion so error bits
     * can never become channel, FD, BRS or ESI bits on a later transmit. */
    bridge_packet_t completion = *command;
    bridge_packet_t *packet = &completion;
    packet->bytes[1] = success ? 2 : 3;
    count_tx(success,errors);
    /* Type 3 dedicates bits 2..7 to the error reason. The host can
     * correlate the requested channel using the command sequence number. */
    packet->bytes[2] &= success ? 0x23 : 0x03;
    if(!success){
        if(errors==POLL_ERR_ARB)packet->bytes[2]|=0x80; // contention only; hidden by monitor UI
        else packet->bytes[2]|=(errors&(POLL_ERR_ACK|POLL_ERR_BIT|POLL_ERR_FORM|POLL_ERR_STUFF|POLL_ERR_DRIVER))<<1;
        // Unknown/unavailable errors leave reason bits clear. No bus-off
        // reason is inferred: this completion's ISR does not provide one.
    }
    publish_local_and_ble(packet);
    // Firmware queries have no request token and can run at 1 kHz. Publish
    // their real result without adding a per-frame UART logging bottleneck.
    if(log_frame)
        ESP_LOGI(TAG, "TX %s ID=0x%" PRIX32 " request=%" PRIu32,
                 success ? "OK" : "FAILED", wire_u32(packet->bytes + 4), wire_u32(packet->bytes + 16));
}
/* A classic frame still queued when a motor-guard trip or the switch to
 * UART flushed the command queue never reached the bus. Its completion is
 * type 3 with byte2 bits 6 and 7 both set (TX_CANCELLED_FLAGS), a pattern no
 * real failure produces: pure arbitration sets bit 7 alone and communication
 * errors never set bit 7. It is not a TX attempt, so no counter changes. */
static void report_tx_cancelled(const bridge_packet_t *command)
{
    bridge_packet_t completion = *command;
    completion.bytes[1] = 3;
    completion.bytes[2] = (uint8_t)((command->bytes[2] & 0x03) | TX_CANCELLED_FLAGS);
    publish_local_and_ble(&completion);
}
static void publish_config(uint32_t bitrate, uint8_t result, uint32_t token)
{
    bridge_packet_t features={.bytes={1,15,1,0}}; // protocol extensions: IMU family 2
    ble_bridge_publish(&features);
    bridge_packet_t packet = {.bytes = {1, 5, result, 255}}; // capabilities: bitrate + bounded motor pulse + persistent BLE name
    wire_put_u32(packet.bytes + 4, bitrate);
    wire_put_u32(packet.bytes + 12, 1000); // maximum adjustable detail sampling Hz
    wire_put_u32(packet.bytes + 8, tx_arbitration); // internal diagnostic count, not displayed in App
    wire_put_u32(packet.bytes + 16, token);
    publish_local_and_ble(&packet);
}
static void publish_pulse(uint8_t stage, const bridge_packet_t *command, uint32_t sent, uint32_t failed)
{
    bridge_packet_t packet = {.bytes = {1, 6, stage, 0}};
    wire_put_u32(packet.bytes + 4, wire_u32(command->bytes + 4));
    wire_put_u32(packet.bytes + 8, sent);
    wire_put_u32(packet.bytes + 12, failed);
    wire_put_u32(packet.bytes + 16, wire_u32(command->bytes + 16));
    ble_bridge_publish(&packet);
}
static esp_err_t set_bitrate(twai_node_handle_t node, uint32_t rate)
{
    // Explicit 80 MHz source: C5 PLL_F80M; ESP32/S3 APB.
    // 20 time quanta => sample point 80% for every supported bitrate.
    twai_timing_advanced_config_t timing = {
        .brp = 80000000 / (rate * 20), .tseg_1 = 15, .tseg_2 = 4, .sjw = 3,
    };
    esp_err_t err = twai_node_disable(node);
    if (err != ESP_OK) return err; // refuse changing a bus-off/recovering node
    err = twai_node_reconfig_timing(node, &timing, NULL);
    esp_err_t enabled = twai_node_enable(node);
    return err == ESP_OK ? enabled : err;
}
void app_main(void)
{
#if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C5
    firmware_ota_watch_boot();
#endif
    ESP_ERROR_CHECK(board_can_prepare());
    board_status_led_init();
    owner_task=xTaskGetCurrentTaskHandle();
    dual_link_set_owner(owner_task);
    esp_timer_handle_t poll_timer;
    esp_timer_create_args_t timer_args={.callback=poll_wake,.name="dm_poll",.skip_unhandled_events=true};
    ESP_ERROR_CHECK(esp_timer_create(&timer_args,&poll_timer));
    bool timer_running=false;
    feedback_poll_t polls={0};uint32_t active_query=0;int64_t last_poll_report=esp_timer_get_time();
    rx_queue = xQueueCreate(32, sizeof(rx_message_t));
    tx_done_queue = xQueueCreate(1, sizeof(tx_result_t));
    command_queue = xQueueCreate(16, sizeof(bridge_packet_t));
    query_command_queue = xQueueCreate(16, sizeof(bridge_packet_t));
    ESP_ERROR_CHECK(rx_queue && tx_done_queue && command_queue && query_command_queue ? ESP_OK : ESP_ERR_NO_MEM);
    ble_bridge_init(command_queue, query_command_queue);
    uart_bridge_init();
    device_settings_init();
    board_keys_init();
    twai_node_handle_t nodes[CAN_NODE_COUNT];
    twai_onchip_node_config_t config = {
        .io_cfg = {.tx =
#if CONFIG_IDF_TARGET_ESP32C5
                   BOARD_CAN1_TX, .rx = BOARD_CAN1_RX,
#else
                   CAN_TX_GPIO, .rx = CAN_RX_GPIO,
#endif
                   .quanta_clk_out = GPIO_NUM_NC, .bus_off_indicator = GPIO_NUM_NC},
        .clk_src = CAN_CLOCK_SOURCE,
        // Use hardware single-shot on all targets; poll_result bounds retries in software.
        .bit_timing.bitrate = CAN_BITRATE,
#if CONFIG_IDF_TARGET_ESP32C5
        .data_timing = {.bitrate = 2000000, .sp_permill = 750, .ssp_permill = 800},
#endif
        .fail_retry_cnt = 0, .tx_queue_depth = 1,
    };
    ESP_ERROR_CHECK(twai_new_node_onchip(&config, &nodes[0]));
#if CONFIG_IDF_TARGET_ESP32C5
    config.io_cfg.tx=BOARD_CAN2_TX;config.io_cfg.rx=BOARD_CAN2_RX;
    ESP_ERROR_CHECK(twai_new_node_onchip(&config, &nodes[1]));
#endif
    twai_event_callbacks_t callbacks = {.on_rx_done = on_rx, .on_tx_done = on_tx, .on_error = on_error};
    for(unsigned i=0;i<CAN_NODE_COUNT;i++)ESP_ERROR_CHECK(twai_node_register_event_callbacks(nodes[i], &callbacks, (void *)(uintptr_t)(i+1)));
    ESP_ERROR_CHECK(xTaskCreate(rx_task, "can_rx", 4096, NULL, 5, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    int64_t load_start = esp_timer_get_time();
    can_load_reset(&bus_load, CAN_BITRATE, load_start);
    for (unsigned i=0; i<CAN_NODE_COUNT; ++i)
        can_port_rx_reset(&port_rx_load[i], CAN_BITRATE, load_start);
    for(unsigned i=0;i<CAN_NODE_COUNT;i++)ESP_ERROR_CHECK(twai_node_enable(nodes[i]));
#if CONFIG_CAN_LOCAL_PANEL
    board_ui_start();
#endif
#if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C5
    firmware_ota_can_ready();
#endif
    // app_main starts at priority 1. CAN completion/query work must run ahead
    // of TLS (3), notification delivery (4) and RX forwarding (5); the owner
    // blocks between events, and never waits for transport/render completion.
    vTaskPrioritySet(owner_task,6);
    ESP_LOGI(TAG, "CAN analyzer: TX=GPIO%d RX=GPIO%d bitrate=%d", CAN_TX_GPIO, CAN_RX_GPIO, CAN_BITRATE);

    static bridge_packet_t active, pulse_command;
    static twai_frame_t frame;
    uint32_t counter = 0, bitrate = CAN_BITRATE, pulse_sent = 0, pulse_failed = 0;
    dual_can_retry_t dual_retry={0};
    bool pending = false, demo = false, active_dual = false;
    bool port_recovering[CAN_NODE_COUNT] = {false};
    bool pulse = false, final_frame = false;
    bool active_guard = false;
    motor_guard_frame_t guard_frame;
    uint8_t ending = 0;
    can_rates_t rates;
    can_rates_reset(&rates,atomic_load(&rx_count),tx_count,bitrate,esp_timer_get_time());
    int64_t next_demo = 0, next_status = 0, pulse_deadline = 0, next_pulse = 0;
    for (;;) {
        int64_t now = esp_timer_get_time() / 1000;
        tx_result_t result;
        if (pending && xQueueReceive(tx_done_queue, &result, 0) == pdTRUE) {
            bool success=result.success;
            pending = false;
            if(active_dual && !dual_can_retry_result(&dual_retry,success,result.errors,(uint32_t)(esp_timer_get_time()/1000),dual_link_connected(),dual_link_generation()) && !success)
                dual_link_can_tx_failed();
            report_tx(&active, success,result.errors,active_query==0&&!active_dual);
            if(active_query){poll_result(&polls,active_query,success,result.errors,esp_timer_get_time());active_query=0;}
            if(active_guard){ble_bridge_guard_result(&guard_frame,success);active_guard=false;}
            else if (pulse) {
                if (success) pulse_sent++; else pulse_failed++;
                if (final_frame) {
                    publish_pulse(success ? ending : 5, &pulse_command, pulse_sent, pulse_failed);
                    pulse = false;
                    ble_bridge_set_motor_busy(false);
                } else if (!success) ending = 4;
            }
        }
        unsigned bus_state = TWAI_ERROR_ACTIVE;
        for (unsigned i = 0; i < CAN_NODE_COUNT; ++i) {
            twai_node_status_t status;
            ESP_ERROR_CHECK(twai_node_get_info(nodes[i], &status, NULL));
            if (status.state > bus_state) bus_state = status.state;
            bool off = status.state == TWAI_ERROR_BUS_OFF;
            if (off && !port_recovering[i]) {
                ESP_LOGW(TAG, "CAN%u bus-off: starting recovery", i + 1);
                ESP_ERROR_CHECK(twai_node_recover(nodes[i]));
            } else if (!off && port_recovering[i]) {
                ESP_LOGI(TAG, "CAN%u recovered", i + 1);
            }
            port_recovering[i] = off;
        }
        // Port state is refreshed in UART mode too, so motor-guard stop frames
        // are scheduled per channel: a recovering port holds only its own.
        unsigned guard_ready=0;
        // Single-port boards map a CAN2 request onto CAN1, like command 0x10.
        for(unsigned i=0;i<2;i++)if(!port_recovering[i<CAN_NODE_COUNT?i:0])guard_ready|=1u<<i;
        if(uart_bridge_selected())ble_bridge_guard_trip(MOTOR_GUARD_REASON_UART);
        // Lease expiry and link loss are checked every iteration, independent
        // of an outstanding CAN TX completion.
        bool guard_flush=false;
        ble_bridge_guard_poll(now,ble_bridge_connected()&&!uart_bridge_selected(),&guard_flush);
        if(guard_flush){
            // A setpoint queued before the trip must not follow the stop frame.
            bridge_packet_t discarded;fd_count=0;
            while(xQueueReceive(command_queue,&discarded,0)==pdTRUE){
                if(discarded.bytes[1]==0x12)publish_config(bitrate,1,wire_u32(discarded.bytes+16));
                else if(discarded.bytes[1]==0x10)report_tx_cancelled(&discarded);
            }
            if(pulse)ending=3;
        }
        // Switching the data lane to UART first sends the stop frames that
        // can go out on a healthy port.
        if(uart_bridge_selected() && !ble_bridge_guard_pending_ready(guard_ready)) {
            fd_count = 0;
            if(now>=next_status){
                bridge_packet_t identity;
                device_info_packet(&identity,esp_app_get_description()->version);
                ble_bridge_publish(&identity);next_status=now+1000;
            }
            if(dual_retry.waiting){dual_retry.waiting=false;dual_link_can_tx_failed();}
            poll_clear(&polls,1);demo=false;
            if(pulse){publish_pulse(3,&pulse_command,pulse_sent,pulse_failed);pulse=false;}
            ble_bridge_set_motor_busy(false);
            bridge_packet_t discarded;
            while(xQueueReceive(query_command_queue,&discarded,0)==pdTRUE)poll_cancel_command(&discarded);
            while(xQueueReceive(command_queue,&discarded,0)==pdTRUE){
                if(discarded.bytes[1]==0x12)publish_config(bitrate,1,wire_u32(discarded.bytes+16));
                else if(discarded.bytes[1]==0x10)report_tx_cancelled(&discarded);
            }
            if(timer_running){ESP_ERROR_CHECK(esp_timer_stop(poll_timer));timer_running=false;}
            uart_bridge_stats_t serial;uart_bridge_stats(&serial);
            board_status_led_update(network_dual_mode()?dual_link_connected():ble_bridge_connected(),serial.rx,serial.tx,now);
            ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(10));continue;
        }
        if(!ble_bridge_connected())poll_clear(&polls,1);
        poll_expire(&polls,esp_timer_get_time());
        unsigned stop_reason=ble_bridge_take_stop();
        if (stop_reason) {
            fd_count = 0;
            poll_clear(&polls,1);
            // Session reset already clears old queues synchronously before
            // HELLO/reconnect succeeds. A delayed owner must preserve commands
            // admitted by that new session. Explicit stop still cancels work.
            if (stop_reason & BLE_STOP_EXPLICIT) {
                xQueueReset(command_queue);
                bridge_packet_t cancelled;
                for(unsigned i=0;i<16&&xQueueReceive(query_command_queue,&cancelled,0)==pdTRUE;i++)
                    poll_cancel_command(&cancelled);
            }
            demo = false;
            // Session resets trip the guard synchronously in ble_bridge; a late
            // owner must not trip a guard the new session already armed.
            if (stop_reason & BLE_STOP_EXPLICIT) ble_bridge_guard_trip(MOTOR_GUARD_REASON_STOP);
            if (pulse) ending = 3;
            else ble_bridge_set_motor_busy(false);
        }
        /* Built-in polls, pulses and demos use CAN1. */
        bool recovering = port_recovering[0];
        if (recovering) {
            poll_bus_off(&polls);
            if (pulse) ending = 4;
        }
        // Query configuration is management, not a CAN frame. Handle it even
        // while hardware TX waits for an idle bus, preserving active/frame.
        bridge_packet_t query_command;
        for(unsigned i=0;i<16&&xQueueReceive(query_command_queue,&query_command,0)==pdTRUE;i++) {
            if(!ble_bridge_connected()) poll_cancel_command(&query_command);
            else poll_command_available(&polls,&query_command,bitrate,esp_timer_get_time(),!recovering);
        }
        if (pulse) {
            if (!ble_bridge_connected()) ending = 3;
            else if (!ending && now >= pulse_deadline) ending = 2;
        }
        if (!pending) {
            bridge_packet_t command;
            bool have_frame = false;active_dual=false;fd_tx_active=false;active_guard=false;
            bool waiting_dual_retry=dual_retry.waiting;
            bool retry_dual=dual_can_retry_take(&dual_retry,(uint32_t)now,!recovering&&!pulse&&network_dual_mode()&&dual_link_connected(),dual_link_generation());
            if(waiting_dual_retry&&!retry_dual)dual_link_can_tx_failed();
            bool guard_tx=ble_bridge_guard_take(guard_ready,&guard_frame);
            if(guard_tx) {
                // Motor-guard stop frames outrank every other transmission.
                if(retry_dual){dual_retry.waiting=false;dual_link_can_tx_failed();}
                active=(bridge_packet_t){.bytes={1,0x10,(uint8_t)(guard_frame.channel<<5),8}};
                wire_put_u32(active.bytes+4,guard_frame.id);
                memcpy(active.bytes+8,guard_frame.data,8);
                active_guard=true;have_frame=true;
            } else if(retry_dual) {
                active_dual=true;have_frame=true;
            } else if (pulse && (ending || now >= next_pulse)) {
                active = pulse_command;
                active.bytes[1] = 0x10;
                active.bytes[2] = 0; // standard data frames only
                wire_put_u32(active.bytes + 16, 0); // pulse completion uses event 6, not individual frame tokens
                final_frame = ending != 0;
                if (final_frame) {
                    active.bytes[3] = 8;
                    memset(active.bytes + 8, pulse_command.bytes[2] == 0x40 ? 0 : 0xff, 8);
                    if (pulse_command.bytes[2] == 0x80) active.bytes[15] = 0xfd;
                }
                next_pulse = now + 10;
                have_frame = true;
            } else if (!pulse && !recovering && network_dual_mode() && dual_link_can_take_timed(active.bytes,&dual_retry.created,&dual_retry.generation)) {
                dual_can_retry_begin(&dual_retry,dual_retry.created,dual_retry.generation);
                active_dual=true;have_frame=true;
            } else if (!pulse && xQueueReceive(command_queue, &command, 0) == pdTRUE) {
                if (command.bytes[1] == 0x11) {
                    demo = command.bytes[2] != 0;
                    next_status = 0;
                } else if (command.bytes[1] == 0x12) {
                    poll_clear(&polls,1);
                    uint32_t requested = wire_u32(command.bytes + 4);
                    demo = false;
                    unsigned requested_channel = ((command.bytes[2] >> 5) & 1u);
                    unsigned port_index = requested_channel < CAN_NODE_COUNT ? requested_channel : 0;
                    esp_err_t err = port_recovering[port_index] ? ESP_ERR_INVALID_STATE : set_bitrate(nodes[port_index], requested);
                    if (err == ESP_OK) {
                        bitrate = requested;
                        int64_t changed = esp_timer_get_time();
                        can_port_rx_reset(&port_rx_load[port_index], bitrate, changed);
                        can_load_reset(&bus_load, bitrate, changed);
                        can_rates_reset(&rates,atomic_load(&rx_count),tx_count,bitrate,esp_timer_get_time());
                    }
                    publish_config(bitrate, err == ESP_OK ? 0 : 1, wire_u32(command.bytes + 16));
                    ESP_LOGI(TAG, "Bitrate request=%" PRIu32 " result=%s", requested, esp_err_to_name(err));
                    next_status = 0;
                } else if (command.bytes[1] == 0x20) {
                    poll_clear(&polls,1);
                    pulse_command = command;
                    pulse = true;
                    demo = false;
                    final_frame = false;
                    pulse_sent = pulse_failed = 0;
                    ending = 0;
                    pulse_deadline = now + 500;
                    next_pulse = now;
                    publish_pulse(1, &pulse_command, 0, 0);
                } else if(command.bytes[1]==0x1e) {
                    if (fd_accept_fragment(&command)) {
                        active = command;
                        active.bytes[1] = 0x10;
                        fd_tx_active = true;
                        have_frame = true;
                    }
                } else { active = command; have_frame = true; }
            } else if (!pulse && demo && now >= next_demo && !recovering) {
                active = (bridge_packet_t){.bytes = {1, 0x10, 0, 8}};
                wire_put_u32(active.bytes + 4, CAN_TX_ID);
                wire_put_u32(active.bytes + 8, counter++);
                memcpy(active.bytes + 12, (uint8_t[]){0x11, 0x22, 0x33, 0x44}, 4);
                next_demo = now + 1000;
                have_frame = true;
            }
            if(!have_frame&&!pulse&&!recovering&&ble_bridge_connected()) {
                active_query=poll_next(&polls,esp_timer_get_time());
                if(active_query){
                    active=(bridge_packet_t){.bytes={1,0x10,0,4}};
                    wire_put_u32(active.bytes+4,0x7ff);
                    active.bytes[8]=active_query;active.bytes[9]=active_query>>8;active.bytes[10]=0xcc;
                    have_frame=true;
                }
            }
            if(active_dual && !dual_can_retry_live(&dual_retry,(uint32_t)(esp_timer_get_time()/1000),network_dual_mode()&&dual_link_connected(),dual_link_generation())) {
                have_frame=false;dual_retry.waiting=false;dual_link_can_tx_failed();
            }
            if (have_frame) {
                twai_node_handle_t node=nodes[((active.bytes[2]>>5)&1u) < CAN_NODE_COUNT ? ((active.bytes[2]>>5)&1u) : 0];
                frame = (twai_frame_t){
                    .header = {.id = wire_u32(active.bytes + 4), .dlc = active.bytes[3],
                               .ide = !!(active.bytes[2] & 1), .rtr = !!(active.bytes[2] & 2),
                               .fdf = !!(active.bytes[2] & 4)},
                    .buffer = (active.bytes[2]&4) ? fd_data : active.bytes + 8,
                    .buffer_len = (active.bytes[2]&4) ? fd_len : active.bytes[3],
                };
#if CONFIG_IDF_TARGET_ESP32C5
                frame.header.brs=!!(active.bytes[2]&8);frame.header.esi=!!(active.bytes[2]&16);
#endif
                atomic_store(&active_tx_errors,0);
                atomic_store(&inflight_frame_bits,
                             can_load_frame_bits(frame.header.ide, frame.header.rtr, frame.header.dlc));
                atomic_store(&tx_inflight,true);
                esp_err_t err = twai_node_transmit(node, &frame, 0);
                if (err == ESP_OK) pending = true;
                else {
                    if(active_dual){dual_retry.waiting=false;dual_link_can_tx_failed();}
                    atomic_store(&tx_inflight,false);
                    atomic_store(&inflight_frame_bits,0);
                    report_tx(&active, false,POLL_ERR_DRIVER,active_query==0&&!active_dual);
                    if(active_query){poll_result(&polls,active_query,false,POLL_ERR_DRIVER,esp_timer_get_time());active_query=0;}
                    if(active_guard){ble_bridge_guard_result(&guard_frame,false);active_guard=false;}
                    else if (pulse) {
                        pulse_failed++;
                        if (final_frame) {
                            publish_pulse(5, &pulse_command, pulse_sent, pulse_failed);
                            pulse = false;
                            ble_bridge_set_motor_busy(false);
                        } else ending = 4;
                    }
                }
            }
        }
        if (now >= next_status) {
            bridge_packet_t identity;
            device_info_packet(&identity,esp_app_get_description()->version);
            ble_bridge_publish(&identity);
            bridge_packet_t packet = {.bytes = {1, 4, bus_state, demo}};
            wire_put_u32(packet.bytes + 4, atomic_load(&rx_count));
            wire_put_u32(packet.bytes + 8, tx_count);
            wire_put_u32(packet.bytes + 12, tx_failed);
            uint32_t drops[3];can_monitor_drop_counters(drops);
            wire_put_u32(packet.bytes + 16, drops[0] + drops[1] + drops[2]);
            publish_local_and_ble(&packet);
            publish_config(bitrate, 0, 0);
            next_status = now + 1000;
        }
        int64_t report_now=esp_timer_get_time();
        bridge_packet_t load_packet;
        if (can_load_snapshot(&bus_load, &load_packet, report_now)) publish_local_and_ble(&load_packet);
        for (unsigned i=0; i<CAN_NODE_COUNT; ++i) {
            if (can_port_rx_snapshot(&port_rx_load[i], i+1, &load_packet, report_now))
                publish_local_and_ble(&load_packet);
        }
        bridge_packet_t rate_packet;
        if(can_rates_snapshot(&rates,&rate_packet,atomic_load(&rx_count),tx_count,report_now))publish_local_and_ble(&rate_packet);
        if(report_now-last_poll_report>=1000000){poll_report(&polls,report_now-last_poll_report);last_poll_report=report_now;}
        // Reuse hardware-success counters; no LED GPIO work or extra queues in ISR.
        bool indicator_connected = network_dual_mode() ? dual_link_connected() : ble_bridge_connected();
        board_status_led_update(indicator_connected, atomic_load(&rx_count), tx_count,
                                (uint32_t)(report_now / 1000));
        bool need_timer=poll_active(&polls);
        if(need_timer&&!timer_running)ESP_ERROR_CHECK(esp_timer_start_periodic(poll_timer,250));
        if(!need_timer&&timer_running)ESP_ERROR_CHECK(esp_timer_stop(poll_timer));
        timer_running=need_timer;
        ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(10));
    }
}
