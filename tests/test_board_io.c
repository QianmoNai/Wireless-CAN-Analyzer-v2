#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include "../firmware/main/board_io.c"
static jmp_buf step_done;
static unsigned writes,reads,fail_write,fail_stage,stage,deleted,locked;
static bool read_fail,lock_fail;
static uint8_t regs[4],sample=0xff;
static uint8_t init_regs[3],init_values[3];
SemaphoreHandle_t xSemaphoreCreateMutex(void) {return (void *)3;}
int xSemaphoreTake(SemaphoreHandle_t h,unsigned timeout) {assert(h==(void *)3 && timeout<=30);if(lock_fail)return 0;assert(!locked);locked=1;return 1;}
void xSemaphoreGive(SemaphoreHandle_t h) {assert(h==(void *)3 && locked);locked=0;}
void vSemaphoreDelete(SemaphoreHandle_t h) {assert(h==(void *)3);deleted++;}
int xTaskCreate(void (*fn)(void *),const char *name,unsigned stack,void *arg,unsigned priority,void *task)
{assert(fn==io_task && !strcmp(name,"board_io") && stack>=2048 && !arg && priority==1 && !task);return ++stage==fail_stage?0:pdPASS;}
void vTaskDelay(unsigned ticks) {assert(ticks==10 && !locked);longjmp(step_done,1);}
esp_err_t i2c_new_master_bus(const i2c_master_bus_config_t *cfg,i2c_master_bus_handle_t *h)
{assert(cfg->sda_io_num==0 && cfg->scl_io_num==1);if(++stage==fail_stage)return ESP_FAIL;*h=(void *)1;return ESP_OK;}
esp_err_t i2c_del_master_bus(i2c_master_bus_handle_t h) {assert(h==(void *)1);deleted++;return ESP_OK;}
esp_err_t i2c_master_bus_add_device(i2c_master_bus_handle_t h,const i2c_device_config_t *cfg,i2c_master_dev_handle_t *dev)
{assert(h==(void *)1 && cfg->device_address==0x20 && cfg->scl_speed_hz==100000);if(++stage==fail_stage)return ESP_FAIL;*dev=(void *)2;return ESP_OK;}
esp_err_t i2c_master_bus_rm_device(i2c_master_dev_handle_t h) {assert(h==(void *)2);deleted++;return ESP_OK;}
esp_err_t i2c_master_transmit(i2c_master_dev_handle_t h,const uint8_t *v,size_t len,int timeout)
{
    assert(h==(void *)2 && len==2 && v[0]<4 && timeout==10);
    if(writes<3){init_regs[writes]=v[0];init_values[writes]=v[1];}
    writes++;if(writes==fail_write)return ESP_FAIL;regs[v[0]]=v[1];return ESP_OK;
}
esp_err_t i2c_master_transmit_receive(i2c_master_dev_handle_t h,const uint8_t *out,size_t olen,uint8_t *in,size_t ilen,int timeout)
{assert(h==(void *)2 && olen==1 && *out==0 && ilen==1 && timeout==10);assert(locked);reads++;*in=sample;return read_fail?ESP_FAIL:ESP_OK;}
static void step(void) {if(!setjmp(step_done))io_task(NULL);}
static void reset(void)
{ready=false;led_on=false;inputs=0;bus=NULL;device=NULL;lock=NULL;writes=reads=fail_write=fail_stage=stage=deleted=locked=0;read_fail=lock_fail=false;memset(regs,0,sizeof(regs));}
int main(void)
{
    reset();uint8_t value;
    assert(!board_io_inputs(&value));assert(board_io_lcd_reset(false)==ESP_ERR_INVALID_STATE);
    assert(board_io_status_led(true)==ESP_ERR_INVALID_STATE);
    for(unsigned fail=1;fail<=3;fail++) {reset();fail_stage=fail;assert(board_io_init()!=ESP_OK);assert(!ready && !bus && !device && !lock);assert(deleted==fail);}
    for(unsigned fail=1;fail<=3;fail++) {reset();fail_write=fail;assert(board_io_init()==ESP_FAIL);assert(!ready && deleted==3);}
    reset();assert(board_io_init()==ESP_OK);assert(writes==3);
    assert(!memcmp(init_regs,(uint8_t[]){1,2,3},3));assert(!memcmp(init_values,(uint8_t[]){255,0,7},3));
    assert(board_io_init()==ESP_OK && writes==3); // idempotent, no worker duplication
    sample=0xfa;step();assert(board_io_inputs(&value) && value==0xfa);
    assert(board_io_lcd_reset(false)==ESP_OK && regs[1]==0xf7);
    unsigned before=writes;
    assert(board_io_status_led(true)==ESP_OK && writes==before); // owner never performs I2C
    step();assert(regs[1]==0x77); // LED1 low, reset stays low, other LEDs high
    assert(board_io_lcd_reset(true)==ESP_OK && regs[1]==0x7f);
    board_io_status_led(false);step();assert(regs[1]==0xff);
    fail_write=writes+1;board_io_status_led(true);step();assert(regs[1]==0xff && output==0xff);
    step();assert(regs[1]==0x7f && output==0x7f); // retry, don't cache failed writes
    fail_write=writes+1;assert(board_io_lcd_reset(false)==ESP_FAIL && output==0x7f);
    read_fail=true;step();assert(!board_io_inputs(&value));read_fail=false;
    sample=0xfd;step();assert(board_io_inputs(&value) && value==0xfd);
    lock_fail=true;step();assert(!board_io_inputs(&value));assert(board_io_lcd_reset(false)==ESP_ERR_TIMEOUT);
    puts("PASS: real TCA9534 init, input polling, failed-read invalidation, active-low LED, shared reset/LED preservation, nonblocking owner, retries and cleanup");
}
