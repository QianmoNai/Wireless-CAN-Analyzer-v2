#pragma once
#include <string.h>
#include "sdkconfig.h"
#include "ble_bridge.h"

/* Optional periodic control event. All existing v1 packet layouts stay intact.
 * Hardware is the build's board profile, not an electrical probe/serial ID. */
enum { DEVICE_INFO_EVENT=28, DEVICE_INFO_SCHEMA=2 };
static inline void device_info_packet(bridge_packet_t *packet, const char *version)
{
    memset(packet,0,sizeof(*packet));
    uint8_t *p=packet->bytes;
    p[0]=1;p[1]=DEVICE_INFO_EVENT;p[2]=DEVICE_INFO_SCHEMA;
#if CONFIG_IDF_TARGET_ESP32C5
    p[3]=3;p[4]=2;p[5]=1; /* Hardware profile 2.1 = v2mini, no panel; 2.0.3 added K1/K2. */
    p[6]=CONFIG_CAN_LOCAL_PORT==2?2:1;p[7]=2;
    p[12]=3; /* STA 2.4 + 5 GHz; ESP-NOW is still 2.4 GHz only. */
    p[13]=7; /* BLE, native USB, UART1. OTA negotiates its own TLS session. */
#elif CONFIG_IDF_TARGET_ESP32S3
    p[3]=2;p[4]=1;p[6]=1;p[7]=1;p[12]=1;p[13]=7;
#else
    p[3]=1;p[4]=1;p[6]=1;p[7]=1;p[12]=1;p[13]=1;
#endif
    p[11]=1; /* Application wire protocol, independent of product version. */
    /* Schema v2: both C5 TWAI controllers and the user-confirmed
     * NXP TJA1051T/3 (VIO=3.3 V, S=GND) paths support CAN FD. */
#if CONFIG_IDF_TARGET_ESP32C5
    p[14]=1; /* fd_supported */
    p[15]=0x03; /* CAN1 + CAN2 */
    p[16]=0xe8; p[17]=0x03; /* arbitration maximum: 1000 kbit/s */
    p[18]=0x88; p[19]=0x13; /* data maximum: 5000 kbit/s */
#endif
    uint8_t parts[3];
    if(!version)return;
    for(unsigned part=0;part<3;part++) {
        unsigned value=0;
        if(*version<'0' || *version>'9')return;
        do {
            value=value*10+(unsigned)(*version++-'0');
            if(value>255)return;
        } while(*version>='0' && *version<='9');
        parts[part]=(uint8_t)value;
        if(part<2) {if(*version++!='.')return;}
        else if(*version)return;
    }
    memcpy(p+8,parts,sizeof(parts));
}
