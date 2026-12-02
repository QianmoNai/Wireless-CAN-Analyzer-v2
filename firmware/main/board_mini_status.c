#include "board_status_led.h"
#include "board_buzzer.h"
#include "board_pins.h"
#include "network_link.h"
#include "uart_bridge.h"
#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "driver/rmt_encoder.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdatomic.h>

static atomic_uint activity[BOARD_ACTIVITY_COUNT];
static atomic_bool linked, alert_pending, pairing_pending, pairing_confirmation_pending;
static atomic_uint network_state, feedback_pending;
// Stay silent until device_settings_init has restored the saved preference.
static atomic_bool sound_enabled, beep_pending;
static atomic_uint pairing_started, group_display, group_display_at;
static atomic_bool group_searching, group_preview;
void board_status_led_feedback(unsigned code) {atomic_store(&feedback_pending,code);}
void board_status_led_sound(bool enabled) {atomic_store(&sound_enabled,enabled);}
void board_status_led_beep(void) {
    if(atomic_load(&sound_enabled))atomic_store(&beep_pending,true);
}
void board_status_led_activity(unsigned channel) {
    if(channel<BOARD_ACTIVITY_COUNT)atomic_fetch_add_explicit(&activity[channel],1,memory_order_relaxed);
}
void board_status_led_alert(void) {atomic_store(&alert_pending,true);}
void board_status_led_pairing(bool active) {if(active)atomic_store(&pairing_started,esp_timer_get_time()/1000);atomic_store(&pairing_pending,active);}
void board_status_led_pairing_confirmation(bool pending) {atomic_store(&pairing_confirmation_pending,pending);}
// The selected number repeats as fast pulses followed by a one-second pause.
void board_status_led_group(unsigned group, bool preview) {
    atomic_store(&group_display_at,(uint32_t)(esp_timer_get_time()/1000));
    atomic_store(&group_display,group <= 9 ? group : 0);
    atomic_store(&group_preview,preview);
}
void board_status_led_group_link(bool enabled,bool connected) {
    atomic_store(&group_searching,enabled && !connected);
    if(!enabled)atomic_store(&group_display,0);
}
void board_status_led_network(unsigned state) {atomic_store(&network_state,state);}
void board_status_led_update(bool connected,uint32_t rx,uint32_t tx,uint32_t now) {
    (void)rx;(void)tx;(void)now;atomic_store(&linked,connected);
}

