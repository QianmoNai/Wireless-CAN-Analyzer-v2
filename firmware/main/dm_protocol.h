#pragma once
#include <stdbool.h>
#include <stdint.h>

// Same classification policy as motors.js. No sends and no automatic limits.
#define DM_PARAM_CAPACITY 16
#define DM_PARAM_WINDOW_MS 1000
typedef struct {
 uint16_t slave; uint8_t port, op, rid; int64_t at; bool used;
} dm_parameter_request_t;
typedef struct { dm_parameter_request_t entries[DM_PARAM_CAPACITY]; } dm_parameter_tracker_t;
typedef enum { DM_IGNORE, DM_STATUS, DM_AMBIGUOUS, DM_PARAMETER, DM_INVALID_PARAMETER } dm_frame_kind_t;

static inline bool dm_parameter_header(const uint8_t *d,unsigned len) {
 return len>=4&&(d[2]==0x33||d[2]==0x55||(d[2]==0xaa&&d[3]<=1));
}
static inline void dm_observe_parameter(dm_parameter_tracker_t *t,unsigned port,uint32_t id,const uint8_t *d,unsigned len,int64_t now) {
 if(id!=0x7ff||!dm_parameter_header(d,len)||!((d[2]==0x33&&(len==4||len==8))||(d[2]!=0x33&&len==8)))return;
 unsigned slave=d[0]|(unsigned)d[1]<<8;
 if(!slave||slave>0x7fe)return;
 // Compact in insertion order so equal timestamps have the same eviction
 // behavior as JS. Retain replies until expiry to quarantine duplicates.
 unsigned n=0;
 for(unsigned i=0;i<DM_PARAM_CAPACITY;i++){
  dm_parameter_request_t e=t->entries[i];
  if(e.used&&now>=e.at&&now-e.at<=DM_PARAM_WINDOW_MS&&!(e.port==port&&e.slave==slave&&e.op==d[2]&&e.rid==d[3]))t->entries[n++]=e;
 }
 if(n==DM_PARAM_CAPACITY){for(unsigned i=1;i<n;i++)t->entries[i-1]=t->entries[i];n--;}
 t->entries[n++]=(dm_parameter_request_t){.slave=slave,.port=port,.op=d[2],.rid=d[3],.at=now,.used=true};
 for(unsigned i=n;i<DM_PARAM_CAPACITY;i++)t->entries[i].used=false;
}
static inline dm_frame_kind_t dm_classify(const dm_parameter_tracker_t *t,unsigned port,unsigned slave,uint32_t master,uint32_t id,const uint8_t *d,unsigned len,int64_t now) {
 if(id!=master||len!=8)return DM_IGNORE;
 if((d[0]|(unsigned)d[1]<<8)==slave&&dm_parameter_header(d,len)){
  bool correlated=false;
  for(unsigned i=0;i<DM_PARAM_CAPACITY;i++){
   const dm_parameter_request_t *e=&t->entries[i];
   if(e->used&&e->port==port&&e->slave==slave&&e->op==d[2]&&e->rid==d[3]&&now>=e->at&&now-e->at<=DM_PARAM_WINDOW_MS){correlated=true;break;}
  }
  bool mode=d[3]==0x0a&&(d[2]==0x33||d[2]==0x55);
  uint32_t value=(uint32_t)d[4]|(uint32_t)d[5]<<8|(uint32_t)d[6]<<16|(uint32_t)d[7]<<24;
  if(correlated)return mode&&(value<1||value>4)?DM_INVALID_PARAMETER:DM_PARAMETER;
  if(!mode||(value>=1&&value<=4))return DM_AMBIGUOUS;
 }
 return (d[0]&15)==(slave&15)?DM_STATUS:DM_IGNORE;
}
