const assert=require('node:assert/strict');require('../android/app/src/main/assets/motors.js');const io=require('../android/app/src/main/assets/config_io.js');
for(const [id,p] of Object.entries(Motors.profiles)){
 if(p.family!=='dm'||!p.limits)continue;
 const c={slot:1,name:'test',address:'',historyLimits:{rx:1,tx:1},motors:[{profile:id,id:1,feedbackId:0x11,master:0x11,mode:'mit',limits:p.limits,pollHz:100}]};assert.equal(io.channel(c).motors[0].profile,id);
 const f=Motors.dmFeedback(1,17,17,[1,255,255,255,255,255,30,31],p.limits);assert.equal(f.values.position,p.limits.p);assert.equal(f.values.speed,p.limits.v);assert.equal(f.values.effort,p.limits.t);
}
const f=Motors.djiFeedback('gm3510',1,0x205,[0x10,0,0xff,0xfe,0x11,0x22,0x33,0x44]);assert.equal(f.values.position,4096);assert.equal(f.values.effort,-2);assert.equal(f.values.speed,null);assert.equal(f.values.temperature,null);
assert.equal(Motors.djiFeedback('gm3510',1,0x201,[0,0,0,0,0,0,0,0]),null);
const c={slot:1,name:'test',address:'',historyLimits:{rx:1,tx:1},motors:[{profile:'gm3510',id:4,feedbackId:0x208}]};assert.throws(()=>io.channel(c));c.motors[0].id=1;c.motors.push({profile:'gm6020',id:1,feedbackId:0x301});assert.throws(()=>io.channel(c));
console.log('PASS: motor catalog limits, config round trips, GM3510 distinct feedback, ID range and conflicts');

// Official DLC8 for all four profiles; GM3510 is not a 13-bit angle layout.
for(const profile of ['c620','c610','gm6020','gm3510']){
 const id=Motors.profiles[profile].feedbackBase+1;
 for(const length of [0,6,7,9])assert.equal(Motors.djiFeedback(profile,1,id,Array(length).fill(0)),null);
 for(const raw of [0,8191,8192,65535]){
  const f=Motors.djiFeedback(profile,1,id,[raw>>8,raw&255,255,254,255,255,40,0]);
  assert.equal(f.rawPosition,raw);
  if(profile==='gm3510'){assert.equal(f.values.position,raw);assert.equal(f.values.effort,-2);assert.equal(f.values.temperature,null)}
  else if(raw<=8191){assert.equal(f.values.position,raw*360/8192);assert.equal(f.anomaly,null)}
  else{assert.equal(f.values.position,null);assert.equal(f.anomaly,'angle_out_of_range');assert.match(f.angle,/raw/);assert.match(f.state,/异常/)}
 }
}
assert.deepEqual(Motors.profiles.dm4340_48.limits,{p:12.5,v:10,t:28});
assert.deepEqual(Motors.profiles.dm6006.limits,{p:12.5,v:45,t:20});
assert.deepEqual(Motors.profiles.dm8006.limits,{p:12.5,v:45,t:40});
console.log('PASS: strict DJI DLC8, angle boundaries/raw retention, unchanged conflicting DM defaults');

// SDK Limit_Param zero-based indices 10 and 11 (11th and 12th entries): both 12.5/45/10, so the SDK's swapped
// enum/comment names (DMH6215 vs DMG6215, DMG6220 vs DMH6220) do not change the decode range.
assert.deepEqual(Motors.profiles.dmh6215.limits,{p:12.5,v:45,t:10});
assert.deepEqual(Motors.profiles.dmg6220.limits,{p:12.5,v:45,t:10});
for(const profile of ['dmh6215','dmg6220']){
 const lo=Motors.dmFeedback(2,0x12,0x12,[0x12,0,0,0,0,0,40,41],Motors.profiles[profile].limits);
 assert.equal(lo.values.position,-12.5);assert.equal(lo.values.speed,-45);assert.equal(lo.values.effort,-10);assert.equal(lo.values.mosTemperature,40);assert.equal(lo.values.temperature,41);
}
console.log('PASS: DM-H6215 / DM-G6220 SDK presets');
