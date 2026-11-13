#pragma once
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
typedef void *rmt_channel_handle_t;
typedef void *rmt_encoder_handle_t;
typedef struct {uint16_t duration0,level0,duration1,level1;} rmt_symbol_word_t;
typedef struct {int gpio_num,clk_src,resolution_hz,mem_block_symbols,trans_queue_depth;} rmt_tx_channel_config_t;
typedef struct {int loop_count;} rmt_transmit_config_t;
#define RMT_CLK_SRC_DEFAULT 0
esp_err_t rmt_new_tx_channel(const rmt_tx_channel_config_t*,rmt_channel_handle_t*);
esp_err_t rmt_del_channel(rmt_channel_handle_t);
esp_err_t rmt_enable(rmt_channel_handle_t);
esp_err_t rmt_transmit(rmt_channel_handle_t,rmt_encoder_handle_t,const void*,size_t,const rmt_transmit_config_t*);
esp_err_t rmt_tx_wait_all_done(rmt_channel_handle_t,int);
