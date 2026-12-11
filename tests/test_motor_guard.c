// Pure motor-guard state machine: command validation, lease, trips, retry and reports.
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
    motor_guard_check(&g,1299,true);assert(motor_guard_armed(&g));
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,1250,true,r)&&r[2]==MOTOR_GUARD_OK);
    motor_guard_check(&g,1549,true);assert(motor_guard_armed(&g));
    // A late renewal trips instead of extending, even before the owner checks.
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,9,1600,true,r)&&r[2]==MOTOR_GUARD_TRIPPED&&r[4]==MOTOR_GUARD_REASON_TIMEOUT);
    assert(!motor_guard_armed(&g)&&motor_guard_busy(&g));
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_TRIPPED&&r[4]==MOTOR_GUARD_REASON_TIMEOUT&&r[5]==1&&!u32(r+16));
    // Heartbeat timing of that lease: arm 1000, one renewal at 1250 (250 ms
    // after the arm), the late one at 1600 tripped it. The trip event carries
    // the first-renewal delay and the count.
    assert(g.timing.arm_ms==1000&&g.timing.first_renew_ms==1250&&g.timing.last_renew_ms==1250&&g.timing.renews==1);
    assert(g.timing.max_gap_ms==250&&g.timing.trip_ms==1600&&g.timing.trip_reason==MOTOR_GUARD_REASON_TIMEOUT&&g.timing.late_renew_ms==1600);
    assert(r[12]==250&&r[13]==0&&r[14]==1&&r[15]==0);
    assert(!motor_guard_report(&g,r));
    assert(motor_guard_take_flush(&g)&&!motor_guard_take_flush(&g));
    // A recovering channel keeps the frame pending; only its own channel counts.
    assert(!motor_guard_pending_ready(&g,1)&&motor_guard_pending_ready(&g,2));
    assert(!motor_guard_take(&g,1,&f)&&motor_guard_busy(&g));
    assert(motor_guard_take(&g,2,&f)&&f.slot==1&&f.channel==1&&f.id==0x205&&f.attempts==1&&f.data[7]==0xab);
    // While the old stop frame is in flight, arming that slot is refused.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0x01,0x301,0x55,10,1610,true,r)&&r[2]==MOTOR_GUARD_REJECTED&&r[4]==MOTOR_GUARD_REASON_BUSY);
    // Failed TX retries up to MOTOR_GUARD_ATTEMPTS in total, then reports done.
    motor_guard_result(&g,&f,false);assert(!motor_guard_report(&g,r));
    assert(command(&g,MOTOR_GUARD_OP_ARM,0x01,0x301,0x55,11,1615,true,r)&&r[4]==MOTOR_GUARD_REASON_BUSY); // pending again
    assert(motor_guard_take(&g,3,&f)&&f.attempts==2);motor_guard_result(&g,&f,false);
    assert(motor_guard_take(&g,3,&f)&&f.attempts==3);motor_guard_result(&g,&f,false);
    assert(!motor_guard_busy(&g)&&!motor_guard_take(&g,3,&f));
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_DONE&&r[6]==0&&r[7]==1&&!motor_guard_report(&g,r));
    // The slot is free again; link loss trips every armed slot before the deadline.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x101,0x11,12,2000,true,r)&&r[2]==MOTOR_GUARD_OK);
    assert(command(&g,MOTOR_GUARD_OP_ARM,2,0x102,0x22,13,2000,true,r)&&r[3]==5);
    motor_guard_check(&g,2001,false);
    assert(motor_guard_report(&g,r)&&r[4]==MOTOR_GUARD_REASON_LINK&&r[3]==0&&r[5]==2);
    assert(motor_guard_take(&g,3,&f)&&f.id==0x101);motor_guard_result(&g,&f,true);
    assert(!motor_guard_report(&g,r)); // one frame still pending
    assert(motor_guard_take(&g,3,&f)&&f.id==0x102);motor_guard_result(&g,&f,true);
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_DONE&&r[4]==MOTOR_GUARD_REASON_LINK&&r[6]==2&&r[7]==0);
    motor_guard_result(&g,&f,false);assert(!motor_guard_busy(&g)&&!motor_guard_report(&g,r)); // stale result ignored
    // Host stop replies with reason STOP; only the completion follows.
    assert(command(&g,MOTOR_GUARD_OP_ARM,3,0x103,0x33,14,3000,true,r));
    assert(command(&g,MOTOR_GUARD_OP_STOP,0,0,0,15,3001,true,r)&&r[2]==MOTOR_GUARD_OK&&r[4]==MOTOR_GUARD_REASON_STOP&&r[5]==1);
    assert(!motor_guard_report(&g,r));
    assert(motor_guard_take(&g,3,&f)&&f.id==0x103);motor_guard_result(&g,&f,true);
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_DONE&&r[6]==1);
    // An expired lease is tripped by a later arm of another slot, not extended.
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x104,0x44,16,4000,true,r));
    assert(command(&g,MOTOR_GUARD_OP_ARM,1,0x105,0x45,17,4400,true,r)&&r[2]==MOTOR_GUARD_OK&&r[3]==2);
    assert(motor_guard_take(&g,3,&f)&&f.id==0x104);
    // A lease with no renewal at all: the owner check trips it and the trip
    // event says no heartbeat arrived (0xFFFF); a renewal after that is
    // recorded as late. The next arm starts a fresh record.
    motor_guard_init(&g);
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x101,0x11,20,5000,true,r)&&r[2]==MOTOR_GUARD_OK&&!r[12]&&!r[14]);
    motor_guard_check(&g,5299,true);assert(motor_guard_armed(&g));
    motor_guard_check(&g,5302,true);assert(!motor_guard_armed(&g));
    assert(motor_guard_report(&g,r)&&r[2]==MOTOR_GUARD_TRIPPED&&r[12]==0xff&&r[13]==0xff&&r[14]==0&&r[15]==0);
    assert(g.timing.trip_ms==5302&&!g.timing.first_renew_ms&&!g.timing.late_renew_ms);
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,5340,true,r)&&r[2]==MOTOR_GUARD_TRIPPED&&g.timing.late_renew_ms==5340);
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,5440,true,r)&&g.timing.late_renew_ms==5340); // first late one kept
    while(motor_guard_take(&g,3,&f))motor_guard_result(&g,&f,true);
    assert(command(&g,MOTOR_GUARD_OP_ARM,0,0x101,0x11,21,6000,true,r)&&r[2]==MOTOR_GUARD_OK);
    assert(g.timing.arm_ms==6000&&!g.timing.trip_ms&&!g.timing.late_renew_ms&&!g.timing.renews);
    for(int64_t t=6100;t<=6500;t+=100)assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,t,true,r));
    assert(command(&g,MOTOR_GUARD_OP_RENEW,0,0,0,0,6780,true,r)&&motor_guard_armed(&g));
    assert(g.timing.renews==6&&g.timing.first_renew_ms==6100&&g.timing.last_renew_ms==6780&&g.timing.max_gap_ms==280);
    // Explicit trip (UART switch) with nothing armed does nothing.
    motor_guard_init(&g);assert(!motor_guard_trip(&g,MOTOR_GUARD_REASON_UART)&&!motor_guard_report(&g,r));
    puts("PASS: motor guard validation, late-renew expiry, link/stop/UART trips, per-channel hold, busy-slot arm refusal, bounded retry and completion reports, heartbeat timing.");
    return 0;
}
