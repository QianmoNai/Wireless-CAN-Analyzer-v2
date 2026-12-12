// Execute production dispatch/roster/detail in a VM with inert DOM/transport.
// No browser dependencies, native bridge, socket, BLE or hardware access.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const path=require('node:path'),M=require('../android/app/src/main/assets/motors.js');
const read=name=>fs.readFileSync(path.join(__dirname,'../android/app/src/main/assets',name),'utf8');
const noOp=()=>{};
let now=10000,detail=false,localDetail=false;
const raw=[],records=[];
const ctx={Motors:M,connected:true,Date:{now:()=>now},document:{body:{classList:{contains:()=>detail}}},
 u32:(a,o)=>(a[o]|a[o+1]<<8|a[o+2]<<16|a[o+3]<<24)>>>0,
 rxPacketScratch:new Uint8Array(20),parsePacketInto:(a,out)=>{out.set(a);return true},
 frameHistory:{claimReusable:()=>null,popPooled:()=>null,pushOwned:f=>raw.push(f)},
 bucketRx:0,bucketTx:0,scheduleFramePaint:noOp,dirty:false,
 portDetail:()=>localDetail,portSampleDue:new Map(),
 requestDetailPaint:noOp,recordDetailFrame:(...a)=>records.push(a),
 resetDetailStream:noOp,clearDetail:noOp,refreshWatchedMotors:noOp};
