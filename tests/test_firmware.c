// Runs the actual CAN owner and RX loops with simulated BLE, RTOS queues and CAN completions.
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <setjmp.h>
#include "stubs/sim.h"
#include "../firmware/main/board_pins.h"
#if CONFIG_IDF_TARGET_ESP32C5
#define CONFIG_IDF_TARGET_ESP32C5_VALUE 1
#else
#define CONFIG_IDF_TARGET_ESP32C5_VALUE 0
#endif
#include "../firmware/main/ble_bridge.h"
#include "../firmware/main/uart_bridge.h"
#include "../firmware/main/motor_guard.c"
static motor_guard_t sim_guard;
static void guard_command(unsigned op,unsigned token);
void uart_bridge_init(void){}
void device_settings_init(void){}
static bool simulated_uart;
bool uart_bridge_selected(void){return simulated_uart;}
void uart_bridge_stats(uart_bridge_stats_t *s){memset(s,0,sizeof(*s));}
void board_ui_start(void) {}
void board_ui_observe(const bridge_packet_t *packet) { (void)packet; }
#if CONFIG_IDF_TARGET_ESP32C5
void board_keys_init(void) {}
void board_status_led_activity(unsigned channel) {(void)channel;}
void board_status_led_alert(void) {}
#endif
esp_err_t board_can_prepare(void) {return ESP_OK;}
void board_status_led_init(void) {}
void board_status_led_update(bool connected,uint32_t rx_count,uint32_t tx_count,uint32_t now_ms)
{ (void)connected;(void)rx_count;(void)tx_count;(void)now_ms; }
// Additional CAN-owner scenario consumes frames with no App connection.
static bool simulated_dual;static unsigned dual_taken;
static unsigned dual_test_case,dual_test_flags,dual_generation_checks;
static uint32_t simulated_dual_generation=1;
static bool dual_completion_seen;
void dual_link_set_owner(TaskHandle_t owner) {(void)owner;}
void dual_link_can_rx(const uint8_t packet[20]) {(void)packet;}
bool dual_link_can_take(uint8_t packet[20]) {
 if(!simulated_dual||dual_taken>=(dual_test_case?1:3))return false;
 memset(packet,0,20);packet[0]=1;packet[1]=0x10;packet[2]=dual_taken;packet[3]=8;
 if(dual_test_case)packet[2]=dual_test_flags;
 wire_put_u32(packet+4,0x321+dual_taken);memset(packet+8,dual_taken+1,8);dual_taken++;return true;
}
bool dual_link_can_take_timed(uint8_t packet[20],uint32_t *created,uint32_t *generation) {
 if(!dual_link_can_take(packet))return false;
 *created=(uint32_t)(esp_timer_get_time()/1000)-(dual_test_case==29?90:0);
 *generation=simulated_dual_generation;return true;
}
uint32_t dual_link_generation(void) {
 if(dual_test_case==34&&dual_completion_seen&&++dual_generation_checks==3)simulated_dual_generation++;
 return simulated_dual_generation;
}
bool dual_link_connected(void) {return simulated_dual;}
bool network_dual_mode(void) {return simulated_dual;}
static uint32_t simulated_dual_drops,simulated_bridge_drops;
void dual_link_can_tx_failed(void) {simulated_dual_drops++;}
uint32_t dual_link_dropped(void) {return simulated_dual_drops;}
struct queue {size_t size;unsigned count,limit;uint8_t data[4096];};
static bool rx_task_test_active,rx_task_test_pressure,rx_task_test_fd;
static QueueHandle_t rx_task_test_queue;
static int64_t rx_task_test_clock_us,rx_task_test_segment_us;
static unsigned rx_task_test_next_frame,rx_task_test_seen_frames,rx_task_test_fragment;
static unsigned rx_task_test_receives,rx_task_test_blocks,rx_task_test_yields;
static unsigned rx_task_test_lower_progress[3];
static BaseType_t rx_task_test_receive(QueueHandle_t q,void *p,unsigned wait);
static void rx_task_test_delay(unsigned ticks);
static void rx_task_test_publish(const bridge_packet_t *packet);
static struct queue *allocated[8];static unsigned allocated_count;
QueueHandle_t xQueueCreate(unsigned n,size_t size){struct queue*q=calloc(1,sizeof(*q));q->size=size;q->limit=n;assert(n*size<=sizeof(q->data));allocated[allocated_count++]=q;return q;}
BaseType_t xQueueSend(QueueHandle_t q,const void*p,unsigned wait){if(q->count==q->limit)return 0;memcpy(q->data+q->count++*q->size,p,q->size);return 1;}
BaseType_t xQueueSendFromISR(QueueHandle_t q,const void*p,BaseType_t*w){return xQueueSend(q,p,0);}
BaseType_t xQueueReceive(QueueHandle_t q,void*p,unsigned wait){if(rx_task_test_active&&q==rx_task_test_queue)return rx_task_test_receive(q,p,wait);if(!q->count)return 0;memcpy(p,q->data,q->size);memmove(q->data,q->data+q->size,--q->count*q->size);return 1;}
void xQueueReset(QueueHandle_t q){q->count=0;}
BaseType_t xTaskCreate(void(*f)(void*),const char*n,unsigned s,void*a,unsigned p,void*h){return 1;}
static int last_poll_reason,last_poll_detail;
static int scenario,now_ms,tx_num,final_stage,final_count,rate_changes,driver_state;
static bool link_up,busy,stop_flag,timer_active;
static unsigned owner_priority;
static twai_event_callbacks_t driver_callbacks;static unsigned node_creates;
static unsigned can2_recoveries;
static const twai_frame_t *inflight;
static uint8_t snapshot[8];static uint32_t snapshot_id;static size_t snapshot_len;
static uint8_t last_data[8];static int last_tx_ms;
static uint32_t completed_tx_bits;
static bool receive_ready;
static twai_frame_header_t receive_header;
static bridge_packet_t emitted_load[8];
static unsigned emitted_load_count, raw_tx_events,raw_tx_success_events,raw_tx_failure_events,raw_tx_arbitration_events,raw_tx_cancelled_events,raw_query_events,tx_uart_logs;
static bridge_packet_t last_query_tx;
static bridge_packet_t query_acks[16];
static unsigned query_ack_count;
static void enqueue_query(unsigned type,unsigned id,unsigned hz,unsigned token){bridge_packet_t p={.bytes={1,type}};wire_put_u32(p.bytes+4,id);wire_put_u32(p.bytes+8,hz);wire_put_u32(p.bytes+16,token);assert(xQueueSend(allocated[3],&p,0));}
static jmp_buf done;
int64_t esp_timer_get_time(void){return rx_task_test_active?rx_task_test_clock_us:(int64_t)now_ms*1000;}
const char *esp_err_to_name(int e){return "simulation";}
void vTaskDelay(unsigned ms){
 if(rx_task_test_active){rx_task_test_delay(ms);return;}
 assert(owner_priority>5);
 now_ms+=ms;
 if(inflight){assert(inflight->header.id==snapshot_id);assert(inflight->buffer_len==snapshot_len);assert(!memcmp(inflight->buffer,snapshot,snapshot_len));if(!(scenario==16&&now_ms<400)&&!(scenario==40&&now_ms<600)){bool failed=((scenario==4||scenario==9)&&tx_num==2)||scenario==10||scenario==11||(scenario==12&&tx_num<4)||(scenario==38&&tx_num<3);
 if(dual_test_case){
  failed=dual_test_case==24?tx_num<3:true;
  dual_completion_seen=true;
  if(dual_test_case==30)simulated_dual_generation++;
  if(dual_test_case==31)simulated_dual=false;
  if(dual_test_case==33)simulated_uart=true;
 }
 if(failed&&driver_callbacks.on_error){twai_error_event_data_t error={0};if(dual_test_case){
 if(dual_test_case!=26&&dual_test_case!=28)error.err_flags.arb_lost=true;
 if(dual_test_case==26||dual_test_case==27)error.err_flags.ack_err=true;
 }else if(scenario==11||scenario==12)error.err_flags.arb_lost=true;else error.err_flags.ack_err=true;driver_callbacks.on_error((void*)1,&error,NULL);}
 if(!failed)completed_tx_bits+=snapshot_len==8?111:79;
 twai_tx_done_event_data_t e={.is_tx_success=!failed};inflight=NULL;driver_callbacks.on_tx_done((void*)1,&e,NULL);}}
 if(now_ms==100&&(scenario==2||scenario==8))link_up=false;
 if(now_ms==100&&scenario==3)stop_flag=true;
 if(scenario==36&&now_ms%100==0&&now_ms<500)guard_command(MOTOR_GUARD_OP_RENEW,0);
 if(scenario==36&&now_ms==500)link_up=false;
 if((scenario==37||scenario==38)&&now_ms==200)stop_flag=true;
 if(scenario==37||scenario==38){if(now_ms%100==0&&now_ms<200)guard_command(MOTOR_GUARD_OP_RENEW,0);}
 if(scenario==39&&now_ms==200)simulated_uart=true;
 if(scenario==40&&now_ms==100){bridge_packet_t s={.bytes={1,0x10,0,8}};wire_put_u32(s.bytes+4,0x321);assert(xQueueSend(allocated[2],&s,0));}
 if(scenario==41&&now_ms==200)simulated_uart=true;
 if(scenario==42&&now_ms%100==0)guard_command(MOTOR_GUARD_OP_RENEW,0);
 if(scenario==42&&now_ms==200)stop_flag=true; // late-consumed session stop after a fast reconnect
 if(scenario==41&&now_ms<200&&now_ms%100==0)guard_command(MOTOR_GUARD_OP_RENEW,0);
 if(scenario==35&&now_ms==300)for(unsigned i=0;i<3;i++){bridge_packet_t s={.bytes={1,0x10,0,8}};wire_put_u32(s.bytes+4,0x101);s.bytes[8]=0x7f;assert(xQueueSend(allocated[2],&s,0));}
 if(scenario==39&&now_ms<200&&now_ms%100==0)guard_command(MOTOR_GUARD_OP_RENEW,0);
 if(scenario==21){
  if(now_ms>=100&&now_ms<300){
   simulated_uart=true;
   receive_header=(twai_frame_header_t){.id=0x201,.dlc=8};receive_ready=true;driver_callbacks.on_rx_done((void*)1,NULL,NULL);
  }
  if(now_ms==100)enqueue_query(0x14,0x123,1000,0x511);
  if(now_ms>=300)simulated_uart=false;
 }
 if((scenario==13||scenario==14)&&now_ms%10==0){receive_header=(twai_frame_header_t){.id=0x201,.dlc=8};receive_ready=true;driver_callbacks.on_rx_done((void*)1,NULL,NULL);}
 if(scenario==14&&now_ms==400){bridge_packet_t rate={.bytes={1,0x12}};wire_put_u32(rate.bytes+4,500000);xQueueSend(allocated[2],&rate,0);}
 if(scenario==16){
  if(now_ms==100)enqueue_query(0x14,0x123,1000,0x112);
  if(now_ms==200)enqueue_query(0x14,0x456,100,0x113);
  if(now_ms==300)enqueue_query(0x15,0,0,0x114);
 }
 if(scenario==17){
  if(now_ms==50)driver_state=TWAI_ERROR_BUS_OFF;
  if(now_ms==100)enqueue_query(0x14,0x123,1000,0x201);
  if(now_ms==200)enqueue_query(0x14,0x123,0,0x202);
  if(now_ms==300)enqueue_query(0x15,0,0,0x203);
  if(now_ms==400)driver_state=TWAI_ERROR_ACTIVE;
  if(now_ms==500)enqueue_query(0x14,0x123,1000,0x204);
 }
 if(now_ms>=(scenario>=13?2300:1000))longjmp(done,1);
}
TaskHandle_t xTaskGetCurrentTaskHandle(void){return (void*)1;}
void vTaskPrioritySet(TaskHandle_t task,unsigned priority){assert(task==(void*)1&&priority==6);owner_priority=priority;}
void xTaskNotifyGive(TaskHandle_t t){}
void vTaskNotifyGiveFromISR(TaskHandle_t t,BaseType_t*w){}
unsigned ulTaskNotifyTake(BaseType_t clear,unsigned ms){vTaskDelay(timer_active?1:ms);return 0;}
int esp_timer_create(const esp_timer_create_args_t *a,esp_timer_handle_t *t){*t=(void*)1;return 0;}
int esp_timer_start_periodic(esp_timer_handle_t t,uint64_t us){assert(us==250);timer_active=true;return 0;}
int esp_timer_stop(esp_timer_handle_t t){timer_active=false;return 0;}
int twai_new_node_onchip(const twai_onchip_node_config_t*c,twai_node_handle_t*n){
#if CONFIG_IDF_TARGET_ESP32C5
 if((node_creates++&1)==0)assert(c->io_cfg.tx==3&&c->io_cfg.rx==4);else assert(c->io_cfg.tx==9&&c->io_cfg.rx==10);
#elif CONFIG_IDF_TARGET_ESP32S3
 assert(c->io_cfg.tx==4&&c->io_cfg.rx==5);
#else
 assert(c->io_cfg.tx==21&&c->io_cfg.rx==22);
#endif
 assert(c->bit_timing.bitrate==1000000);assert(c->clk_src==(CONFIG_IDF_TARGET_ESP32C5_VALUE ? TWAI_CLK_SRC_PLL_F80M : TWAI_CLK_SRC_APB));*n=(void*)(uintptr_t)(node_creates==2?2:1);return 0;}

