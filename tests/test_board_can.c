#include <assert.h>
#include <stdio.h>
#include "board_pins.h"
#include "board_can.h"
static unsigned calls,fail;
esp_err_t gpio_set_level(int pin,unsigned value)
{
    assert(pin==(calls<2?3:9) && value==1);calls++;
    return fail==calls?ESP_FAIL:ESP_OK;
}
esp_err_t gpio_set_direction(int pin,int mode)
{
    assert(pin==(calls<2?3:9) && mode==2);calls++;
    return fail==calls?ESP_FAIL:ESP_OK;
}
int main(void)
{
#if CONFIG_CAN_LOCAL_PORT == 2
    assert(BOARD_CAN_TX==9 && BOARD_CAN_RX==10 && BOARD_CAN_UNUSED_TX==3);
#else
    assert(BOARD_CAN_TX==3 && BOARD_CAN_RX==4 && BOARD_CAN_UNUSED_TX==9);
#endif
    assert(board_can_prepare()==ESP_OK && calls==4);
    for(unsigned i=1;i<=4;i++) {calls=0;fail=i;assert(board_can_prepare()==ESP_FAIL && calls==i);}
    puts("PASS: CAN connector selection, both CTX idle before driver ownership, GPIO failure propagation");
}
