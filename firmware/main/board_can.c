#include "board_can.h"
#include "board_pins.h"
#if CONFIG_IDF_TARGET_ESP32C5
#include "driver/gpio.h"
#endif
esp_err_t board_can_prepare(void)
{
#if CONFIG_IDF_TARGET_ESP32C5
    // Both transceivers have S grounded. Keep the unused CTX recessive,
    // and preset the selected CTX before the TWAI driver takes ownership.
    const int pins[]={BOARD_CAN1_TX,BOARD_CAN2_TX};
    for (unsigned i=0;i<2;i++) {
        esp_err_t err=gpio_set_level(pins[i],1);
        if (err!=ESP_OK) return err;
        err=gpio_set_direction(pins[i],GPIO_MODE_OUTPUT);
        if (err!=ESP_OK) return err;
    }
#endif
    return ESP_OK;
}