int twai_node_register_event_callbacks(twai_node_handle_t n,const twai_event_callbacks_t*c,void*x){driver_callbacks=*c;return 0;}
int twai_node_enable(twai_node_handle_t n){driver_state=0;return 0;}
int twai_node_disable(twai_node_handle_t n){driver_state=3;return 0;}
int twai_node_reconfig_timing(twai_node_handle_t n,const twai_timing_advanced_config_t*t,const void*f){assert(driver_state==3);assert(t->brp==(scenario==14?8:4)&&t->tseg_1==15&&t->tseg_2==4);rate_changes++;return 0;}
int twai_node_get_info(twai_node_handle_t n,twai_node_status_t*s,void*x){
 memset(s,0,sizeof(*s));
 if(n==(void*)2)s->state=(scenario==17 && now_ms>=600 && now_ms<1600)||(scenario==41&&now_ms>=100&&now_ms<500)?TWAI_ERROR_BUS_OFF:TWAI_ERROR_ACTIVE;
 else s->state=driver_state;
 return 0;}
int twai_node_recover(twai_node_handle_t n){
 if(n==(void*)2){assert(scenario==17||scenario==41);can2_recoveries++;}
 else if(scenario!=17)driver_state=0;
 return 0;}
int twai_node_receive_from_isr(twai_node_handle_t n,twai_frame_t*f){if(!receive_ready)return 2;receive_ready=false;f->header=receive_header;return 0;}
int twai_node_transmit(twai_node_handle_t n,const twai_frame_t*f,int wait){assert(!inflight);assert(f->buffer_len<=8);snapshot_id=f->header.id;snapshot_len=f->buffer_len;memcpy(snapshot,f->buffer,f->buffer_len);memset(last_data,0,8);memcpy(last_data,f->buffer,f->buffer_len);tx_num++;last_tx_ms=now_ms;if(dual_test_case){assert(f->header.ide==!!(dual_test_flags&1)&&f->header.rtr==!!(dual_test_flags&2));}
 if(scenario==19||dual_test_case==32)return ESP_ERR_INVALID_STATE;inflight=f;return 0;}
