#include <assert.h>
#include <stdio.h>
#include "device_info.h"
#include "ack_delivery.h"

int main(void) {
    bridge_packet_t packet;
    device_info_packet(&packet,"2.3.4");
    const uint8_t *p=packet.bytes;
    assert(p[0]==1 && p[1]==28 && p[2]==2);
    assert(p[8]==2 && p[9]==3 && p[10]==4 && p[11]==1);
#if CONFIG_IDF_TARGET_ESP32C5
    assert(p[5]==1);
    assert(p[14]==1 && p[15]==3 && p[16]==0xe8 && p[17]==3 && p[18]==0x88 && p[19]==0x13);
#else
    assert(p[5]==0);
    for(unsigned i=14;i<20;i++)assert(p[i]==0);
#endif
    assert(!bridge_packet_is_raw(&packet) && !bridge_packet_is_ack(&packet));
#if CONFIG_IDF_TARGET_ESP32C5
    assert(p[3]==3 && p[4]==2 && p[7]==2 && p[12]==3 && p[13]==7);
    assert(p[6]==CONFIG_CAN_LOCAL_PORT);
#elif CONFIG_IDF_TARGET_ESP32S3
    assert(p[3]==2 && p[4]==1 && p[6]==1 && p[7]==1 && p[12]==1 && p[13]==7);
#else
    assert(p[3]==1 && p[4]==1 && p[6]==1 && p[7]==1 && p[12]==1 && p[13]==1);
#endif
    const char *invalid[]={NULL,"", "2.0", "2.0.0-dev", "256.0.0", "2.256.0", "2.0.256", "+2.0.0", "999999999999999999.0.0"};
    for(unsigned i=0;i<sizeof(invalid)/sizeof(*invalid);i++) {
        device_info_packet(&packet,invalid[i]);
        assert(p[8]==0 && p[9]==0 && p[10]==0);
    }
    puts("Device info: target, selected CAN port, version, reserved fields, control priority PASS");
}
