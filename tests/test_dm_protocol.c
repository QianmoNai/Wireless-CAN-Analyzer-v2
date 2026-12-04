// Host-only stream probe: Node drives the same scenarios through real C/JS.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "home_status.h"
int main(void){
 home_status_t s={0};
 unsigned reset,kind,port,id,slave,master,len,flags,d[8];long long now;
 while(scanf("%u %u %u %u %u %u %u %u %lld",&reset,&kind,&port,&id,&slave,&master,&len,&flags,&now)==9){
  bridge_packet_t p={.bytes={1,kind,flags|((port-1)<<5),len}};
  for(unsigned i=0;i<8;i++){assert(scanf("%u",&d[i])==1);p.bytes[8+i]=d[i];}
  wire_put_u32(p.bytes+4,id);
  if(reset)memset(&s,0,sizeof(s));
  s.count=1;s.mode=2;s.sample_hz=1000;s.motors[0].id=slave;s.motors[0].feedback=master;s.motors[0].family=1;
  unsigned before=s.received;
  home_observe(&s,&p,now);
  dm_frame_kind_t classification=dm_classify(&s.dm_parameters,port,slave,master,id,p.bytes+8,len,now);
  assert((s.received!=before)==(kind==1&&!(flags&3)&&classification==DM_STATUS));
  if(s.received==before)assert(!s.dirty);
  printf("%u %u %u %lld %u\n",classification,s.received,s.motors[0].temperature,(long long)s.motors[0].last,s.motors[0].seen);
  s.dirty=false;
 }
 return 0;
}
