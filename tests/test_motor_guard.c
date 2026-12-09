// Pure motor-guard state machine: command validation, lease, trips and retry.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "motor_guard.h"

static uint32_t u32(const uint8_t *p){return p[0]|p[1]<<8|p[2]<<16|(uint32_t)p[3]<<24;}
static void put(uint8_t *p,uint32_t v){for(unsigned i=0;i<4;i++)p[i]=v>>(8*i);}
static bool command(motor_guard_t *g,uint8_t op,uint8_t slot_channel,uint32_t id,uint8_t fill,uint32_t token,int64_t now,bool can,uint8_t reply[20]){
    uint8_t p[20]={1,MOTOR_GUARD_COMMAND,op,slot_channel};put(p+4,id);if(op==MOTOR_GUARD_OP_ARM)memset(p+8,fill,8);put(p+16,token);
    return motor_guard_command(g,p,now,can,reply);
}

int main(void){
    motor_guard_t g;uint8_t r[20];motor_guard_frame_t f;
    motor_guard_init(&g);
    // Malformed packets change nothing and produce no reply.
    assert(!command(&g,MOTOR_GUARD_OP_ARM,MOTOR_GUARD_SLOTS,0x101,0,1,0,true,r));
    assert(!command(&g,MOTOR_GUARD_OP_ARM,0x20,0x101,0,1,0,true,r));   // channel 3
    assert(!command(&g,MOTOR_GUARD_OP_ARM,0,0,0,1,0,true,r));          // ID 0
    assert(!command(&g,MOTOR_GUARD_OP_ARM,0,0x800,0,1,0,true,r));      // extended range
    assert(!command(&g,MOTOR_GUARD_OP_RENEW,1,0,0,1,0,true,r));        // nonzero reserved byte
    assert(!command(&g,9,0,0,0,1,0,true,r));
    uint8_t wrong[20]={2,MOTOR_GUARD_COMMAND,MOTOR_GUARD_OP_STOP};assert(!motor_guard_command(&g,wrong,0,true,r));
    assert(!motor_guard_armed(&g));
    // UART data lane: arming is refused with a status event.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x101,0xff,7,0,false,r));
    assert(r[1]==MOTOR_GUARD_EVENT&&r[2]==MOTOR_GUARD_REJECTED&&r[4]==MOTOR_GUARD_REASON_UART&&u32(r+16)==7&&!motor_guard_armed(&g));
    // Arm CAN2 slot 1; renewals extend the lease.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0x11,0x205,0xab,8,1000,true,r));
    assert(r[2]==MOTOR_GUARD_OK&&r[3]==2&&u32(r+8)==MOTOR_GUARD_TIMEOUT_MS&&u32(r+16)==8);
    assert(!motor_guard_take(&g,1299,true,3,&f));
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,1250,true,r)&&r[2]==MOTOR_GUARD_OK);
    assert(!motor_guard_take(&g,1549,true,3,&f)&&motor_guard_armed(&g));
    // Expiry trips once; a recovering channel keeps the frame pending.
    assert(!motor_guard_take(&g,1550,true,1,&f)&&!motor_guard_armed(&g)&&motor_guard_pending(&g));
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_TRIPPED&&r[4]==MOTOR_GUARD_REASON_TIMEOUT&&r[5]==1&&!u32(r+16));
    assert(!motor_guard_report(&g,r));
    assert(motor_guard_take_flush(&g)&&!motor_guard_take_flush(&g));
    assert(motor_guard_take(&g,1560,true,2,&f)&&f.slot==1&&f.channel==1&&f.id==0x205&&f.attempts==1&&f.data[7]==0xab);
    // Failed TX retries up to MOTOR_GUARD_ATTEMPTS in total.
    motor_guard_failed(&g,&f);assert(motor_guard_take(&g,1570,true,3,&f)&&f.attempts==2);
    motor_guard_failed(&g,&f);assert(motor_guard_take(&g,1580,true,3,&f)&&f.attempts==3);
    motor_guard_failed(&g,&f);assert(!motor_guard_pending(&g)&&!motor_guard_take(&g,1590,true,3,&f));
    // A renewal after expiry reports the trip instead of silently re-arming.
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,9,1600,true,r)&&r[2]==MOTOR_GUARD_TRIPPED&&r[4]==MOTOR_GUARD_REASON_TIMEOUT);
    // Link loss trips every armed slot, even before the deadline.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x101,0x11,10,2000,true,r));
    assert(command(&g,MOTOR_GUARD_OP_ARM,2,0x102,0x22,11,2000,true,r)&&r[3]==5);
    assert(motor_guard_take(&g,2001,false,3,&f)&&f.id==0x101);
    assert(motor_guard_report(&g,r)&&r[4]==MOTOR_GUARD_REASON_LINK&&r[3]==0);
    assert(motor_guard_take(&g,2002,false,3,&f)&&f.id==0x102&&!motor_guard_pending(&g));
    // Host stop replies once with reason STOP and leaves no async report.
    assert(command(&g,MOTOR_GUARD_OP_ARM,3,0x103,0x33,12,3000,true,r));
    assert(command(&g,MOTOR_GUARD_OP_STOP,0,0,0,13,3001,true,r)&&r[2]==MOTOR_GUARD_OK&&r[4]==MOTOR_GUARD_REASON_STOP&&r[5]==1);
    assert(!motor_guard_report(&g,r));
    assert(motor_guard_take(&g,3002,true,3,&f)&&f.id==0x103);
    // A frame failing after the slot was re-armed is not resent.
    assert(command(&g,MOTOR_GUARD_OP_ARM,3,0x104,0x44,14,3003,true,r));
    motor_guard_failed(&g,&f);assert(!motor_guard_pending(&g)&&motor_guard_armed(&g));
    // Explicit trip (UART switch) with nothing armed does nothing.
    motor_guard_init(&g);assert(!motor_guard_trip(&g,MOTOR_GUARD_REASON_UART)&&!motor_guard_report(&g,r));
    puts("PASS: motor guard validation, lease renewal/expiry, link/stop/UART trips, recovering-channel hold and bounded stop retry.");
    return 0;
}
