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
static atomic_bool linked, alert_pending, pairing_pending;
static atomic_uint network_state, feedback_pending;
static atomic_bool sound_enabled=true;
static atomic_uint pairing_started;
void board_status_led_feedback(unsigned code) {atomic_store(&feedback_pending,code);}
void board_status_led_sound(bool enabled) {atomic_store(&sound_enabled,enabled);}
void board_status_led_activity(unsigned channel) {
    if(channel<BOARD_ACTIVITY_COUNT)atomic_fetch_add_explicit(&activity[channel],1,memory_order_relaxed);
}
void board_status_led_alert(void) {atomic_store(&alert_pending,true);}
void board_status_led_pairing(bool active) {if(active)atomic_store(&pairing_started,esp_timer_get_time()/1000);atomic_store(&pairing_pending,active);}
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
        bool audible=atomic_load(&sound_enabled);
        unsigned cue=atomic_exchange(&feedback_pending,0);
#if CONFIG_CAN_STATUS_LED
        if(cue){feedback=cue;feedback_at=now;}
#endif
        if(cue && buzzer_ready && audible && board_buzzer_set(true,0)==ESP_OK){beeping=true;beep_at=now;}
        if(!audible && beeping){board_buzzer_stop();beeping=false;}
        if(atomic_exchange(&alert_pending,false) && (!alarmed || now-alarm_at>=1000)){
            alarmed=true;alarm_at=now;
            if(buzzer_ready && audible && board_buzzer_set(true,0)==ESP_OK){beeping=true;beep_at=now;}
        }
        bool pairing=atomic_load(&pairing_pending) && now-atomic_load(&pairing_started)<60000;
        if(pairing&&!pairing_seen){
            pairing_seen=true;
            if(buzzer_ready && audible && board_buzzer_set(true,0)==ESP_OK){beeping=true;beep_at=now;}
        }else if(!pairing)pairing_seen=false;
        unsigned wifi_state=atomic_load(&network_state);
        if(wifi_state!=previous_network && wifi_state && buzzer_ready && audible){
            board_buzzer_set(true,0);beeping=true;beep_at=now;
        }
        previous_network=wifi_state;
        if(beeping && now-beep_at>=100){board_buzzer_stop();beeping=false;}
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
        if(settings_enabled)gpio_set_level(BOARD_LED_SETTINGS,settings_on);
        // Base color identifies the selected transport. Pairing, setup feedback,
        // Wi-Fi progress, and errors temporarily take precedence below.
        // Transport IDs 0..4: BLE blue, Wi-Fi purple, dual A green, dual B yellow, USB red.
        static const uint8_t transport_colors[]={0,6,1,4,2};
        unsigned mode_color=transport_colors[network_get_mode()];
        unsigned color=alarmed && now-alarm_at<1000?2:pairing?3:wifi_state==1?6:wifi_state==4?2:mode_color;
        if(overlay)color=feedback==BOARD_FEEDBACK_ERROR?2:feedback==BOARD_FEEDBACK_CLEAR?4:8;
        unsigned shown=color==3?(((now/250)&1)?4:5):color;
        if(shown!=previous_color){
            rgb_set(shown==2||shown==4||shown==6?12:0,
                    shown==1||shown==4||shown==8?8:0,
                    shown==0||shown==5||shown==7||shown==8?8:shown==6?6:0);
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
