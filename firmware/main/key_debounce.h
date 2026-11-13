#pragma once
#include <stdbool.h>
#include <stdint.h>
enum { KEY_NONE, KEY_SHORT, KEY_LONG };
typedef struct {
    bool raw, down, armed, fired;
    uint32_t changed_at, pressed_at;
} key_debounce_t;
// Zero-initialized state suppresses a button held at boot until stable release.
// All differences are unsigned, including across the millisecond clock wrap.
static inline unsigned key_debounce_step(key_debounce_t *k,bool down,uint32_t now,uint32_t long_ms) {
    if(down!=k->raw){k->raw=down;k->changed_at=now;}
    if(now-k->changed_at<30)return KEY_NONE;
    if(!k->armed){if(!down){k->armed=true;k->down=false;}return KEY_NONE;}
    if(down!=k->down){
        k->down=down;
        if(down){k->pressed_at=now;k->fired=false;}
        else {bool short_press=!k->fired;k->fired=false;return short_press?KEY_SHORT:KEY_NONE;}
    }
    if(k->down&&!k->fired&&now-k->pressed_at>=long_ms){k->fired=true;return KEY_LONG;}
    return KEY_NONE;
}