void ble_bridge_init(QueueHandle_t q,QueueHandle_t queries){
 if(dual_test_case)return;
 if(scenario==22){bridge_packet_t rate={.bytes={1,0x12}};wire_put_u32(rate.bytes+4,1000000);wire_put_u32(rate.bytes+16,0x622);xQueueSend(q,&rate,0);stop_flag=true;return;}
 if(scenario==23){bridge_packet_t query={.bytes={1,0x14}};wire_put_u32(query.bytes+4,0x123);wire_put_u32(query.bytes+8,20);wire_put_u32(query.bytes+16,0x623);xQueueSend(queries,&query,0);stop_flag=true;return;}
 if(scenario>=35){motor_guard_init(&sim_guard);guard_command(MOTOR_GUARD_OP_ARM,0x700);return;}
 if(scenario==0||scenario==13||scenario==14||scenario==17||scenario==20)return;
 if(scenario>=7){bridge_packet_t c={.bytes={1,0x14}};wire_put_u32(c.bytes+4,scenario==19?0x456:0x123);wire_put_u32(c.bytes+8,1000);if(scenario==16)wire_put_u32(c.bytes+16,0x111);if(scenario==19)wire_put_u32(c.bytes+16,0x411);if(scenario==18){wire_put_u32(c.bytes+16,0x311);stop_flag=true;}xQueueSend(queries,&c,0);return;}
 bridge_packet_t p={.bytes={1,0x20,0x40,8}};wire_put_u32(p.bytes+4,0x200);p.bytes[9]=100;wire_put_u32(p.bytes+16,42);
 if(scenario==2){p.bytes[2]=0x80;wire_put_u32(p.bytes+4,0x201);p.bytes[3]=4;}
 if(scenario==5){p.bytes[1]=0x12;wire_put_u32(p.bytes+4,1000000);}
 xQueueSend(q,&p,0);busy=scenario!=5;
 if(scenario==6)stop_flag=true;
}
static unsigned rate_events,identity_events;
static bridge_packet_t last_published;
void ble_bridge_publish(const bridge_packet_t*p){
 if(rx_task_test_active){rx_task_test_publish(p);return;}
 last_published=*p;
 if(p->bytes[1]==28){identity_events++;
  assert(p->bytes[2]==2 && p->bytes[8]==2 && p->bytes[11]==1);
#if CONFIG_IDF_TARGET_ESP32C5
  assert(p->bytes[3]==3 && p->bytes[4]==2 && p->bytes[7]==2);
  assert(p->bytes[6]==(CONFIG_CAN_LOCAL_PORT==2?2:1));
#else
  assert(p->bytes[3]==2 && p->bytes[4]==1 && p->bytes[6]==1);
#endif
 }
 if(p->bytes[1]==14){rate_events++;assert(p->bytes[2]==0&&p->bytes[3]==0);assert(wire_u32(p->bytes+12)>=1000000);assert(wire_u32(p->bytes+16)==500000||wire_u32(p->bytes+16)==1000000);}
 if(p->bytes[1]==13){assert(emitted_load_count<8);emitted_load[emitted_load_count++]=*p;}
 if(p->bytes[1]==2||p->bytes[1]==3){
  // Cancelled (bits 6+7) never reached the bus: neither a failure nor arbitration.
  if(p->bytes[1]==3&&(p->bytes[2]&0xfc)==0xc0){raw_tx_cancelled_events++;assert(!(p->bytes[2]&0x20));return;}
  raw_tx_events++;if(p->bytes[1]==2)raw_tx_success_events++;else raw_tx_failure_events++;
  if(p->bytes[1]==3&&(p->bytes[2]&0x80))raw_tx_arbitration_events++;
  if(wire_u32(p->bytes+4)==0x7ff){
   uint16_t id=scenario==19?0x456:0x123;
   assert(p->bytes[3]==4&&(p->bytes[2]&3)==0&&wire_u32(p->bytes+16)==0);
   if(p->bytes[1]==2)assert(p->bytes[2]==0);
   assert(!memcmp(p->bytes+8,(uint8_t[]){id&255,id>>8,0xcc,0},4));
   assert(wire_u32(p->bytes+12)==0);last_query_tx=*p;raw_query_events++;
  }
 }
 if(p->bytes[1]==8){last_poll_reason=p->bytes[2];last_poll_detail=p->bytes[3];if(wire_u32(p->bytes+16)){assert(query_ack_count<16);query_acks[query_ack_count++]=*p;}}
 if(p->bytes[1]==6&&p->bytes[2]!=1){final_stage=p->bytes[2];final_count++;assert(wire_u32(p->bytes+16)==42);}
}
uint32_t ble_bridge_dropped(void){return simulated_bridge_drops;}
bool ble_bridge_connected(void){return link_up;}
unsigned ble_bridge_take_stop(void){bool v=stop_flag;stop_flag=false;return v?(scenario>=22&&scenario!=37&&scenario!=38?BLE_STOP_SESSION:BLE_STOP_EXPLICIT):0;}
void ble_bridge_set_motor_busy(bool value){busy=value;}
static unsigned guard_reports;static bridge_packet_t last_guard_report;
static int guard_report_ms;static unsigned guard_flushes,guard_done_reports;static bridge_packet_t last_guard_done;
static void guard_reports_drain(void){bridge_packet_t r;while(motor_guard_report(&sim_guard,r.bytes)){if(r.bytes[2]==MOTOR_GUARD_DONE){guard_done_reports++;last_guard_done=r;}else{guard_reports++;last_guard_report=r;guard_report_ms=now_ms;}}}
void ble_bridge_guard_poll(int64_t now,bool connected,bool *flush){motor_guard_check(&sim_guard,now,connected);*flush=motor_guard_take_flush(&sim_guard);guard_flushes+=*flush;guard_reports_drain();}
bool ble_bridge_guard_take(unsigned mask,motor_guard_frame_t *f){return motor_guard_take(&sim_guard,mask,f);}
void ble_bridge_guard_result(const motor_guard_frame_t *f,bool success){motor_guard_result(&sim_guard,f,success);guard_reports_drain();}
void ble_bridge_guard_trip(uint8_t reason){motor_guard_trip(&sim_guard,reason);}
bool ble_bridge_guard_pending_ready(unsigned mask){return motor_guard_pending_ready(&sim_guard,mask);}
static void guard_command(unsigned op,unsigned token){
 uint8_t p[20]={1,MOTOR_GUARD_COMMAND,op},reply[20];
 if(op==MOTOR_GUARD_OP_ARM){wire_put_u32(p+4,0x101);memset(p+8,0xff,7);p[15]=0xfd;}
 wire_put_u32(p+16,token);assert(motor_guard_command(&sim_guard,p,now_ms,!simulated_uart,reply));
 assert(reply[1]==MOTOR_GUARD_EVENT&&reply[2]==MOTOR_GUARD_OK&&wire_u32(reply+16)==token);}
