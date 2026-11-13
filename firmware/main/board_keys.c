#include "board_keys.h"
#include "board_pins.h"
#include "key_debounce.h"
#include "device_settings.h"
#include "board_status_led.h"
#include "network_link.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "freertos/task.h"

typedef enum { ACTION_MODE, ACTION_PAIR, ACTION_MUTE, ACTION_CLEAR } key_action_t;
// The only key policy table: GPIO, hold threshold, short and long actions.
static const struct { int pin; uint32_t long_ms; key_action_t short_action,long_action; } bindings[]={
    {BOARD_KEY_K1,2000,ACTION_MODE,ACTION_PAIR},
    {BOARD_KEY_K2,5100,ACTION_MUTE,ACTION_CLEAR},
};
static void dispatch(key_action_t action) {
    bool ok=false;
    switch(action){
    case ACTION_MODE:ok=device_settings_local(DEVICE_LOCAL_CYCLE);break;
    case ACTION_MUTE:ok=device_settings_local(DEVICE_LOCAL_MUTE);break;
    case ACTION_PAIR:
        // Physical presence authorizes the window, never Just Works. The phone
        // obtains the passkey from physical USB or an already authenticated host.
        ok=device_settings_local(DEVICE_LOCAL_BLE) && ble_bridge_pairing_local(1);break;
    case ACTION_CLEAR:
        // Manager confirms only after both durable erasures have completed.
        if(network_factory_clear_local())return;
        break;
    }
    board_status_led_feedback(ok?BOARD_FEEDBACK_CHANGED:BOARD_FEEDBACK_ERROR);
}
static void keys_task(void *arg) {
    (void)arg;key_debounce_t keys[2]={0};
    for(;;){
        uint32_t now=esp_timer_get_time()/1000;
        for(unsigned i=0;i<2;i++){
            unsigned event=key_debounce_step(&keys[i],gpio_get_level(bindings[i].pin)==0,now,bindings[i].long_ms);
            if(event)dispatch(event==KEY_LONG?bindings[i].long_action:bindings[i].short_action);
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