ctx.window=ctx;vm.createContext(ctx);
const run=code=>vm.runInContext(code,ctx);
run(read('motor_roster.js').split("\npopulateWatchProfiles('c620');")[0]);
run('refreshWatchedMotors=()=>{}');
const detailSource=read('motor_detail.js');
run(detailSource.slice(0,detailSource.indexOf('const detailPlotObserver=')));
run(detailSource.slice(detailSource.indexOf('function appendDetailSample('),detailSource.indexOf('window.motorDetailSample=')));
const monitor=read('monitor.js');
run(monitor.slice(monitor.indexOf('function processPacket('),monitor.indexOf('window.onNative=')));
function frame(data,{kind=1,id=17,port=1,flags=0,len=data.length,stamp=now}={}){
 const a=new Uint8Array(20);a.set([1,kind,flags|((port-1)<<5),len]);
 new DataView(a.buffer).setUint32(4,id,true);a.set(data.slice(0,8),8);new DataView(a.buffer).setUint32(16,stamp,true);return a;
}
function dispatch(data,options={},age=0){ctx.input=frame(data,options);ctx.age=age;run('processPacket(input,age)')}
function value(code){return run(code)}
run("watchedMotors.push({config:{profile:'dm4310',id:1,master:17,feedbackId:17,canPort:1,limits:Motors.profiles.dm4310.limits},feedback:null,time:0,mode:null})");
const param=[1,0,0x33,21,0,0,72,65],collision=[1,0,0x33,10,0,0,40,41],mode=[1,0,0x33,10,2,0,0,0];
dispatch(param);assert.equal(value('watchedMotors[0].feedback'),null);assert.equal(value('watchedMotors[0].time'),0);
assert.match(value('watchedMotors[0].protocolNotice'),/疑似/);assert.equal(raw.length,1);
dispatch(collision);assert.equal(value('watchedMotors[0].feedback.values.temperature'),41);assert.equal(value('watchedMotors[0].mode'),null);
const feedback=value('watchedMotors[0].feedback');now+=100;
for(const op of [0x33,0x55,0xaa])dispatch([1,0,op,op===0xaa?1:21,0,0,72,65]);
assert.equal(value('watchedMotors[0].feedback'),feedback);assert.equal(value('watchedMotors[0].time'),10000);
dispatch(mode);assert.equal(value('watchedMotors[0].mode'),null);
dispatch([1,0,0x33,10],{kind:2,id:0x7ff,port:2});dispatch(mode);assert.equal(value('watchedMotors[0].mode'),null);
dispatch([1,0,0x33,10],{kind:3,id:0x7ff});dispatch(mode);assert.equal(value('watchedMotors[0].mode'),null);
dispatch([1,0,0x33,10],{kind:2,id:0x7ff});dispatch(collision);
assert.match(value('watchedMotors[0].protocolNotice'),/异常/);assert.equal(value('watchedMotors[0].time'),10000);
dispatch(mode);assert.equal(value('watchedMotors[0].mode'),2);assert.equal(value('watchedMotors[0].feedback'),feedback);
run('resetWatchedFeedback()');dispatch(mode);assert.equal(value('watchedMotors[0].mode'),null);
// Actual processPacket routing must observe requests before local detail early return.
detail=localDetail=true;run('detailMotor=watchedMotors[0];detailReady=true;detailAppliedHz=1000');
dispatch(param);assert.equal(value('detailSamples.length'),0);
dispatch(collision);assert.equal(value('detailSamples.length'),1);assert.equal(records.length,1);
now+=100;dispatch([1,0,0x33,10],{kind:1,id:0x7ff});dispatch(collision);dispatch(mode);
assert.equal(value('detailSamples.length'),1);assert.equal(records.length,1);assert.equal(value('detailMotor.mode'),2);
assert.equal(value('detailMotor.time'),10100);
now+=1001;dispatch(collision);assert.equal(value('detailSamples.length'),2);
// Legacy firmware detail packets also use the classifier; no phantom samples.
localDetail=false;ctx.input=frame(param,{kind:11});run('appendDetailSample(detailMotor,input,0)');
assert.equal(value('detailSamples.length'),2);
ctx.input=frame(collision,{kind:11,stamp:now+1});run('appendDetailSample(detailMotor,input,0)');
assert.equal(value('detailSamples.length'),3);
// All DJI profiles reject DLC7 in the real roster, then retain malformed angle raw.
detail=false;
for(const profile of ['c620','c610','gm6020','gm3510']){
 ctx.profile=profile;run('watchedMotors.splice(0,1,{config:{profile,id:1,feedbackId:Motors.profiles[profile].feedbackBase+1,canPort:1},time:0,feedback:null})');
 const id=M.profiles[profile].feedbackBase+1;
 dispatch([255,255,0,0,0,0,40],{id});assert.equal(value('watchedMotors[0].time'),0);
 dispatch([255,255,0,0,0,0,40,0],{id});assert.equal(value('watchedMotors[0].feedback.rawPosition'),65535);
 assert.equal(value('watchedMotors[0].feedback.values.position'),profile==='gm3510'?65535:null);
}
// 100 Hz local sampling thins curves; a state change (使能 → 失能) shows at
// once but adds no curve point, rate count or stream record.
detail=localDetail=true;
run("watchedMotors.splice(0,watchedMotors.length,{config:{profile:'dm4310',id:1,master:17,feedbackId:17,canPort:1,limits:Motors.profiles.dm4310.limits},feedback:null,time:0,mode:null});detailMotor=watchedMotors[0];detailReady=true;detailAppliedHz=100;detailSamples=[];detailSampleHead=0;detailAppCount=0;portSampleDue.clear()");
const enabled=[0x11,0x80,0,0x80,0x08,0,30,31],disabled=[0x01,0x80,0,0x80,0x08,0,30,31];
const counts=()=>[value('detailSamples.length'),value('detailAppCount'),records.length];
now+=5000;const base=now,startRecords=records.length;
dispatch(enabled,{stamp:base});assert.equal(value('detailMotor.feedback.state'),'使能');
assert.deepEqual(counts(),[1,1,startRecords+1]);
dispatch(enabled,{stamp:base+3});assert.deepEqual(counts(),[1,1,startRecords+1],'same-state frame inside the period is thinned');
now+=6;dispatch(disabled,{stamp:base+6});assert.equal(value('detailMotor.feedback.state'),'失能','state change bypasses sampling');
assert.equal(value('detailMotor.time'),now,'state change refreshes feedback age');
assert.deepEqual(counts(),[1,1,startRecords+1],'state change is not a sample');
dispatch(disabled,{stamp:base+8});assert.deepEqual(counts(),[1,1,startRecords+1]);
dispatch(disabled,{stamp:base+10});assert.deepEqual(counts(),[2,2,startRecords+2],'sampling grid unchanged after state change');
dispatch(enabled,{stamp:base+12});assert.equal(value('detailMotor.feedback.state'),'使能');assert.deepEqual(counts(),[2,2,startRecords+2]);
// Alternating states at 1 kHz for one second still yield exactly 100 samples.
run('detailSamples=[];detailSampleHead=0;detailAppCount=0;portSampleDue.clear()');now+=1000;const alt=now;
for(let k=0;k<1000;k++)dispatch(k%2?disabled:enabled,{stamp:alt+k});
assert.equal(value('detailSamples.length'),100);assert.equal(value('detailAppCount'),100);assert.equal(value('detailMotor.feedback.state'),'失能');
console.log('PASS: production raw dispatch, state changes bypass detail sampling, roster, port/legacy detail, notices, query correlation, mode bounds, unchanged physical caches/curves, reset, DJI DLC/raw and retained raw stream');