#include "../firmware/main/feedback_poll.c"
#include "../firmware/main/can_rates.c"
#include "../firmware/main/can_load.c"
#undef ESP_LOGI
#define ESP_LOGI(tag,format,...) test_log(format)
static void test_log(const char *format){if(!strncmp(format,"TX ",3))tx_uart_logs++;}
#include "../firmware/main/can_demo.c"

static unsigned rx_task_test_current_frame,rx_task_test_last_frame;

static void rx_task_test_enqueue(void)
{
    unsigned frame=rx_task_test_next_frame++;
    rx_message_t message={.timestamp=1234+frame,.channel=1+frame%CAN_NODE_COUNT,
        .header={.id=0x500+frame,.dlc=rx_task_test_fd?15:8,.fdf=rx_task_test_fd}};
    for(unsigned i=0;i<sizeof(message.data);i++)message.data[i]=(uint8_t)(frame*13+i);
    assert(xQueueSend(rx_task_test_queue,&message,0)==pdTRUE);
}

static BaseType_t rx_task_test_receive(QueueHandle_t q,void *p,unsigned wait)
{
    // A missing fairness delay must fail the test instead of hanging forever.
    assert(++rx_task_test_receives<=200);
    if(!q->count){
        if(!wait)return pdFALSE;
        assert(wait==portMAX_DELAY);
        rx_task_test_blocks++;
        if(!rx_task_test_pressure&&rx_task_test_seen_frames==25)longjmp(done,1);
        rx_task_test_clock_us+=500000;
        rx_task_test_segment_us=0;
        for(unsigned i=0;i<3;i++)rx_task_test_lower_progress[i]++;
        rx_task_test_enqueue();
    }
    rx_task_test_clock_us+=1000;
    rx_task_test_segment_us+=1000;
    memcpy(p,q->data,q->size);
    memmove(q->data,q->data+q->size,--q->count*q->size);
    rx_message_t *message=p;
    rx_task_test_current_frame=message->header.id-0x500;
    // Keep the queue nonempty through the real task's processing and delay.
    if(rx_task_test_pressure)rx_task_test_enqueue();
    return pdTRUE;
}

static void rx_task_test_publish(const bridge_packet_t *packet)
{
    const uint8_t *p=packet->bytes;
    unsigned frame=rx_task_test_current_frame,channel=1+frame%CAN_NODE_COUNT;
    assert(!simulated_uart);
    assert(p[0]==1&&p[1]==(rx_task_test_fd?0x1d:1));
    assert(wire_u32(p+4)==0x500+frame&&wire_u32(p+16)==1234+frame);
    assert(p[2]==((rx_task_test_fd?4:0)|((channel-1)<<5)));
    assert(p[3]==(rx_task_test_fd?15:8));
    if(!rx_task_test_fragment&&rx_task_test_seen_frames)
        assert(frame==rx_task_test_last_frame+1);
    unsigned start=0,length=8,offset=8;
    if(rx_task_test_fd){
        assert(p[8]==rx_task_test_fragment&&p[9]==16&&p[10]==64&&p[11]==channel);
        start=4*rx_task_test_fragment;length=4;offset=12;
    }
    for(unsigned i=0;i<length;i++)assert(p[offset+i]==(uint8_t)(frame*13+start+i));
    rx_task_test_clock_us+=1000;
    rx_task_test_segment_us+=1000;
    if(++rx_task_test_fragment==(rx_task_test_fd?16:1)){
        rx_task_test_fragment=0;
        rx_task_test_last_frame=frame;
        rx_task_test_seen_frames++;
    }
}

