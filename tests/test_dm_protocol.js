const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const M=require('../android/app/src/main/assets/motors.js');
const range=M.profiles.dm4310.limits,rows=[],expected=[];
let tracker,received,temperature,last,seen;
function event(data,want,{reset=false,kind=1,port=1,id=17,slave=1,master=17,now=100,len=data.length,flags=0}={}){
 if(reset){tracker=M.dmParameterTracker();received=temperature=last=seen=0}
 if((kind===1||kind===2)&&!(flags&3)&&len<=8)M.observeDmParameter(tracker,port,id,data.slice(0,len),now);
 const context={tracker,port,now},got=M.dmClassify(slave,master,id,data.slice(0,len),context);
 assert.equal(got,want,JSON.stringify({data,kind,port,id,slave,now}));
 const f=M.dmFeedback(slave,master,id,data.slice(0,len),range,context);
 if(got==='status')assert.ok(f.values);else assert.ok(!f?.values);
 if(f?.mode!==undefined){assert.equal(got,'parameter');assert.ok(f.mode>=1&&f.mode<=4)}
 if(kind===1&&!(flags&3)&&got==='status'){received++;temperature=data[7];last=now;seen=1}
 expected.push([['ignore','status','ambiguous','parameter','invalid_parameter'].indexOf(got),received,temperature,last,seen].join(' '));
 rows.push([+reset,kind,port,id,slave,master,len,flags,now,...Array.from({length:8},(_,i)=>data[i]||0)].join(' '));
}
const pmax=[1,0,0x33,0x15,0,0,0x48,0x41],collision=[1,0,0x33,10,0,0,40,41];
event(pmax,'ambiguous',{reset:true}); // Audit section 6, P1-A: no telemetry/online.
event(collision,'status'); // P1-B: ordinary status must not become mode=690487296.
event(pmax,'ambiguous',{now:200}); // Must preserve prior temperature/time/count.
for(const op of [0x33,0x55,0xaa])for(const rid of op===0xaa?[0,1]:[0,10,21,22,23,255]){
 const reply=[1,0,op,rid,2,0,0,0];
 event(reply,'ambiguous',{reset:true});
 const request=op===0x33?[1,0,op,rid]:reply;
 event(request,'ignore',{kind:2,id:0x7ff});
 event(reply,'parameter',{now:101});event(reply,'parameter',{now:102});
 event(reply,'ambiguous',{now:1101});
}
for(const value of [0,1,2,3,4,5,255,0xffffffff]){
 const reply=[1,0,0x33,10,value&255,(value>>>8)&255,(value>>>16)&255,value>>>24];
 event(reply,value>=1&&value<=4?'ambiguous':'status',{reset:true});
 event([1,0,0x33,10,0,0,0,0],'ignore',{kind:1,id:0x7ff});
 event(reply,value>=1&&value<=4?'parameter':'invalid_parameter');
}
// KNOWN LIMITATION: near-zero velocity (raw 0x800) can look like RID 0x80.
// These synthetic bytes document current policy, not a measured stationary motor.
for(const op of [0x33,0x55]){
 const shape=[1,0,op,0x80,0x08,0,40,41];
 event(shape,'ambiguous',{reset:true});
 const request=op===0x33?[1,0,op,0x80]:shape;
 event(request,'ignore',{kind:2,id:0x7ff,port:2});
 event(shape,'ambiguous',{port:1});event(shape,'parameter',{port:2});
 event(shape,'parameter',{port:2,now:1100});event(shape,'ambiguous',{port:2,now:1101});
}
// Same opcode in ordinary status cannot be filtered globally: full Slave ID matters.
event([0x11,0,0x33,21,0,0,40,41],'status',{reset:true});
event([0x11,1,0x33,10,1,0,0,0],'ambiguous',{reset:true,slave:0x111});
event([0x11,1,0x33,10],'ignore',{kind:2,id:0x7ff,slave:0x111});
event([0x11,1,0x33,10,1,0,0,0],'parameter',{slave:0x111});
// Port, opcode, RID, full Slave, Master, timeout and clock regression isolation.
for(const request of [[2,0,0x33,10],[1,0,0x55,10,1,0,0,0],[1,0,0x33,21]]){
 event(request,'ignore',{reset:true,kind:2,id:0x7ff});event(collision,'status');
}
event([1,0,0x33,10],'ignore',{reset:true,kind:2,port:2,id:0x7ff});
event(collision,'status',{port:1});event(collision,'invalid_parameter',{port:2});
event(collision,'ignore',{port:2,id:18});event(collision,'status',{port:2,now:99});
event(collision,'invalid_parameter',{port:2,now:1100});event(collision,'status',{port:2,now:1101});
for(const options of [{kind:3},{flags:1},{flags:2},{len:3}]){
 event([1,0,0x33,10],'ignore',{reset:true,id:0x7ff,...options});event(collision,'status');
}
event([1,0,0xcc,0],'ignore',{reset:true,kind:2,id:0x7ff});event(collision,'status');
for(const len of [0,6,7,9])event([...collision,0],'ignore',{reset:true,len});
// Bounded cache evicts oldest, supports interleaving and reset without stale modes.
event([1,0,0x33,10],'ignore',{reset:true,id:0x7ff});
for(let slave=2;slave<=17;slave++)event([slave,0,0x33,10],'ignore',{id:0x7ff});
event(collision,'status');assert.equal(tracker.entries.length,16);
event(collision,'status',{reset:true});
const output=execFileSync(process.argv[2],{input:rows.join('\n')+'\n',encoding:'utf8'}).trim().split('\n');
assert.deepEqual(output,expected);
console.log(`PASS: ${rows.length} C/JS differential events; audit collisions, read/write/save, invalid modes, isolation, expiry, duplicates, cache/reset and home telemetry invariants`);
