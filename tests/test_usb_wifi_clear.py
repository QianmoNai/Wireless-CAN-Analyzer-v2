"""Run USB Wi-Fi clear admission/completion against native NVS/radio doubles."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'firmware/main/network_link.c').read_text()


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
#include "network_protocol.h"
#define ESP_OK 0
#define portMAX_DELAY 0
#define pdTRUE 1
#define pdMS_TO_TICKS(n) (n)
typedef struct { uint8_t op; bool physical_usb; network_credentials_t credentials; } request_t;
static atomic_bool started=true,identity_ready=true,local_clear_pending;
static atomic_bool apply_pending,apply_acknowledged,radio_on,online,linked;
static atomic_uint station_ip,network_epoch;
static network_credentials_t saved;
static network_assembly_t assembly;
static bool busy,credentials_ok=true,nvs_ok=true,queued;
static unsigned mode=4,keep_until=99;
static uint8_t state=2,error_code;
static uint32_t usb_clear_completed;
static int lock=1,requests=2,held;
static unsigned clears,radio_stops,radio_disconnects,bridge_resets,delays;
static request_t pending;
static bool network_usb_mode(void){return mode==4;}
static bool network_dual_mode(void){return mode==2||mode==3;}
static uint32_t millis(void){return 10;}
static void xSemaphoreTake(int l,unsigned wait){assert(l==lock);(void)wait;assert(!held);held=1;}
static void xSemaphoreGive(int l){assert(l==lock&&held);held=0;}
static int xQueueSend(int q,const void *r,unsigned wait){assert(q==requests&&held);(void)wait;if(queued)return 0;pending=*(const request_t*)r;queued=true;return pdTRUE;}
static int xQueueReceive(int q,void *r,unsigned wait){assert(q==requests&&!held&&!wait);if(!queued)return 0;*(request_t*)r=pending;memset(&pending,0,sizeof(pending));queued=false;return pdTRUE;}
static int save_credentials(const network_credentials_t *c){assert(!held&&!c);clears++;return nvs_ok?ESP_OK:1;}
static void esp_wifi_disconnect(void){assert(!held);radio_disconnects++;}
static void esp_wifi_stop(void){assert(!held);radio_stops++;}
static void board_status_led_network(unsigned s){(void)s;}
static void set_status(uint8_t s,uint8_t e){assert(!held);state=s;error_code=e;}
static void vTaskDelay(unsigned delay){assert(delay==50);delays++;}
static void dual_zero(void *p,size_t n){memset(p,0,n);}
static void ble_bridge_reset_session(void){bridge_resets++;}
static void wire_put_u32(uint8_t *p,uint32_t n){memcpy(p,&n,4);}
struct in_addr {uint32_t s_addr;};
'''
fixture += block('static int network_config_write_impl(')
fixture += '\n' + block('void network_usb_status(')
fixture += '\n' + block('static void clear_station_credentials(')
fixture += '\n' + block('static void finish_config_request(')
fixture += '\nstatic void usb_step(void){request_t r;unsigned wanted=4;for(unsigned once=0;once<1;once++){\n'
fixture += block('if(wanted==4)') + '\n}}\n'
# Reuse the production mode-change guards. This is the interval in which the
# manager was waiting in a non-USB mode when USB submitted its CLEAR request.
fixture += '\nstatic void raced_step(void){request_t r;assert(xQueueReceive(requests,&r,0)==pdTRUE);for(unsigned once=0;once<1;once++){\n'
fixture += block('if(network_dual_mode()||(network_usb_mode()&&r.op!=NET_CLEAR))')
fixture += '\n' + block('if(!network_usb_mode()){atomic_fetch_add(&network_epoch')
fixture += '\nassert(r.op==NET_CLEAR);clear_station_credentials(&credentials_ok,&keep_until);finish_config_request(&r,false);}}\n'
fixture += r'''
static unsigned session_id=77,data_mode=1,baud=230400;
static void prepare(bool success){
 assert(!queued&&!held);nvs_ok=success;mode=4;busy=false;state=2;error_code=0;
 credentials_ok=true;keep_until=99;memset(&saved,0x5a,sizeof(saved));
 memset(&assembly,0x5a,sizeof(assembly));radio_on=false;online=false;station_ip=0;
}
static void assert_session(void){assert(session_id==77&&data_mode==1&&baud==230400&&!bridge_resets&&!network_epoch);}
int main(void){
 uint8_t clear[20]={NET_CLEAR},status[20]={NET_STATUS},reply[20];
 // Status and unsupported radio operations never manufacture a busy clear.
 prepare(true);assert(!network_config_write_impl(status,true)&&!queued&&!busy);
 for(unsigned op=NET_RETIRED_SCAN;op<=NET_APPLY;op++){
  uint8_t p[20]={(uint8_t)op};assert(network_config_write_impl(p,true)==3&&!queued&&!busy);
 }
 // Device scanning is retired (the host scans): BLE SCAN / SCAN_PAGE are
 // rejected as invalid (permanent 19, never the retryable busy 17), idle or
 // busy, without queueing radio work or changing status.
 mode=0;
 for(unsigned combo=0;combo<4;combo++){
  bool was_busy=combo&1,was_clearing=combo&2;
  for(unsigned i=0;i<2;i++){
   busy=was_busy;local_clear_pending=was_clearing;state=2;error_code=0;
   uint8_t p[20]={(uint8_t)(i?NET_RETIRED_SCAN_PAGE:NET_RETIRED_SCAN),0,3};
   assert(network_config_write_impl(p,false)==19&&!queued&&!held);
   assert(busy==was_busy&&local_clear_pending==was_clearing&&state==2&&!error_code);
  }
 }
 busy=false;local_clear_pending=false;mode=4;
 assert(network_config_write_impl(clear,false)==3); // Wrong transport cannot claim USB.
 network_usb_status(reply,122);assert(reply[5]==1&&!reply[6]&&!reply[7]);
 assert(!memcmp(reply+12,&usb_clear_completed,4));
 for(unsigned failure=0;failure<2;failure++){
  prepare(!failure);unsigned before=clears;uint32_t completed=usb_clear_completed;
  assert(network_config_write_impl(clear,true)==0&&queued&&busy);
  assert(network_config_write_impl(clear,true)==17&&clears==before);
  network_usb_status(reply,123);assert(reply[1]==23&&reply[4]==1&&reply[5]==1);
  assert(!memcmp(reply+12,&completed,4));
  usb_step();assert(!queued&&!busy&&clears==before+1);assert_session();
  network_usb_status(reply,124);assert(reply[1]==23&&!reply[4]&&reply[5]==1);
  assert(usb_clear_completed==completed+1&&!memcmp(reply+12,&usb_clear_completed,4));
  if(!failure){assert(!credentials_ok&&!keep_until&&!saved.ssid_len&&!assembly.active&&!reply[2]&&!reply[3]);}
  else{assert(credentials_ok&&keep_until==99&&saved.ssid_len==0x5a&&reply[2]==5&&reply[3]==4);}
  usb_step();assert(clears==before+1&&usb_clear_completed==completed+1); // No replay on polls/idle.
 }
 // A radio request queued before selecting USB is rejected and scrubbed.
 prepare(true);pending=(request_t){.op=NET_APPLY};queued=busy=true;
 apply_pending=apply_acknowledged=true;memset(&pending.credentials,0x5a,sizeof(pending.credentials));
 unsigned before=clears;uint32_t completed=usb_clear_completed;
 usb_step();assert(!queued&&!busy&&clears==before&&!apply_pending&&!apply_acknowledged&&state==4&&error_code==9&&usb_clear_completed==completed);assert_session();
 // USB was selected while manager waited on the non-USB queue path.
 prepare(true);assert(network_config_write_impl(clear,true)==0);raced_step();
 assert(!busy&&!credentials_ok&&!saved.ssid_len&&usb_clear_completed==completed+1);assert_session();
 // BLE CLEAR completion is not evidence of a USB request, even after a mode change.
 prepare(true);pending=(request_t){.op=NET_CLEAR};queued=busy=true;completed=usb_clear_completed;
 usb_step();assert(!busy&&!credentials_ok&&usb_clear_completed==completed);assert_session();
 // The receipt counter follows uint32 wrap while still being a new completion.
 prepare(false);usb_clear_completed=UINT32_MAX;
 assert(network_config_write_impl(clear,true)==0);usb_step();assert(!usb_clear_completed&&state==4&&error_code==5);assert_session();
 // Stop an old radio once, while CLEAR still completes and leaves USB intact.
 prepare(true);radio_on=true;assert(network_config_write_impl(clear,true)==0);
 unsigned stops=radio_stops;usb_step();assert(!radio_on&&radio_stops==stops+1&&!busy);assert_session();
 assert(delays&&radio_disconnects);
 puts("USB Wi-Fi clear: retired device scan rejected, NVS completion receipts, failed-save preservation, mode-change race, counter wrap and retained data session PASS");
}
'''
with tempfile.TemporaryDirectory(prefix='usb-wifi-clear-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(fixture)
    binary = path / ('test.exe' if __import__('os').name == 'nt' else 'test')
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(root / 'firmware/main'), str(path / 'test.c'),
                    str(root / 'firmware/main/network_protocol.c'), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