static void rx_task_test_delay(unsigned ticks)
{
    assert(rx_task_test_pressure&&ticks==1&&rx_task_test_queue->count==1);
    assert(rx_task_test_fragment==0); // A yield cannot split an FD frame.
    assert(rx_task_test_segment_us<=(rx_task_test_fd?28000:12000));
    rx_task_test_yields++;
    for(unsigned i=0;i<3;i++)rx_task_test_lower_progress[i]++;
    if(rx_task_test_yields==1){
        // The UART skip path is also budgeted before restoring CAN reception.
        assert(simulated_uart&&rx_task_test_seen_frames==0);
        simulated_uart=false;
    }
    rx_task_test_clock_us+=10000;
    rx_task_test_segment_us=0;
    if(rx_task_test_yields==4)longjmp(done,1);
}

static void test_rx_task_fairness(void)
{
    // Run the actual infinite RX task, with RTOS queue/scheduler hooks only.
    // Two sustained-pressure cases cover classic frames and 64-byte FD frames.
    for(unsigned test=0;test<3;test++){
        rx_task_test_active=true;
        rx_task_test_pressure=test<2;rx_task_test_fd=test==1;
        simulated_uart=rx_task_test_pressure;
        rx_task_test_next_frame=rx_task_test_seen_frames=rx_task_test_fragment=0;
        rx_task_test_receives=rx_task_test_blocks=rx_task_test_yields=0;
        rx_task_test_clock_us=rx_task_test_segment_us=0;
        memset(rx_task_test_lower_progress,0,sizeof(rx_task_test_lower_progress));
        rx_queue=rx_task_test_queue=xQueueCreate(1,sizeof(rx_message_t));
        atomic_store(&rx_dropped,17);
        if(setjmp(done)==0)rx_task(NULL);
        assert(atomic_load(&rx_dropped)==17&&rx_task_test_fragment==0);
        if(rx_task_test_pressure){
            assert(rx_task_test_yields==4&&rx_task_test_seen_frames>0);
            assert(rx_task_test_blocks==1);
            for(unsigned i=0;i<3;i++)assert(rx_task_test_lower_progress[i]==5);
        }else{
            // Separate light-load bursts never accumulate a forced delay.
            assert(rx_task_test_yields==0&&rx_task_test_seen_frames==25);
            assert(rx_task_test_blocks==26);
        }
        rx_task_test_active=false;simulated_uart=false;
        for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
    }
    puts("PASS: real RX task yields one tick under continuous classic/FD pressure across UART-to-CAN, preserves frame/fragment order and drop counters, and resets its budget after blocking for light traffic.");
}

static void test_fd_assembly(void)
{
    bridge_packet_t first = {.bytes={1,0x1e,0x2c,8,0x23,1,0,0,0,2,8,2,1,2,3,4,19}};
    bridge_packet_t last = first;
    last.bytes[8] = 1;
    memcpy(last.bytes+12, (uint8_t[]){5,6,7,8}, 4);
    assert(!fd_accept_fragment(&first));
    const unsigned header_fields[] = {2,3,4,9,10,11,16};
    for (unsigned i=0; i<sizeof(header_fields)/sizeof(header_fields[0]); i++) {
        bridge_packet_t other = last;
        other.bytes[header_fields[i]] ^= 1;
        assert(!fd_accept_fragment(&other));
    }
    assert(fd_accept_fragment(&last));
    assert(!memcmp(fd_data,(uint8_t[]){1,2,3,4,5,6,7,8},8));
    assert(!fd_accept_fragment(&last));

    assert(!fd_accept_fragment(&first));
    bridge_packet_t next = first;
    next.bytes[16]++;
    assert(!fd_accept_fragment(&next));
    assert(!fd_accept_fragment(&last));
    last.bytes[16]++;
    assert(fd_accept_fragment(&last));
    first.bytes[3] = 9; first.bytes[9] = 3; first.bytes[10] = 12;
    assert(!fd_accept_fragment(&first));
    last = first;
    last.bytes[8] = 2;
    assert(!fd_accept_fragment(&last));
    first.bytes[9] = 1;
    assert(!fd_accept_fragment(&first));
    assert(!fd_accept_fragment(&last));
    for (unsigned dlc=0; dlc<=15; dlc++) {
        unsigned length=can_fd_len(dlc), parts=length ? (length+3)/4 : 1;
        first.bytes[3]=dlc; first.bytes[9]=parts; first.bytes[10]=length;
        for (unsigned index=0; index<parts; index++) {
            first.bytes[8]=index;
            assert(fd_accept_fragment(&first)==(index+1==parts));
        }
    }
    puts("FD assembly: complete once, request isolation, missing fragments and all DLCs PASS");
}

