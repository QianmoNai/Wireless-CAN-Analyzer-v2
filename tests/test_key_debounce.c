#include <assert.h>
#include <stdio.h>
#include "key_debounce.h"
int main(void){
 key_debounce_t k={0};
 assert(!key_debounce_step(&k,true,0,2000));
 assert(!key_debounce_step(&k,true,5000,2000)); // boot hold is disarmed
 assert(!key_debounce_step(&k,false,5010,2000));
 assert(!key_debounce_step(&k,false,5040,2000));
 assert(!key_debounce_step(&k,true,5050,2000));
 assert(!key_debounce_step(&k,false,5060,2000)); // contact bounce
 assert(!key_debounce_step(&k,true,5070,2000));
 assert(!key_debounce_step(&k,true,5100,2000));
 assert(!key_debounce_step(&k,false,5150,2000));
 assert(key_debounce_step(&k,false,5180,2000)==KEY_SHORT);
 assert(!key_debounce_step(&k,false,5200,2000));
 assert(!key_debounce_step(&k,true,6000,2000));
 assert(!key_debounce_step(&k,true,6030,2000));
 assert(!key_debounce_step(&k,true,8029,2000));
 assert(key_debounce_step(&k,true,8030,2000)==KEY_LONG);
 assert(!key_debounce_step(&k,true,20000,2000));
 assert(!key_debounce_step(&k,false,20010,2000));
 assert(!key_debounce_step(&k,false,20040,2000)); // no short after long
 k=(key_debounce_t){.armed=true};
 uint32_t start=UINT32_MAX-100;
 assert(!key_debounce_step(&k,true,start,5100));
 assert(!key_debounce_step(&k,true,start+30,5100));
 assert(!key_debounce_step(&k,true,start+5129,5100));
 assert(key_debounce_step(&k,true,start+5130,5100)==KEY_LONG);
 puts("Keys: boot hold, bounce, short release, hold threshold, single-shot long and clock wrap PASS");
}
