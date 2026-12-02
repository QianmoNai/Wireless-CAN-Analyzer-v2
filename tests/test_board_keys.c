// Exercise the production polling task with a clock and GPIOs, never hardware.
#include "sim.h"
#include <setjmp.h>
#include <stdio.h>
#include "../firmware/main/board_keys.c"
static jmp_buf done;
static uint32_t now;
static unsigned actions[8],action_count,clears,feedback_count,last_feedback;
static unsigned mode_beeps;
static unsigned dual_buttons[8],dual_button_count;
static bool dual_mode;

static bool save_ok=true,clear_ok=true;
static void (*task_fn)(void*);
int64_t esp_timer_get_time(void){return (int64_t)now*1000;}
int gpio_get_level(int pin){
 assert(pin==0||pin==1);
 bool down=pin==0?((now>=100&&now<300)||(now>=400&&now<2600)):
                       ((now>=3000&&now<3200)||(now>=3500&&now<8800));
 bool boot_hold=now<50;
 bool mute_hold=now>=9100&&now<10600;
 bool short_chord=now>=10700&&now<(pin==0?10860:10920);
 // Dual mode: GPIO0 (K1) previews up, GPIO1 (K2) down, a short chord confirms.
 dual_mode=now>=11000&&now<12500;
 bool short_dual=pin==0 ? (now>=11100 && now<11300) : (now>=11400 && now<11600);
 bool confirm_chord=now>=11900&&now<(pin==0?12050:12150);
 bool bounced_overlap=pin==0?(now>=12300&&now<12400):(now>=12350&&now<12360);
 bool second_short_chord=now>=12500&&now<(pin==0?12650:12750);
 bool third_short_chord=now>=12800&&now<(pin==0?12950:13050);
 // The first key reaches its long threshold before the shared hold does.
 bool staggered_long=pin==0?(now>=13100&&now<14300):(now>=13900&&now<14150);
 // K1 releases exactly 1000 ms after its debounced press, without KEY_LONG.
 bool boundary_release=pin==0?(now>=14600&&now<15630):(now>=15300&&now<15720);
 return !(down||boot_hold||mute_hold||short_chord||short_dual||confirm_chord||
          bounced_overlap||second_short_chord||third_short_chord||staggered_long||boundary_release);
}
esp_err_t gpio_config(const gpio_config_t *cfg){
 assert(cfg->pin_bit_mask==3&&cfg->mode==GPIO_MODE_INPUT&&cfg->pull_up_en==GPIO_PULLUP_ENABLE);
 assert(!cfg->pull_down_en&&!cfg->intr_type);return ESP_OK;
}
int xTaskCreate(void(*fn)(void*),const char*n,unsigned stack,void*a,unsigned priority,void*h){
 (void)n;(void)a;(void)h;assert(stack==3072&&priority==1);task_fn=fn;return pdPASS;
}
void vTaskDelay(unsigned delay){assert(delay==10);now+=delay;if(now>=16000)longjmp(done,1);}
bool device_settings_local(unsigned action){actions[action_count++]=action;return save_ok;}
bool network_factory_clear_local(void){clears++;return clear_ok;}
bool network_dual_mode(void){return dual_mode;}
unsigned network_get_mode(void){return DUAL_A;}
void dual_link_mini_key(unsigned role,unsigned action){
 assert(role==DUAL_A && dual_button_count<8);dual_buttons[dual_button_count++]=action;
}
void board_status_led_feedback(unsigned code){feedback_count++;last_feedback=code;}
void board_status_led_beep(void){
 if(!dual_mode){
   assert(action_count==mode_beeps+1);
   assert(actions[mode_beeps]==(mode_beeps==0?DEVICE_LOCAL_CYCLE:DEVICE_LOCAL_DATA));
 }
 mode_beeps++;
}
int main(void){
 board_keys_init();assert(task_fn);if(!setjmp(done))task_fn(NULL);
 assert(action_count==3&&actions[0]==DEVICE_LOCAL_CYCLE&&actions[1]==DEVICE_LOCAL_DATA&&actions[2]==DEVICE_LOCAL_MUTE);
 assert(clears==0&&mode_beeps==2&&feedback_count==1&&last_feedback==BOARD_FEEDBACK_CHANGED);
 save_ok=false;dispatch(ACTION_MODE);dispatch(ACTION_DATA);
 assert(mode_beeps==2&&feedback_count==3&&last_feedback==BOARD_FEEDBACK_ERROR);
 clear_ok=false;dispatch(ACTION_CLEAR);assert(last_feedback==BOARD_FEEDBACK_ERROR);
 // The bounced overlap neither confirms nor leaks a K1 increment.
 assert(dual_button_count==3 && dual_buttons[0]==DUAL_MINI_UP &&
        dual_buttons[1]==DUAL_MINI_DOWN && dual_buttons[2]==DUAL_MINI_CONFIRM);
 puts("Key task: short chords leave settings unchanged, dual K1 up/K2 down/chord confirm and long actions including mute PASS");
}
