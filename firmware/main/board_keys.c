#include "board_keys.h"
#include "ble_bridge.h"
#include "board_pins.h"
#include "key_debounce.h"
#include "device_settings.h"
#include "board_status_led.h"
#include "network_link.h"
#include "dual_link.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "freertos/task.h"

typedef enum { ACTION_NONE, ACTION_MODE, ACTION_MUTE, ACTION_DATA, ACTION_CLEAR } key_action_t;
typedef enum { CHORD_IDLE, CHORD_PENDING, CHORD_PRESSED, CHORD_LONG } key_chord_t;
// Individual long presses retain their mode actions. In a dual-device mode,
// short presses are routed to the local pairing state machine instead of the
// settings actions used by the other transports: K1 (GPIO0) previews the next
// group, K2 (GPIO1) the previous one, and a short K1+K2 chord confirms it.
static const struct { int pin; uint32_t long_ms; key_action_t short_action,long_action; } bindings[]={
    {BOARD_KEY_K1,1000,ACTION_NONE,ACTION_MODE},
    {BOARD_KEY_K2,1000,ACTION_NONE,ACTION_DATA},
};
static void dispatch(key_action_t action) {
    bool ok=false;
    switch(action){
    case ACTION_NONE:return;
    case ACTION_MODE:ok=device_settings_local(DEVICE_LOCAL_CYCLE);break;
    case ACTION_MUTE:ok=device_settings_local(DEVICE_LOCAL_MUTE);break;
    case ACTION_DATA:ok=device_settings_local(DEVICE_LOCAL_DATA);break;
    case ACTION_CLEAR:
        // The manager confirms after the saved Wi-Fi configuration is cleared.
        if(network_factory_clear_local())return;
        break;
    }
    if(!ok)board_status_led_feedback(BOARD_FEEDBACK_ERROR);
    else if(action==ACTION_MUTE)board_status_led_feedback(BOARD_FEEDBACK_CHANGED);
    else if(action==ACTION_MODE || action==ACTION_DATA)board_status_led_beep();
}
static void keys_task(void *arg) {
    (void)arg;key_debounce_t keys[2]={0};
    bool both_raw=false,both_stable=false,both_fired=false;
    key_chord_t chord=CHORD_IDLE;
    uint32_t both_changed=0,both_pressed=0;
    for(;;){
        uint32_t now=esp_timer_get_time()/1000;
        bool down[]={gpio_get_level(bindings[0].pin)==0,gpio_get_level(bindings[1].pin)==0};
        bool both_down=down[0] && down[1];
        if(both_down&&chord==CHORD_IDLE)chord=CHORD_PENDING;
        for(unsigned i=0;i<2;i++){
            // A release on the long-press boundary can suppress KEY_LONG.
            bool long_release=keys[i].down&&keys[i].raw&&!down[i]&&
                now-keys[i].pressed_at>=bindings[i].long_ms;
            unsigned event=key_debounce_step(&keys[i],down[i],now,bindings[i].long_ms);
            if(chord!=CHORD_IDLE){
                if(keys[i].fired||long_release)chord=CHORD_LONG;
            }else if(event){
                if (event == KEY_SHORT && network_dual_mode())
                    dual_link_mini_key(network_get_mode(), i == 0 ? DUAL_MINI_UP : DUAL_MINI_DOWN);
                else
                    dispatch(event==KEY_LONG?bindings[i].long_action:bindings[i].short_action);
            }
        }
        if(both_down!=both_raw){both_raw=both_down;both_changed=now;}
        if(now-both_changed>=30 && both_down!=both_stable){
            both_stable=both_down;
            if(both_down){both_pressed=now;both_fired=false;}
            else both_fired=false;
        }
        if(chord==CHORD_PENDING&&both_stable&&both_down&&keys[0].down&&keys[1].down){
            chord=CHORD_PRESSED;
        }
        if(both_stable&&!both_fired&&now-both_pressed>=1000){
            both_fired=true;
            chord=CHORD_LONG;
            dispatch(ACTION_MUTE);
        }
        if(chord!=CHORD_IDLE&&!keys[0].down&&!keys[1].down&&!down[0]&&!down[1]){
            // Only a debounced chord released before either long action counts
            // as a short chord. Bounces and long holds never confirm a group.
            if(chord==CHORD_PRESSED&&network_dual_mode())
                dual_link_mini_key(network_get_mode(),DUAL_MINI_CONFIRM);
            chord=CHORD_IDLE;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
void board_keys_init(void) {
    gpio_config_t cfg={.pin_bit_mask=(1ULL<<BOARD_KEY_K1)|(1ULL<<BOARD_KEY_K2),
        .mode=GPIO_MODE_INPUT,.pull_up_en=GPIO_PULLUP_ENABLE,.pull_down_en=GPIO_PULLDOWN_DISABLE,.intr_type=GPIO_INTR_DISABLE};
    if(gpio_config(&cfg)!=ESP_OK || xTaskCreate(keys_task,"mini_keys",3072,NULL,1,NULL)!=pdPASS)
        board_status_led_feedback(BOARD_FEEDBACK_ERROR);
}
