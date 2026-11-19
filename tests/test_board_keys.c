// Exercise the production polling task with a clock and GPIOs, never hardware.
#include "sim.h"
#include <setjmp.h>
#include <stdio.h>
#include "../firmware/main/board_keys.c"
static jmp_buf done;
static uint32_t now;
static unsigned actions[8],action_count,pairs,clears,feedback_count,last_feedback;
static bool save_ok=true,clear_ok=true;
static void (*task_fn)(void*);
int64_t esp_timer_get_time(void){return (int64_t)now*1000;}
int gpio_get_level(int pin){
 assert(pin==0||pin==1);
 bool down=pin==0?((now>=100&&now<300)||(now>=400&&now<2600)):
                       ((now>=3000&&now<3200)||(now>=3500&&now<8800));
 return !(down || (now>=9100 && now<10600));
}
esp_err_t gpio_config(const gpio_config_t *cfg){
 assert(cfg->pin_bit_mask==3&&cfg->mode==GPIO_MODE_INPUT&&cfg->pull_up_en==GPIO_PULLUP_ENABLE);
 assert(!cfg->pull_down_en&&!cfg->intr_type);return ESP_OK;
}
int xTaskCreate(void(*fn)(void*),const char*n,unsigned stack,void*a,unsigned priority,void*h){
 (void)n;(void)a;(void)h;assert(stack==3072&&priority==1);task_fn=fn;return pdPASS;
}
void vTaskDelay(unsigned delay){assert(delay==10);now+=delay;if(now>=11000)longjmp(done,1);}
bool device_settings_local(unsigned action){actions[action_count++]=action;return save_ok;}
bool ble_bridge_pairing_local(unsigned op){assert(op==1);assert(actions[action_count-1]==DEVICE_LOCAL_BLE);pairs++;return true;}
bool network_factory_clear_local(void){clears++;return clear_ok;}
void board_status_led_feedback(unsigned code){feedback_count++;last_feedback=code;}
int main(void){
 board_keys_init();assert(task_fn);if(!setjmp(done))task_fn(NULL);
 assert(action_count==3&&actions[0]==DEVICE_LOCAL_CYCLE&&actions[1]==DEVICE_LOCAL_DATA&&actions[2]==DEVICE_LOCAL_MUTE);
 assert(pairs==0&&clears==0&&feedback_count==1&&last_feedback==BOARD_FEEDBACK_CHANGED);
 save_ok=false;dispatch(ACTION_PAIR);assert(pairs==0&&last_feedback==BOARD_FEEDBACK_ERROR);
 clear_ok=false;dispatch(ACTION_CLEAR);assert(last_feedback==BOARD_FEEDBACK_ERROR);
 puts("Key task: exactly two pull-up GPIOs, inert short presses, individual mode/data holds and simultaneous mute, no success on rejected work PASS");
}
