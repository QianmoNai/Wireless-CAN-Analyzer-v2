"""Run production local-clear admission/completion with NVS/radio/BLE doubles."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root/'firmware/main/network_link.c').read_text()

def block(marker):
    start = source.index(marker)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if not depth:
            return source[start:end+1]
    raise AssertionError(marker)

fixture = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>
#include <stdio.h>
#define ESP_OK 0
#define portMAX_DELAY 0
#define BOARD_FEEDBACK_CLEAR 2
#define BOARD_FEEDBACK_ERROR 3
static atomic_bool started,local_clear_pending,online,linked;
static atomic_uint station_ip,network_epoch;
static bool busy,credentials_ok,wifi_ok,bonds_ok;
static int lock,assembly,held;
static uint8_t saved[12];
static unsigned keep_until,beeps,bond_calls,clears,feedback,state,error;
static void xSemaphoreTake(int l,unsigned wait){(void)l;(void)wait;assert(!held);held=1;}
static void xSemaphoreGive(int l){(void)l;assert(held);held=0;}
static int save_credentials(void*p){assert(!p&&!held);clears++;return wifi_ok?0:1;}
static void network_assembly_reset(int*a){assert(held);*a=0;}
static void esp_wifi_disconnect(void){}
static void ble_bridge_reset_session(void){}
static bool ble_bridge_pairing_local(unsigned op){assert(op==3&&!held);bond_calls++;return bonds_ok;}
static void set_status(unsigned s,unsigned e){state=s;error=e;}
static void board_status_led_feedback(unsigned f){feedback=f;beeps++;}
'''
fixture += block('bool network_factory_clear_local(')
fixture += '\nstatic void step(void){\n' + block('if(atomic_exchange(&local_clear_pending,false))') + '\n}\n'
fixture += r'''
int main(void){
 assert(!network_factory_clear_local());started=true;busy=true;
 assert(!network_factory_clear_local());busy=false;
 for(unsigned failures=0;failures<4;failures++){
  wifi_ok=!(failures&1);bonds_ok=!(failures&2);credentials_ok=true;keep_until=77;
  memset(saved,0x5a,sizeof(saved));assembly=1;online=linked=true;station_ip=1;
  unsigned before=beeps,bc=bond_calls,sc=clears;
  assert(network_factory_clear_local());assert(busy&&local_clear_pending);
  assert(!network_factory_clear_local());assert(beeps==before);
  step();assert(!busy&&!local_clear_pending&&beeps==before+1&&bond_calls==bc+1&&clears==sc+1);
  assert(feedback==(failures?BOARD_FEEDBACK_ERROR:BOARD_FEEDBACK_CLEAR));
  if(wifi_ok){assert(!credentials_ok&&!keep_until&&!saved[0]&&!assembly&&!online&&!station_ip&&!linked&&!state&&!error);}
  else {assert(credentials_ok&&saved[0]==0x5a&&state==4&&error==5);}
  step();assert(beeps==before+1&&bond_calls==bc+1); // no repeated erasure
 }
 puts("Local clear: busy/start admission, deferred dual completion, both NVS/BLE failures, partial failure and no replay PASS");
}
'''
with tempfile.TemporaryDirectory(prefix='mini-clear-') as directory:
    path = Path(directory)
    (path/'test.c').write_text(fixture)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(path/'test.c'),'-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
