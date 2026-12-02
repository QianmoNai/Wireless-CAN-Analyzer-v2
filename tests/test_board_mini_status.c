// Run the real worker with a deterministic clock; no hardware or radio access.
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include "../firmware/main/board_mini_status.c"
static jmp_buf done;
static uint32_t now,levels[16],directions[16],color;
static unsigned starts,stops,rgb_writes,turn;
static bool buzzer,timeout,uart;
static unsigned mode;
bool uart_bridge_selected(void){return uart;}
unsigned network_get_mode(void){return mode;}
bool network_wifi_mode(void){return mode==1;}
static void (*task_fn)(void*);
int64_t esp_timer_get_time(void){return (int64_t)now*1000;}
esp_err_t gpio_set_level(gpio_num_t pin,uint32_t level){assert(pin==2||pin==5||pin==6||pin==7);levels[pin]=level;return ESP_OK;}
esp_err_t gpio_set_direction(gpio_num_t pin,gpio_mode_t mode){assert(levels[pin]==0&&mode==GPIO_MODE_OUTPUT);directions[pin]=1;return ESP_OK;}
esp_err_t board_buzzer_init(void){return ESP_OK;}
esp_err_t board_buzzer_set(bool enabled,uint8_t volume){assert(enabled&&volume==0);starts++;buzzer=true;return ESP_OK;}
void board_buzzer_stop(void){stops++;buzzer=false;}
esp_err_t rmt_new_tx_channel(const rmt_tx_channel_config_t*c,rmt_channel_handle_t*h){assert(c->gpio_num==15&&c->resolution_hz==10000000&&c->trans_queue_depth==1&&c->mem_block_symbols==48);*h=(void*)1;return ESP_OK;}
esp_err_t rmt_new_copy_encoder(const rmt_copy_encoder_config_t*c,rmt_encoder_handle_t*h){(void)c;*h=(void*)2;return ESP_OK;}
esp_err_t rmt_del_encoder(rmt_encoder_handle_t h){(void)h;return ESP_OK;}
esp_err_t rmt_del_channel(rmt_channel_handle_t h){(void)h;return ESP_OK;}
esp_err_t rmt_enable(rmt_channel_handle_t h){assert(h==(void*)1);return ESP_OK;}
esp_err_t rmt_tx_wait_all_done(rmt_channel_handle_t h,int ms){assert(h==(void*)1&&ms==20);return timeout?ESP_FAIL:ESP_OK;}
esp_err_t rmt_transmit(rmt_channel_handle_t h,rmt_encoder_handle_t e,const void*p,size_t size,const rmt_transmit_config_t*c){
 assert(h==(void*)1&&e==(void*)2&&size==25*sizeof(rmt_symbol_word_t)&&!c->loop_count);
 const rmt_symbol_word_t *s=p;color=0;
 for(unsigned i=0;i<24;i++){assert(s[i].level0==1&&s[i].level1==0&&s[i].duration0+s[i].duration1==13);assert(s[i].duration0==4||s[i].duration0==8);color=(color<<1)|(s[i].duration0==8);}
 assert(!s[24].level0&&!s[24].level1&&s[24].duration0+s[24].duration1>=2800);rgb_writes++;return ESP_OK;
}
int xTaskCreate(void(*f)(void*),const char*n,unsigned stack,void*a,unsigned priority,void*h){(void)n;(void)a;(void)h;assert(stack==3072&&priority==1);task_fn=f;return 1;}
void vTaskDelay(unsigned ms){
 assert(ms==10);
 switch(turn++){
 case 0:
  assert(color==8&&!buzzer&&directions[2]&&directions[5]&&directions[6]&&directions[7]);
  assert(levels[2]&&levels[7]&&!levels[6]);uart=true;
  board_status_led_activity(BOARD_ACTIVITY_CAN2);board_status_led_activity(BOARD_ACTIVITY_UART);now=10;break;
 case 1:assert(!levels[2]&&!levels[5]&&levels[6]&&!levels[7]);now=59;break;
 case 2:assert(!levels[7]&&levels[6]);now=60;break;
 case 3:
  assert(!levels[7]&&levels[6]);uart=false;mode=4;board_status_led_update(true,0,0,now);
  board_status_led_activity(BOARD_ACTIVITY_CAN1);board_status_led_activity(BOARD_ACTIVITY_UART);now=UINT32_MAX-20;break;
 case 4:assert(levels[2]&&levels[7]&&!levels[6]&&color==0x000c00);mode=1;now=29;break;
 case 5:assert(levels[2]&&levels[7]&&!levels[6]&&color==0x000c06);board_status_led_sound(true);board_status_led_alert();now=100;break;
 case 6:assert(buzzer&&starts==1&&color==0x000c06);board_status_led_alert();now=199;break;
 case 7:assert(buzzer&&starts==1);now=200;break;
 case 8:assert(!buzzer&&stops==1);now=1100;break;
 case 9:assert(color==0x000c06&&rgb_ready);mode=0;board_status_led_update(false,0,0,now);now=1110;break;
 case 10:assert(color==8&&rgb_writes==6&&!buzzer);board_status_led_pairing(true);now=1250;break;
 case 11:assert(!levels[5]&&buzzer&&color==0);now=1500;break;
 case 12:assert(levels[5]&&!buzzer&&color==8);now=61110;break;
 case 13:assert(!levels[5]);mode=1;board_status_led_network(1);now=62000;break;
 case 14:assert(levels[5]&&color==0x000c06);now=62750;break;
 case 15:assert(!levels[5]&&color==0);board_status_led_network(4);now=63000;break;
 case 16:assert(levels[5]&&color==0x000c06);now=63375;break;
 case 17:assert(!levels[5]&&color==0);board_status_led_sound(false);board_status_led_feedback(BOARD_FEEDBACK_CLEAR);now=63475;break;
 case 18:assert(levels[5]&&!buzzer&&color==0);now=63725;break;
 case 19:assert(!levels[5]&&!buzzer);board_status_led_network(0);board_status_led_sound(true);board_status_led_feedback(BOARD_FEEDBACK_CHANGED);now=65000;break;
 case 20:assert(levels[5]&&buzzer&&color==0x000c06);now=65300;break;
 case 21:assert(!levels[5]&&!buzzer);mode=2;board_status_led_beep();now=66300;break;
 case 22:assert(color==0x080000&&!levels[5]&&buzzer);now=66399;break;
 case 23:assert(buzzer);mode=3;now=66400;break;
 case 24:assert(color==0x080c00&&!levels[5]&&!buzzer);board_status_led_sound(false);board_status_led_beep();now=66410;break;
 case 25:assert(!buzzer);now=66710;board_status_led_group_link(true,false);board_status_led_group(2,true);break;
 case 26:assert(levels[5] && color==0x080c00);now=66920;break;
 case 27:assert(!levels[5] && color==0);now=67800;break;
 case 28:assert(!levels[5]);now=67800;break;
 case 29:assert(!levels[5]);now=68510;break;
 case 30:assert(levels[5] && color==0x080c00);board_status_led_group(2,false);now=68720;break;
 // A confirmed group keeps LED-S solid while searching, including where the
 // old count would have been dark, then turns it off once linked.
 case 31:assert(levels[5]);now=69500;break;
 case 32:assert(levels[5]);board_status_led_group_link(true,true);now=69510;break;
 case 33:
  assert(!levels[5]);mode=0;board_status_led_pairing_confirmation(true);
  board_status_led_feedback(BOARD_FEEDBACK_ERROR);now=UINT32_MAX-50;break;
 case 34:assert(color==8&&!buzzer);now=73;break;
 case 35:assert(color==8&&!buzzer);now=74;break;
 case 36:assert(color==0&&!buzzer);now=199;break;
 case 37:assert(color==8&&!buzzer);now=324;break;
 case 38:assert(color==0&&!buzzer);board_status_led_pairing_confirmation(false);now=325;break;
 case 39:assert(color==8&&!buzzer);mode=4;now=68799;break;
 case 40:assert(color==0x000c00&&!buzzer);board_status_led_sound(true);mode=0;timeout=true;now=68800;break;
 case 41:assert(!levels[5]&&!buzzer&&!rgb_ready&&color==8);board_status_led_update(true,0,0,now);now=68900;break;
 case 42:assert(!levels[5]&&!rgb_ready&&color==8);longjmp(done,1);
 }
}
int main(void){
  assert(BOARD_LED_CAN1==2 && BOARD_LED_CAN2==7 && BOARD_LED_UART==6 && BOARD_LED_SETTINGS==5);
  board_status_led_init();board_status_led_beep();assert(task_fn);if(!setjmp(done))task_fn(NULL);
  puts("v2mini status: transport indicators, GPIO5 settings, dual group solid-until-linked, pairing confirmation, strap-safe startup, GRB/reset timing, alarm coalescing, RMT timeout PASS");
}