#if CONFIG_CAN_STATUS_LED
static const int pins[]={BOARD_LED_CAN1,BOARD_LED_CAN2,BOARD_LED_UART};
static rmt_channel_handle_t rgb;
static rmt_encoder_handle_t encoder;
// Static payload remains alive until RMT completion, including a wait timeout.
static rmt_symbol_word_t symbols[25];
static bool rgb_ready;
static void rgb_init(void) {
    rmt_tx_channel_config_t cfg={.gpio_num=BOARD_WS2812,.clk_src=RMT_CLK_SRC_DEFAULT,
        .resolution_hz=10000000,.mem_block_symbols=48,.trans_queue_depth=1};
    rmt_copy_encoder_config_t copy={};
    if(rmt_new_tx_channel(&cfg,&rgb)!=ESP_OK)return;
    if(rmt_new_copy_encoder(&copy,&encoder)!=ESP_OK){rmt_del_channel(rgb);return;}
    if(rmt_enable(rgb)!=ESP_OK){rmt_del_encoder(encoder);rmt_del_channel(rgb);return;}
    rgb_ready=true;
}
static void rgb_set(uint8_t red,uint8_t green,uint8_t blue) {
    if(!rgb_ready)return;
    uint32_t grb=((uint32_t)green<<16)|((uint32_t)red<<8)|blue;
    for(unsigned i=0;i<24;i++) {
        bool bit=grb&(1u<<(23-i));
        symbols[i]=(rmt_symbol_word_t){.level0=1,.duration0=bit?8:4,.level1=0,.duration1=bit?5:9};
    }
    symbols[24]=(rmt_symbol_word_t){.level0=0,.duration0=1500,.level1=0,.duration1=1500};
    rmt_transmit_config_t config={.loop_count=0};
    if(rmt_transmit(rgb,encoder,symbols,sizeof(symbols),&config)!=ESP_OK ||
       rmt_tx_wait_all_done(rgb,20)!=ESP_OK) {
        // Stop updating on failure: do not overwrite an in-flight RMT buffer.
        rgb_ready=false;
    }
}
#endif
static void status_task(void *arg) {
    (void)arg;
    bool buzzer_ready=board_buzzer_init()==ESP_OK,beeping=false,alarmed=false,pairing_seen=false;
    unsigned previous_network=0;
    uint32_t beep_at=0,alarm_at=0;
#if CONFIG_CAN_STATUS_LED
    uint32_t feedback_at=0;unsigned feedback=0;
    uint32_t confirmation_at=0;
    bool confirmation_seen=false;
#endif
#if CONFIG_CAN_STATUS_LED
    bool enabled[BOARD_ACTIVITY_COUNT]={0};
    for(unsigned i=0;i<BOARD_ACTIVITY_COUNT;i++)
        enabled[i]=gpio_set_level(pins[i],0)==ESP_OK && gpio_set_direction(pins[i],GPIO_MODE_OUTPUT)==ESP_OK;
    bool settings_enabled=gpio_set_level(BOARD_LED_SETTINGS,0)==ESP_OK &&
        gpio_set_direction(BOARD_LED_SETTINGS,GPIO_MODE_OUTPUT)==ESP_OK;
    rgb_init();
    unsigned previous_color=UINT32_MAX;
#endif
    for(;;) {
        uint32_t now=esp_timer_get_time()/1000;
        bool beep=atomic_exchange(&beep_pending,false);
        unsigned cue=atomic_exchange(&feedback_pending,0);
#if CONFIG_CAN_STATUS_LED
        if(cue){feedback=cue;feedback_at=now;}
#endif
        if(atomic_exchange(&alert_pending,false) && (!alarmed || now-alarm_at>=1000)){
            alarmed=true;alarm_at=now;
            beep=true;
        }
        bool pairing=atomic_load(&pairing_pending) && now-atomic_load(&pairing_started)<60000;
        if(pairing&&!pairing_seen){
            pairing_seen=true;
            beep=true;
        }else if(!pairing)pairing_seen=false;
        unsigned wifi_state=atomic_load(&network_state);
        if(wifi_state!=previous_network && wifi_state)beep=true;
        previous_network=wifi_state;
        bool audible=atomic_load(&sound_enabled);
        if((beep || cue) && audible && buzzer_ready && board_buzzer_set(true,0)==ESP_OK){
            beeping=true;beep_at=now;
        }
        if(beeping && (!audible || now-beep_at>=100)){
            board_buzzer_stop();beeping=false;
        }
#if CONFIG_CAN_STATUS_LED
        // The selected data source is shown continuously. UART mode lights LED-U,
        // while CAN mode lights both CAN indicators.
        bool data_uart=uart_bridge_selected();
        for(unsigned i=0;i<BOARD_ACTIVITY_COUNT;i++) {
            bool steady=i==BOARD_ACTIVITY_UART?data_uart:!data_uart;
            if(enabled[i])gpio_set_level(pins[i],steady);
        }
        bool overlay=feedback && now-feedback_at<1200;
        bool settings_on=overlay ? (feedback==BOARD_FEEDBACK_CHANGED ? now-feedback_at<300 : ((now-feedback_at)/150)%2==0) :
            pairing ? (now/250)%2==0 : wifi_state==1 ? (now/500)%2==0 : wifi_state==4 ? (now/125)%2==0 : false;
        unsigned display=atomic_load(&group_display);
        uint32_t elapsed=now-atomic_load(&group_display_at);
        bool previewing=atomic_load(&group_preview);
        if(display && previewing && !(overlay && feedback==BOARD_FEEDBACK_ERROR)) {
            // Each pulse is 200 ms on and 200 ms off. The one-second dark
            // pause makes the count unambiguous before the sequence repeats.
            const uint32_t pulse_ms=200, pause_ms=1000;
            uint32_t active_ms=display*pulse_ms*2;
            uint32_t phase=elapsed%(active_ms+pause_ms);
            settings_on=phase<active_ms && (phase%(pulse_ms*2)<pulse_ms);
        } else if(display && !previewing && !overlay) {
            // A confirmed group stays solid until the numbered link forwards
            // data, then LED-S turns off. Key feedback may still overlay it.
            settings_on=atomic_load(&group_searching);
        }
        if(settings_enabled)gpio_set_level(BOARD_LED_SETTINGS,settings_on);
        // Base color identifies the selected transport. Pairing, setup feedback,
        // Wi-Fi progress, and errors temporarily take precedence below.
        // Transport IDs 0..4: BLE blue, Wi-Fi purple, dual A green, dual B yellow, USB red.
        static const uint8_t transport_colors[]={0,6,1,4,2};
        unsigned mode_color=transport_colors[network_get_mode()];
        // Keep the selected transport's hue stable. Transient states are
        // represented by blinking that same hue, so USB red cannot be
        // confused with a Wi-Fi error.
        unsigned blink_ms=0;
        if(pairing)blink_ms=250;
        else if(network_wifi_mode() && wifi_state==1)blink_ms=500;
        else if(network_wifi_mode() && wifi_state==4)blink_ms=125;
        if(overlay)blink_ms=feedback==BOARD_FEEDBACK_CHANGED?300:150;
        if(alarmed && now-alarm_at<1000)blink_ms=125;
        if(atomic_load(&group_searching) && !overlay)blink_ms=500;
        bool visible=!blink_ms || ((now/blink_ms)&1)==0;
        if(previewing && (mode_color==1 || mode_color==4) &&
           !(overlay && feedback==BOARD_FEEDBACK_ERROR))
            visible=display && settings_on;
        // Start the approval signal on a bright phase and give it priority
        // while the BLE host is waiting for the key chord.
        bool confirming=atomic_load(&pairing_confirmation_pending);
        if(confirming){
            if(!confirmation_seen)confirmation_at=now;
            visible=((now-confirmation_at)/125)%2==0;
        }
        confirmation_seen=confirming;
        unsigned shown=visible?mode_color:UINT32_MAX;
        if(shown!=previous_color){
            if(shown==UINT32_MAX)rgb_set(0,0,0);
            else rgb_set(shown==2||shown==4||shown==6?12:0,
                        shown==1||shown==4?8:0,
                        shown==0||shown==8?8:shown==6?6:0);
            previous_color=shown;
        }
#endif
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
void board_status_led_init(void) {
    // Optional feedback task cannot block or abort CAN/USB/radio initialization.
    (void)xTaskCreate(status_task,"mini_status",3072,NULL,1,NULL);
}
