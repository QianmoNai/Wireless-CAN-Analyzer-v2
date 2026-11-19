#include "board_keys.h"
#include "board_pins.h"
#include "key_debounce.h"
#include "device_settings.h"
#include "board_status_led.h"
#include "network_link.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "freertos/task.h"

typedef enum { ACTION_NONE, ACTION_MODE, ACTION_PAIR, ACTION_MUTE, ACTION_DATA, ACTION_CLEAR } key_action_t;
// Short presses are inert. Individual long presses retain their mode actions,
// while a simultaneous long press takes priority in the task below.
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
    case ACTION_PAIR:
        // Physical presence authorizes the window, never Just Works. The phone
        // obtains the passkey from physical USB or an already authenticated host.
        ok=device_settings_local(DEVICE_LOCAL_BLE) && ble_bridge_pairing_local(1);break;
    case ACTION_CLEAR:
        // Manager confirms only after both durable erasures have completed.
        if(network_factory_clear_local())return;
        break;
    }
    // Transport/data mode changes should immediately show their steady mode
    // color. Keep the short confirmation overlay only for the mute action.
    if(action==ACTION_MUTE || (!ok && action!=ACTION_NONE))
        board_status_led_feedback(ok?BOARD_FEEDBACK_CHANGED:BOARD_FEEDBACK_ERROR);
}
static void keys_task(void *arg) {
    (void)arg;key_debounce_t keys[2]={0};
    bool both_raw=false,both_stable=false,both_fired=false;
    uint32_t both_changed=0,both_pressed=0;
    for(;;){
        uint32_t now=esp_timer_get_time()/1000;
        bool both_down=gpio_get_level(BOARD_KEY_K1)==0 && gpio_get_level(BOARD_KEY_K2)==0;
        for(unsigned i=0;i<2;i++){
            unsigned event=key_debounce_step(&keys[i],gpio_get_level(bindings[i].pin)==0,now,bindings[i].long_ms);
            // If both keys are held, defer to the simultaneous action.
            if(event && !both_down)dispatch(event==KEY_LONG?bindings[i].long_action:bindings[i].short_action);
        }
        if(both_down!=both_raw){both_raw=both_down;both_changed=now;}
        if(now-both_changed>=30 && both_down!=both_stable){
            both_stable=both_down;
            if(both_down){both_pressed=now;both_fired=false;}
            else both_fired=false;
        }
        if(both_stable&&!both_fired&&now-both_pressed>=1000){
            both_fired=true;
            dispatch(ACTION_MUTE);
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
