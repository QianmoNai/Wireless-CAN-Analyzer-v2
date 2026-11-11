#include "board_io.h"
#include "board_pins.h"
#if CONFIG_IDF_TARGET_ESP32C5 && (CONFIG_CAN_LOCAL_PANEL || CONFIG_CAN_STATUS_LED)
#include <stdatomic.h>
#include "driver/i2c_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

static i2c_master_bus_handle_t bus;
static i2c_master_dev_handle_t device;
static SemaphoreHandle_t lock;
static atomic_bool ready, led_on;
static atomic_uint inputs; // bit 8: latest poll valid; bits 0-7: input register.
static uint8_t output = 0xff;
enum { IO_TIMEOUT_MS=10 };

static esp_err_t write_reg(uint8_t reg, uint8_t value)
{
    const uint8_t bytes[]={reg,value};
    return i2c_master_transmit(device,bytes,sizeof(bytes),IO_TIMEOUT_MS);
}
static void io_task(void *arg)
{
    (void)arg;
    for (;;) {
        if (xSemaphoreTake(lock,pdMS_TO_TICKS(20))==pdTRUE) {
            uint8_t desired=atomic_load(&led_on)?output&~(1u<<BOARD_TCA_LED1):output|(1u<<BOARD_TCA_LED1);
            if (desired!=output && write_reg(1,desired)==ESP_OK) output=desired;
            uint8_t reg=0, value=0xff;
            esp_err_t err=i2c_master_transmit_receive(device,&reg,1,&value,1,IO_TIMEOUT_MS);
            atomic_store(&inputs,err==ESP_OK?0x100u|value:0);
            xSemaphoreGive(lock);
        } else atomic_store(&inputs,0);
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
esp_err_t board_io_init(void)
{
    if (atomic_load(&ready)) return ESP_OK;
    lock=xSemaphoreCreateMutex();
    if (!lock) return ESP_ERR_NO_MEM;
    i2c_master_bus_config_t config={.i2c_port=I2C_NUM_0,.sda_io_num=BOARD_I2C_SDA,
        .scl_io_num=BOARD_I2C_SCL,.clk_source=I2C_CLK_SRC_DEFAULT,.glitch_ignore_cnt=7};
    // R16/R17 provide external 4.7k pull-ups; no internal pulls required.
    esp_err_t err=i2c_new_master_bus(&config,&bus);
    if (err!=ESP_OK) goto fail;
    i2c_device_config_t dev={.dev_addr_length=I2C_ADDR_BIT_LEN_7,
        .device_address=BOARD_TCA9534_ADDR,.scl_speed_hz=100000};
    err=i2c_master_bus_add_device(bus,&dev,&device);
    if (err!=ESP_OK) goto fail;
    // Latch LEDs off and reset released BEFORE changing P3-P7 to outputs.
    output=0xff;
    err=write_reg(1,output);
    if (err==ESP_OK) err=write_reg(2,0); // no polarity inversion
    if (err==ESP_OK) err=write_reg(3,BOARD_TCA_INPUT_MASK);
    if (err!=ESP_OK) goto fail;
    if (xTaskCreate(io_task,"board_io",3072,NULL,1,NULL)!=pdPASS) {err=ESP_ERR_NO_MEM;goto fail;}
    atomic_store(&ready,true);
    return ESP_OK;
fail:
    if (device) {i2c_master_bus_rm_device(device);device=NULL;}
    if (bus) {i2c_del_master_bus(bus);bus=NULL;}
    vSemaphoreDelete(lock);lock=NULL;
    return err;
}
bool board_io_inputs(uint8_t *value)
{
    unsigned state=atomic_load(&inputs);
    if (!(state&0x100)) return false;
    *value=(uint8_t)state;
    return true;
}
esp_err_t board_io_lcd_reset(bool released)
{
    if (!atomic_load(&ready)) return ESP_ERR_INVALID_STATE;
    if (xSemaphoreTake(lock,pdMS_TO_TICKS(30))!=pdTRUE) return ESP_ERR_TIMEOUT;
    uint8_t desired=released?output|(1u<<BOARD_TCA_LCD_RESET):output&~(1u<<BOARD_TCA_LCD_RESET);
    esp_err_t err=write_reg(1,desired);
    if (err==ESP_OK) output=desired;
    xSemaphoreGive(lock);
    return err;
}
esp_err_t board_io_status_led(bool on)
{
    if (!atomic_load(&ready)) return ESP_ERR_INVALID_STATE;
    atomic_store(&led_on,on);
    return ESP_OK;
}
#else
esp_err_t board_io_init(void) {return ESP_OK;}
bool board_io_inputs(uint8_t *value) {(void)value;return false;}
esp_err_t board_io_lcd_reset(bool released) {(void)released;return ESP_ERR_INVALID_STATE;}
esp_err_t board_io_status_led(bool on) {(void)on;return ESP_ERR_INVALID_STATE;}
#endif