int main(void){
 test_rx_task_fairness();
 test_fd_assembly();
 uint32_t drop_counters[3];simulated_bridge_drops=17;atomic_store(&rx_dropped,23);simulated_dual_drops=29;
 can_monitor_drop_counters(drop_counters);
 assert(drop_counters[0]==17&&drop_counters[1]==23&&drop_counters[2]==29);
 assert(atomic_load(&rx_dropped)==23&&simulated_bridge_drops==17&&simulated_dual_drops==29);
 simulated_bridge_drops=simulated_dual_drops=0;atomic_store(&rx_dropped,0);
 for(scenario=0;scenario<=12;scenario++){
  last_poll_reason=last_poll_detail=0;now_ms=tx_num=final_stage=final_count=rate_changes=driver_state=0;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;tx_count=tx_failed=tx_arbitration=0;completed_tx_bits=0;
  raw_tx_events=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=query_ack_count=emitted_load_count=0;
  node_creates=0;if(setjmp(done)==0)app_main();
  if(scenario==0||scenario==5||scenario==6)assert(tx_num==0);
  if(scenario==1){assert(tx_num>=40&&tx_num<=51);assert(last_tx_ms<=510);assert(final_stage==2);assert(!memcmp(last_data,(uint8_t[8]){0},8));}
  if(scenario==2){assert(last_tx_ms<=110);assert(final_stage==3);assert(!memcmp(last_data,(uint8_t[]){255,255,255,255,255,255,255,253},8));}
  if(scenario==3){assert(last_tx_ms<=110);assert(final_stage==3);}
  if(scenario==4){assert(tx_num==3&&final_stage==4);}
  if(scenario>=1&&scenario<=4)assert(final_count==1&&!busy);
  if(scenario==5)assert(rate_changes==1);
  if(scenario==6)assert(!busy);
  if(scenario==7){assert(tx_num==1000);assert(snapshot_id==0x7ff&&snapshot_len==4);assert(!memcmp(last_data,(uint8_t[]){0x23,1,0xcc,0},4));}
  if(scenario==8)assert(tx_num==100&&last_tx_ms<100);
  if(scenario==9)assert(tx_num>900&&timer_active&&tx_failed==1);
  if(scenario==10)assert(tx_num==5&&!timer_active&&last_poll_reason==4&&last_poll_detail==POLL_ERR_ACK);
  if(scenario==11)assert(tx_num==32&&tx_arbitration==32&&tx_failed==0&&!timer_active&&last_poll_reason==4&&last_poll_detail==POLL_ERR_ARB);
  if(scenario==12)assert(tx_num>900&&timer_active&&tx_failed==0&&tx_arbitration==3);
  assert(raw_tx_success_events==tx_count&&raw_tx_failure_events==tx_failed+tx_arbitration&&raw_tx_arbitration_events==tx_arbitration);
  assert(raw_tx_events==tx_count+tx_failed+tx_arbitration);
  if(scenario>=7){assert(raw_query_events==raw_tx_events&&tx_uart_logs==0);}
  else assert(tx_uart_logs==raw_tx_events);
  if(scenario==10)assert(raw_tx_failure_events==5&&last_query_tx.bytes[1]==3&&last_query_tx.bytes[2]==4);
  if(scenario==11)assert(raw_tx_failure_events==32&&raw_tx_arbitration_events==32);
  bridge_packet_t load_packet;
  assert(can_load_snapshot(&bus_load,&load_packet,1000000));
  assert(wire_u32(load_packet.bytes+8)==completed_tx_bits);
  assert(wire_u32(load_packet.bytes+4)==0&&wire_u32(load_packet.bytes+12)==1000000);
  if(scenario==7)assert(wire_u32(load_packet.bytes+8)==79000&&(load_packet.bytes[2]|load_packet.bytes[3]<<8)==790);
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 }
 // Management commands must not wait for a hardware TX completion or recovery.
 for(scenario=16;scenario<=19;scenario++){
  now_ms=tx_num=rate_changes=driver_state=0;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
  completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
  tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
  node_creates=0;if(setjmp(done)==0)app_main();
  if(scenario==16){
   assert(query_ack_count==4&&tx_num==1&&!timer_active);
   for(unsigned i=0;i<4;i++)assert(wire_u32(query_acks[i].bytes+16)==0x111+i);
   assert(query_acks[0].bytes[2]==0&&query_acks[1].bytes[2]==0&&query_acks[2].bytes[2]==0&&query_acks[3].bytes[2]==1);
  }else if(scenario==17){
   assert(can2_recoveries==(CONFIG_IDF_TARGET_ESP32C5_VALUE?1:0));
   assert(query_ack_count==4&&tx_num>1000);
   for(unsigned i=0;i<4;i++)assert(wire_u32(query_acks[i].bytes+16)==0x201+i);
   assert(query_acks[0].bytes[2]==4&&query_acks[0].bytes[3]==POLL_ERR_BUS_OFF);
   assert(query_acks[1].bytes[2]==1&&query_acks[2].bytes[2]==1&&query_acks[3].bytes[2]==0);
  }else if(scenario==18)assert(query_ack_count==1&&wire_u32(query_acks[0].bytes+16)==0x311&&query_acks[0].bytes[2]==1&&tx_num==0);
  else{assert(query_ack_count==1&&wire_u32(query_acks[0].bytes+16)==0x411&&query_acks[0].bytes[2]==0);assert(tx_num==5&&tx_failed==5&&tx_count==0&&!timer_active&&last_poll_reason==4&&last_poll_detail==POLL_ERR_DRIVER);assert(raw_query_events==5&&raw_tx_failure_events==5&&raw_tx_success_events==0&&last_query_tx.bytes[1]==3&&last_query_tx.bytes[2]==0x40&&completed_tx_bits==0);}
  assert(raw_tx_events==tx_count+tx_failed+tx_arbitration&&raw_query_events==raw_tx_events&&tx_uart_logs==0);
  for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 }
 tx_count=tx_failed=tx_arbitration=0;
 count_tx(false,POLL_ERR_ARB);assert(tx_arbitration==1&&tx_failed==0);
 count_tx(false,POLL_ERR_ACK|POLL_ERR_ARB);assert(tx_arbitration==1&&tx_failed==1);
 count_tx(false,0);count_tx(false,POLL_ERR_DRIVER);count_tx(false,POLL_ERR_BIT);assert(tx_failed==4);
 count_tx(true,POLL_ERR_ARB|POLL_ERR_ACK);assert(tx_count==1&&tx_failed==4&&tx_arbitration==1);
 bridge_packet_t raw={.bytes={1,0x10,0,4}};report_tx(&raw,false,POLL_ERR_ARB,true);assert(last_published.bytes[1]==3&&last_published.bytes[2]==0x80&&tx_arbitration==2&&tx_failed==4);
 // Type 3 reasons encode real completion flags independently of EXT/RTR.
 const uint8_t errors[]={POLL_ERR_ACK,POLL_ERR_BIT,POLL_ERR_FORM,POLL_ERR_STUFF,POLL_ERR_DRIVER,POLL_ERR_ARB|POLL_ERR_ACK,POLL_ERR_ACK|POLL_ERR_BIT|POLL_ERR_FORM|POLL_ERR_STUFF|POLL_ERR_DRIVER,0,POLL_ERR_UNKNOWN,POLL_ERR_BUS_OFF,POLL_ERR_ARB};
 const uint8_t flags[]={4,8,16,32,64,4,0x7c,0,0,0,0x80};
 for(unsigned frame_flags=0;frame_flags<4;frame_flags++)for(unsigned i=0;i<sizeof(errors);i++){
  bridge_packet_t p={.bytes={1,0x10,0x20|frame_flags,8}};wire_put_u32(p.bytes+4,0x12345);wire_put_u32(p.bytes+16,0xabc);memcpy(p.bytes+8,(uint8_t[]){1,2,3,4,5,6,7,8},8);
  bridge_packet_t before=p;unsigned failures=tx_failed,arbitration=tx_arbitration,successes=tx_count;
  report_tx(&p,false,errors[i],false);
  assert(last_published.bytes[1]==3&&last_published.bytes[2]==(frame_flags|flags[i]));
  assert(!memcmp(&p,&before,sizeof(p)));
  assert(!memcmp(last_published.bytes+3,before.bytes+3,17)); // ID/DLC/data/token unchanged.
  assert(tx_failed==failures+(errors[i]!=POLL_ERR_ARB)&&tx_arbitration==arbitration+(errors[i]==POLL_ERR_ARB)&&tx_count==successes);
  report_tx(&p,true,errors[i],false);assert(last_published.bytes[1]==2&&last_published.bytes[2]==(0x20|frame_flags)&&tx_count==successes+1);
 }
 // RX estimates are counted at the ISR even when its software queue is full.
 rx_queue=xQueueCreate(1,sizeof(rx_message_t));can_load_reset(&bus_load,1000000,0);
 for(unsigned i=0;i<CAN_NODE_COUNT;i++)can_port_rx_reset(&port_rx_load[i],1000000,0);
 atomic_store(&rx_count,0);atomic_store(&rx_dropped,0);
 receive_header=(twai_frame_header_t){.id=0x201,.dlc=8};receive_ready=true;on_rx(NULL,NULL,(void *)(uintptr_t)1);
 receive_header.ide=true;receive_ready=true;on_rx(NULL,NULL,(void *)(uintptr_t)CAN_NODE_COUNT);
 receive_header.ide=false;receive_header.rtr=true;receive_ready=true;on_rx(NULL,NULL,(void *)(uintptr_t)CAN_NODE_COUNT);
 assert(atomic_load(&rx_count)==3&&atomic_load(&rx_dropped)==2);
 on_rx(NULL,NULL,(void *)(uintptr_t)CAN_NODE_COUNT);assert(atomic_load(&rx_count)==3); // Unread/failed RX is excluded.
#if CONFIG_IDF_TARGET_ESP32C5
 receive_header.fdf=true;receive_ready=true;on_rx(NULL,NULL,(void *)(uintptr_t)CAN_NODE_COUNT);
 assert(atomic_load(&rx_count)==4&&atomic_load(&rx_dropped)==3); // FD is retained for v2 fragmentation.
 receive_header.fdf=false;
#endif
 bridge_packet_t load_packet;assert(can_load_snapshot(&bus_load,&load_packet,1000000));
 assert(wire_u32(load_packet.bytes+4)==
#if CONFIG_IDF_TARGET_ESP32C5
        336
#else
        289
#endif
        &&wire_u32(load_packet.bytes+8)==0);

 assert(can_port_rx_snapshot(&port_rx_load[0],1,&load_packet,1000000));
#if CONFIG_IDF_TARGET_ESP32C5
 assert(wire_u32(load_packet.bytes+4)==111 && load_packet.bytes[3]==0);
 assert(can_port_rx_snapshot(&port_rx_load[1],2,&load_packet,1000000));
 assert(wire_u32(load_packet.bytes+4)==178 && load_packet.bytes[3]==1);
#else
 assert(wire_u32(load_packet.bytes+4)==289 && load_packet.bytes[3]==0);
#endif
 // Successful completion consumes an in-flight estimate once; failure consumes it without counting.
 can_load_reset(&bus_load,1000000,1000000);xQueueReset(tx_done_queue=xQueueCreate(1,sizeof(tx_result_t)));
 atomic_store(&inflight_frame_bits,131);twai_tx_done_event_data_t completion={.is_tx_success=true};
 on_tx(NULL,&completion,NULL);on_tx(NULL,&completion,NULL);
 atomic_store(&inflight_frame_bits,111);completion.is_tx_success=false;on_tx(NULL,&completion,NULL);
 assert(can_load_snapshot(&bus_load,&load_packet,2000000)&&wire_u32(load_packet.bytes+8)==131);
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 // Actual owner-loop emission: RX stays complete through queue loss, rate
 // change starts a new denominator; publishing query TX never counts it twice.
 for(scenario=13;scenario<=15;scenario++){
  now_ms=tx_num=rate_changes=driver_state=0;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
  completed_tx_bits=emitted_load_count=raw_tx_events=0;
  tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
  atomic_store(&rx_count,0);atomic_store(&rx_dropped,0);
  node_creates=0;if(setjmp(done)==0)app_main();
  assert(emitted_load_count==(scenario==14?1:2));
  for(unsigned i=0;i<emitted_load_count;i++){
   bridge_packet_t *p=&emitted_load[i];assert(wire_u32(p->bytes+12)==1000000);
   if(scenario==15){assert(wire_u32(p->bytes+4)==0&&wire_u32(p->bytes+8)==79000&&(p->bytes[2]|p->bytes[3]<<8)==790);}
   else{assert(wire_u32(p->bytes+4)==11100&&wire_u32(p->bytes+8)==0&&(p->bytes[2]|p->bytes[3]<<8)==(scenario==14?222:111));}
   assert(wire_u32(p->bytes+16)==(scenario==14?500000:1000000));
  }
  if(scenario==15)assert(raw_tx_events==tx_count&&raw_tx_events==2299&&raw_query_events==raw_tx_events&&tx_num==2300&&tx_uart_logs==0);
  else assert(atomic_load(&rx_dropped)>0&&atomic_load(&rx_count)==230);
  if(scenario==14)assert(rate_changes==1);
  for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 }
 // Receive peer frames while BLE is disconnected; keep the same CAN owner and TX buffer lifetime.
 scenario=20;simulated_dual=true;dual_taken=0;link_up=false;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
 now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
 tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
 node_creates=0;if(setjmp(done)==0)app_main();
 assert(dual_taken==3&&tx_num==3&&tx_count==3&&tx_failed==0&&tx_uart_logs==0&&!timer_active);
 assert(snapshot_id==0x323&&snapshot_len==8);
 simulated_dual=false;for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 puts("PASS: dual CAN forwarding uses the real owner loop with App disconnected, preserving frame lifetime and completion accounting.");
 // Switching an active CAN query to UART stops TX/RX and cancels queued requests.
 scenario=21;simulated_uart=false;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
 now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
 tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
 atomic_store(&rx_count,0);atomic_store(&rx_dropped,0);
 node_creates=0;if(setjmp(done)==0)app_main();
 assert(tx_num==100&&last_tx_ms<100&&!timer_active&&atomic_load(&rx_count)==0);
 assert(query_ack_count==1&&wire_u32(query_acks[0].bytes+16)==0x511&&query_acks[0].bytes[2]==1);
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 puts("PASS: UART selection stops active CAN queries, rejects queued enables, drains CAN ISR without forwarding and never resumes queries automatically.");
 scenario=22;simulated_uart=false;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
 now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
 tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
 node_creates=0;if(setjmp(done)==0)app_main();
 assert(rate_changes==1&&tx_num==0);
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 puts("PASS: delayed session-stop cleanup preserves the first newly admitted bitrate command; explicit stop still cancels queues.");
 scenario=23;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
 now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
 tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
 node_creates=0;if(setjmp(done)==0)app_main();
 assert(tx_num>=40&&tx_num<=47&&query_ack_count==1&&query_acks[0].bytes[2]==0&&wire_u32(query_acks[0].bytes+16)==0x623);
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 puts("PASS: first status-query lease after session reset survives delayed owner cleanup.");
 // Exercise the real owner, completion ISR and mutable TX buffer, not only
 // the retry policy helper. Only pure, known arbitration failures may replay.
 for(unsigned flags=0;flags<4;flags++)for(unsigned test=24;test<=34;test++){
  scenario=dual_test_case=test;dual_test_flags=flags;dual_generation_checks=0;dual_completion_seen=false;
  simulated_dual_generation=7;simulated_dual_drops=0;simulated_dual=true;simulated_uart=false;dual_taken=0;
  link_up=false;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;
  now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;
  tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_query_events=tx_uart_logs=0;
  node_creates=0;if(setjmp(done)==0)app_main();
  assert(dual_taken==1&&tx_uart_logs==0&&!timer_active);
  if(test==24)assert(tx_num==3&&tx_count==1&&tx_arbitration==2&&simulated_dual_drops==0);
  else if(test==25)assert(tx_num==3&&tx_count==0&&tx_arbitration==3&&simulated_dual_drops==1);
  else assert(tx_num==1&&tx_count==0&&simulated_dual_drops==1);
  for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 }
 dual_test_case=0;simulated_dual=false;simulated_uart=false;
 puts("PASS: real CAN owner bounded arbitration retry, STD/EXT/RTR lifetime, terminal accounting, mixed/unknown/ACK/driver no replay, original expiry, generation and UART/disconnect cancellation.");
 // Developer-mode motor guard: stop frames on lease timeout, link loss,
 // explicit stop (with bounded TX retry) and UART selection.
 for(scenario=35;scenario<=41;scenario++){
  link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;simulated_uart=false;guard_report_ms=-1;
  now_ms=tx_num=rate_changes=driver_state=0;completed_tx_bits=emitted_load_count=raw_tx_events=query_ack_count=0;guard_reports=guard_flushes=guard_done_reports=0;
  tx_count=tx_failed=tx_arbitration=raw_tx_success_events=raw_tx_failure_events=raw_tx_arbitration_events=raw_tx_cancelled_events=raw_query_events=tx_uart_logs=0;
  node_creates=0;if(setjmp(done)==0)app_main();
  // 40: lease expires while an unrelated TX is held until 600 ms. 41: CAN2 bus-off while UART is selected.
  const unsigned expected_ms[]={300,500,200,200,200,600,200},reasons[]={MOTOR_GUARD_REASON_TIMEOUT,MOTOR_GUARD_REASON_LINK,MOTOR_GUARD_REASON_STOP,MOTOR_GUARD_REASON_STOP,MOTOR_GUARD_REASON_UART,MOTOR_GUARD_REASON_TIMEOUT,MOTOR_GUARD_REASON_UART};
  unsigned index=scenario-35;
  assert(tx_num==(scenario==38||scenario==40?(scenario==38?3:2):1)&&snapshot_id==0x101&&snapshot_len==8);
  if(scenario==40)assert(guard_report_ms>=300&&guard_report_ms<=310); // tripped while the other TX was outstanding
  assert(!memcmp(last_data,(uint8_t[]){255,255,255,255,255,255,255,253},8));
  assert(last_tx_ms>=(int)expected_ms[index]&&last_tx_ms<=(int)expected_ms[index]+(scenario==38?40:10));
  assert(guard_reports==1&&last_guard_report.bytes[2]==MOTOR_GUARD_TRIPPED&&last_guard_report.bytes[4]==reasons[index]);
  assert(!motor_guard_armed(&sim_guard)&&!motor_guard_busy(&sim_guard));
  assert(guard_done_reports==1&&last_guard_done.bytes[4]==reasons[index]&&last_guard_done.bytes[6]==1&&last_guard_done.bytes[7]==0);
  if(scenario==38)assert(tx_failed==2&&tx_count==1);
  assert(guard_flushes==1);
  if(scenario==41)assert(can2_recoveries>=(CONFIG_IDF_TARGET_ESP32C5_VALUE?1:0));
  // Queued setpoints are discarded, never sent after the stop, and reported
  // as cancelled: not TX failures, not counted in the failure counter.
  if(scenario==35)assert(raw_tx_cancelled_events==3&&raw_tx_failure_events==0&&tx_failed==0&&tx_count==1);
  else assert(raw_tx_cancelled_events==0);
  for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 }
 // 42: a session-reset stop consumed late by the owner never trips a guard
 // the new session armed (the reset tripped the old one synchronously).
 scenario=42;link_up=true;timer_active=false;busy=false;stop_flag=false;inflight=NULL;receive_ready=false;simulated_uart=false;
 now_ms=tx_num=rate_changes=driver_state=0;guard_reports=guard_flushes=guard_done_reports=0;
 node_creates=0;if(setjmp(done)==0)app_main();
 assert(tx_num==0&&guard_reports==0&&guard_flushes==0&&motor_guard_armed(&sim_guard));
 for(unsigned i=0;i<allocated_count;i++)free(allocated[i]);allocated_count=0;
 simulated_uart=false;
 puts("PASS: motor guard sends the armed stop frame on lease timeout, link loss, explicit stop (bounded retry) and UART selection, ahead of other TX, discarding setpoints queued before the trip; lease expiry is independent of an outstanding TX and a bus-off on the other port cannot hold the stop frame when UART is selected.");
 assert(rate_events>0 && identity_events>0);
 puts("PASS: actual firmware owner loop: boot silence, bounded pulse, disconnect stop, explicit stop, TX failure abort, bitrate timing, queued pulse cancellation, TX buffer lifetime, 1000 Hz polling payload/pacing, polling disconnect and TX failure; device-timed rate publication.");
 puts("PASS: CAN load owner integration: all successful TX origins, no duplicate/failed TX, queue-full RX, periodic wire events, rate-change window and real query TX telemetry without UART flood.");
 puts("PASS: query management while TX held, original-token ACKs, stop before late TX, recovery rejection/stop/resume and queued enable cancellation.");
 puts("PASS: query TX success, ACK/arbitration failures and driver rejection payloads, exactly-once counters and unchanged load estimates.");
 puts("PASS: type3 real ACK/BIT/FORM/STUFF/DRIVER reasons, mixed errors, unknown/unavailable, pure arbitration and EXT/RTR preservation; success clears stale reason bits.");
}
