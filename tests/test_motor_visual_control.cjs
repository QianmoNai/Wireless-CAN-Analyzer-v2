// Developer-mode visual motor control (shared motor_visual_control.js), driven
// through the Android page: PID helpers, CTRL_MODE read from the raw feed,
// mode-specific controls, host PID setpoints with TTL, and every stop path.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');

// Pure helpers first (Node, no page).
globalThis.Motors=require('../android/app/src/main/assets/motors.js');
const V=require('../android/app/src/main/assets/motor_visual_control.js');
{
 const st={};
 assert.equal(V.pidStep(st,{kp:2,ki:0,kd:0},3,0,.02,10),6);
 assert.equal(V.pidStep({},{kp:100,ki:0,kd:0},3,0,.02,10),10,'output clamped');
 const wind={};for(let i=0;i<500;i++)V.pidStep(wind,{kp:1,ki:50,kd:0},5,0,.02,10);
 assert(wind.i<=10,'integral bounded by the output limit');
 assert(V.pidStep(wind,{kp:1,ki:50,kd:0},-5,0,.02,10)<10,'anti-windup: reverses at once');
 const d={};V.pidStep(d,{kp:0,ki:0,kd:1},0,0,.01,100);assert.equal(V.pidStep(d,{kp:0,ki:0,kd:1},0,1,.01,100),-100,'derivative on measurement');
 assert.equal(V.ramp(0,10,5,1),5);assert.equal(V.ramp(0,-10,5,.5),-2.5);
 const u={};V.unwrap(u,350,0,0,360);assert.equal(V.unwrap(u,10,600*6,.01,360),370,'wrap forward predicted from speed');
 assert.equal(V.unwrap(u,350,-600*6,.01,360),350,'and back');
 const fast={};V.unwrap(fast,0,0,0,360);assert.equal(V.unwrap(fast,90,6000*6,.01,360),450,'speed resolves a wrap beyond half a turn');
 const mit=V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},'mit');
 assert.deepEqual(mit.kinds,['torque','speed','position']);assert(mit.host);
 assert.deepEqual(V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},'posvel').kinds,['position'],'position mode: position only');
 assert.deepEqual(V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},'velocity').kinds,['speed'],'velocity mode: speed only');
 const fp=V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},'forcepos');
 assert.deepEqual(fp.kinds,['position'],'force-position mode: position only');assert(!fp.host&&fp.currentLimit);
 assert.equal(fp.outMax,1,'current limit is per unit of the drive maximum');assert.equal(fp.speedMax,30);
 assert.equal(V.spec({profile:'dm4310',limits:{p:12.5,v:200,t:10}},'forcepos').speedMax,100,'u16 speed field: ≤ 100 rad/s');
 const fpState={start:12,ref:0};
 assert.deepEqual(V.step(fp,{kind:'position',target:3,outLimit:5,speedLimit:2,travel:3.14,speed:{},position:{}},fpState,{pos:0,speed:0},10),
  {p:12.5,v:2,i:1},'force-position: absolute target inside ±P_MAX, current limit clamped to 1');
 assert.deepEqual(V.step(fp,{kind:'position',target:.1,outLimit:.2,speedLimit:50,travel:3.14,speed:{},position:{}},{start:0,ref:0},{pos:0,speed:0},.02),
  {p:.1,v:30,i:.2},'force-position: speed limit clamped to V_MAX, current limit sent as set');
 assert(V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},null).needMode);
 assert(V.spec({profile:'gm3510'},null).error);assert(V.spec({profile:'dm_imu_l1'},null).error);
 const c620=V.spec({profile:'c620'},null);assert.deepEqual(c620.kinds,['torque','speed','position']);assert.equal(c620.outMax,16384);
 assert.equal(V.spec({profile:'gm6020'},null).outMax,25000);
 // Cascade: position error → speed reference → current, all limited.
 const s=c620,c={kind:'position',target:90,outLimit:3000,speedLimit:1500,travel:3600,speed:{kp:4,ki:0,kd:0},position:{kp:3,ki:0,kd:0}},state={start:0,ref:0};
 const out=V.step(s,c,state,{pos:0,speed:0},.02);
 assert(out.raw>0&&out.raw<=3000&&!state.trip);
 assert.equal(V.step(s,{...c,kind:'torque',target:99999},{start:0},{pos:0,speed:0},1).raw,3000,'torque clamped to the output limit');
 const trip={start:0};V.step(s,{...c,kind:'torque',target:0},trip,{pos:0,speed:2400},.02);assert.match(trip.trip,/超速/);
 const travel={start:0};V.step(s,{...c,kind:'torque',target:0},travel,{pos:5000,speed:0},.02);assert.match(travel.trip,/行程/);
 const pv=V.spec({profile:'dm4310',limits:{p:12.5,v:30,t:10}},'posvel'),pvState={start:12,ref:0};
 const frame=V.step(pv,{kind:'position',target:3,outLimit:10,speedLimit:2,travel:3.14,speed:{},position:{}},pvState,{pos:0,speed:0},10);
 assert.deepEqual(frame,{p:12.5,v:2},'position-speed target stays inside ±P_MAX');
 // +/- step: a power of ten near 1 % of the span, ×0.1 / ×1 / ×10.
 assert.equal(V.nudgeStep(-3000,3000,1),10,'C620 current ±3000: 10 raw (was 300)');
 assert.deepEqual(V.NUDGE_SCALES.map(s=>V.nudgeStep(-3000,3000,s)),[1,10,100]);
 assert.equal(V.nudgeStep(-1500,1500,1),10,'speed ±1500 rpm: 10 rpm (was 150)');
 assert.equal(V.nudgeStep(-36000,36000,1),100,'position ±36000°: 100° (was 3600°)');
 assert.equal(V.nudgeStep(-5,5,1),.1,'DM speed ±5 rad/s: 0.1 (was 0.5)');
 assert.equal(V.nudgeStep(-2,2,.1),.001);assert.equal(V.nudgeStep(-3.14,3.14,1),.01,'DM position ±3.14 rad: 0.01 (was 0.314)');
 assert.equal(V.nudgeStep(0,0,1),0);
 assert.equal(V.nudgeTarget(.1,.1,1),.2,'no float noise');assert.equal(V.nudgeTarget(.3,.1,-1),.2);assert.equal(V.nudgeTarget(1.234,.01,1),1.244);
}

const hex=bytes=>bytes.map(b=>b.toString(16).padStart(2,'0')).join('');
function frame(type,id,data,stamp,port=1){const p=new Array(20).fill(0);p[0]=1;p[1]=type;p[2]=port===2?0x20:0;p[3]=data.length;p[4]=id&255;p[5]=id>>8;for(let i=0;i<data.length;i++)p[8+i]=data[i];p[16]=stamp&255;p[17]=(stamp>>8)&255;p[18]=(stamp>>16)&255;p[19]=(stamp>>>24)&255;return hex(p)}
// DM status: [state<<4|id, P(16), V(12), T(12), MOS °C, coil °C]
function dmStatus(id,pos,vel,torque,l={p:12.5,v:30,t:10}){
 const q=(x,max,bits)=>Math.round((x+max)*((2**bits)-1)/(2*max));
 const p=q(pos,l.p,16),v=q(vel,l.v,12),t=q(torque,l.t,12);
 return [0x10|(id&15),p>>8,p&255,v>>4,((v&15)<<4)|(t>>8),t&255,30,31];
}

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844},deviceScaleFactor:2}),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{window.calls.push([name,...args])}})});
  await page.goto('https://app.local/index.html');
  const motorCalls=()=>page.evaluate(()=>calls.filter(c=>c[0]==='motorControl').map(c=>JSON.parse(c[1])));
  const motorCallsSince=()=>page.evaluate(()=>calls.slice(window.seen).filter(c=>c[0]==='motorControl').map(c=>JSON.parse(c[1])));
  const lastDashboard=()=>page.evaluate(()=>JSON.parse(calls.filter(c=>c[0]==='dashboard').at(-1)[1]));
  const feed=(...hexes)=>page.evaluate(h=>{for(const x of h)processPacket(x,0)},hexes);
  const phase=()=>page.locator('#mvcPhase').textContent();

  await page.evaluate(()=>{
   onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:1});
   commitWatch({profile:'c620',id:2,canPort:1});
  });
  // Without developer mode the detail page has no control panel and keeps the detail subscription.
  await page.evaluate(()=>openMotorDetail(watchedMotors[0]));
  assert(await page.locator('#mvcPanel').isHidden());
  assert.equal((await lastDashboard())[0].portFeedback,false);
  await page.evaluate(()=>closeMotorDetail());

  // Coming from the home page: the device is in quiet home mode until the raw subscription lands.
  await page.evaluate(()=>{onNative('telemetryMode',{mode:1,quiet:true,hz:0});onNative('developerMode',{enabled:true});calls.length=0;openMotorDetail(watchedMotors[0])});
  assert(await page.locator('#mvcPanel').isVisible());
  assert.equal((await lastDashboard())[0].portFeedback,true,'Damiao control switches the detail to the raw feed');
  assert(await page.locator('#mvcArm').isDisabled(),'no controls before the drive mode is known');
  assert.equal(await page.locator('#mvcKinds button').count(),0);
  // Mode read waits for the raw subscription.
  await page.waitForTimeout(400);
  assert.equal((await motorCalls()).filter(c=>c.op==='readMode').length,0,'waits for telemetry mode 0');
  await page.evaluate(()=>onNative('telemetryMode',{mode:0,quiet:false,hz:0}));
  await page.waitForTimeout(350);
  const read=(await motorCalls()).filter(c=>c.op==='readMode');
  assert.equal(read.length,1);assert.equal(read[0].target.id,1);
  // TX success of the read, then the correlated reply on the Master ID: CTRL_MODE = 1 (MIT).
  await feed(frame(2,0x7ff,[1,0,0x33,0x0a],100),frame(1,0x11,[1,0,0x33,0x0a,1,0,0,0],105));
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/);
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['力矩控制','转速控制','位置控制']);
  assert(!(await page.locator('#mvcArm').isDisabled()));
  assert(await page.locator('#mvcEstop').isHidden(),'stop button appears with control');

  await page.click('#mvcArm');
  const arm=(await motorCalls()).at(-1);
  assert.equal(arm.op,'arm');assert.equal(arm.target.mode,'mit');
  assert.equal(arm.key,await page.evaluate(()=>JSON.stringify(watchedMotors[0].config)));
  assert.equal(await phase(),'接管中');
  assert(await page.locator('#mvcEstop').isVisible(),'stop button on screen while arming');
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管并发送使能指令'}),arm.key);
  assert.equal(await phase(),'等待反馈');
  // Enable reply and a steady 100 Hz feedback stream.
  let stamp=1000,speed=0;
  await page.evaluate(()=>{window.feedTimer=0});
  const startFeed=()=>page.evaluate(()=>{window.feedSpeed=0;window.feedStamp=2000;clearInterval(window.feedTimer);window.feedTimer=setInterval(()=>{
   const q=(x,max,bits)=>Math.round((x+max)*((2**bits)-1)/(2*max)),p=q(0.5,12.5,16),v=q(window.feedSpeed,30,12),t=q(0,10,12);
   const d=[((window.feedState??1)<<4)|1,p>>8,p&255,v>>4,((v&15)<<4)|(t>>8),t&255,30,31],b=new Array(20).fill(0);b[0]=1;b[1]=1;b[3]=8;b[4]=0x11;for(let i=0;i<8;i++)b[8+i]=d[i];
   window.feedStamp+=10;const s=window.feedStamp;b[16]=s&255;b[17]=(s>>8)&255;b[18]=(s>>16)&255;
   processPacket(b.map(x=>x.toString(16).padStart(2,'0')).join(''),0)},10)});
  await startFeed();
  await page.waitForTimeout(200);
  assert.equal(await phase(),'控制中');
  // Torque control: ramped, limited (default 20 % of T_MAX), sent as pure MIT torque with TTL.
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='1.5';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(700);
  let sp=(await motorCalls()).filter(c=>c.op==='setpoint');
  assert(sp.length>=20,'50 Hz setpoints');
  const lastSp=sp.at(-1);
  assert.equal(lastSp.quiet,true);assert.equal(lastSp.ttl,300);assert.equal(lastSp.hz,50);
  assert.deepEqual(Object.keys(lastSp.values),['p','v','kp','kd','t']);
  assert.equal(lastSp.values.kp,0);assert.equal(lastSp.values.kd,0);
  assert(Math.abs(lastSp.values.t-1.5)<1e-9,'torque reaches its target');
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='9';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(300);
  assert((await motorCalls()).filter(c=>c.op==='setpoint').at(-1).values.t<=2,'output limit 2 N·m');
  // +/- buttons: fine steps (±2 N·m → 0.01), selectable ×0.1 / ×1 / ×10, hold to repeat.
  const targetNow=()=>page.evaluate(()=>Number(document.getElementById('mvcTargetNumber').value));
  assert.equal(await targetNow(),2);
  assert.equal((await page.locator('#mvcPlus').textContent()).trim(),'＋ 0.01');
  assert.deepEqual(await page.locator('#mvcSteps button').allTextContents(),['0.001 N·m','0.01 N·m','0.1 N·m']);
  await page.click('#mvcMinus');assert.equal(await targetNow(),1.99);
  await page.click('#mvcSteps button:nth-child(3)');assert.equal((await page.locator('#mvcMinus').textContent()).trim(),'− 0.1');
  await page.click('#mvcMinus');assert.equal(await targetNow(),1.89);
  await page.click('#mvcSteps button:nth-child(1)');await page.click('#mvcPlus');assert.equal(await targetNow(),1.891);
  await page.click('#mvcSteps button:nth-child(2)');
  await page.locator('#mvcMinus').hover();await page.mouse.down();await page.waitForTimeout(800);await page.mouse.up();
  const held=await targetNow();assert(held<1.85&&held>1.5,'holding repeats the step: '+held);
  await page.waitForTimeout(200);assert.equal(await targetNow(),held,'repeat stops on release');
  // Sliding a held finger off the button stops at once, even with the pointer
  // captured (touch: pointerleave only on lift), and no trailing click step.
  await page.evaluate(()=>document.getElementById('mvcPlus').addEventListener('pointerdown',e=>e.currentTarget.setPointerCapture(e.pointerId)));
  const box=await page.locator('#mvcPlus').boundingBox(),midY=box.y+box.height/2;
  await page.mouse.move(box.x+2,midY);await page.mouse.down();await page.waitForTimeout(600);
  await page.mouse.move(box.x-3,midY);const leftAt=await targetNow();assert(leftAt>held,'repeated before sliding out');
  await page.waitForTimeout(400);assert.equal(await targetNow(),leftAt,'no steps after sliding out');
  await page.mouse.up();await page.waitForTimeout(150);assert.equal(await targetNow(),leftAt,'no step on release outside');
  await page.mouse.move(box.x+2,midY);await page.mouse.down();await page.waitForTimeout(100);await page.mouse.move(box.x-3,midY);await page.waitForTimeout(500);await page.mouse.up();
  assert.equal(await targetNow(),leftAt,'a tap that slides out before repeating does nothing');
  await page.click('#mvcPlus');assert.equal(await targetNow(),Number((leftAt+.01).toPrecision(12)),'a plain tap still steps');
  // A cancelled press stays cancelled however long it is held: slide out, wait
  // past any timeout, slide back and release on the button → no extra step.
  const before=await targetNow();
  await page.mouse.move(box.x+2,midY);await page.mouse.down();await page.waitForTimeout(600);
  await page.mouse.move(box.x-3,midY);const outAt=await targetNow();assert(outAt>before);
  await page.waitForTimeout(1200);await page.mouse.move(box.x+box.width/2,midY);await page.waitForTimeout(100);await page.mouse.up();await page.waitForTimeout(150);
  assert.equal(await targetNow(),outAt,'no step when a cancelled press is released back on the button');
  await page.click('#mvcPlus');assert.equal(await targetNow(),Number((outAt+.01).toPrecision(12)),'the next tap steps');
  await page.focus('#mvcPlus');await page.keyboard.press('Enter');assert.equal(await targetNow(),Number((outAt+.02).toPrecision(12)),'keyboard activation steps');
  // Same with real touch input (implicit capture, held 1.25 s outside, lifted outside).
  const cdp=await page.context().newCDPSession(page),touch=(type,x)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x,y:midY}]});
  const touchBefore=await targetNow();
  await touch('touchStart',box.x+2);await page.waitForTimeout(600);await touch('touchMove',box.x-3);const touchOut=await targetNow();assert(touchOut>touchBefore,'touch hold repeats');
  await page.waitForTimeout(1250);await touch('touchEnd');await page.waitForTimeout(300);
  assert.equal(await targetNow(),touchOut,'touch: no steps after sliding out, none on lift');
  await touch('touchStart',box.x+box.width/2);await touch('touchEnd');await page.waitForTimeout(300);
  assert.equal(await targetNow(),Number((touchOut+.01).toPrecision(12)),'touch: the next tap steps once');
  // Tiny limits: the target shows the finest step (±0.01 N·m → fine 0.00001).
  await page.evaluate(()=>{const t=document.getElementById('mvcOutLimit');t.value='0.01';t.dispatchEvent(new Event('change'))});
  await page.click('#mvcZero');await page.click('#mvcSteps button:nth-child(1)');
  assert.equal((await page.locator('#mvcPlus').textContent()).trim(),'＋ 0.00001');
  const targetField=()=>page.locator('#mvcTargetNumber').inputValue();
  await page.click('#mvcPlus');assert.equal(await targetField(),'0.00001');
  await page.click('#mvcPlus');assert.equal(await targetField(),'0.00002');
  await page.click('#mvcMinus');await page.click('#mvcMinus');assert.equal(await targetField(),'0');
  assert.equal(await page.locator('#mvcTarget').inputValue(),'0','slider follows the field');
  // Even smaller (0.0001 → fine 1e-7): labels and fields stay plain non-zero decimals.
  await page.evaluate(()=>{const t=document.getElementById('mvcOutLimit');t.value='0.0001';t.dispatchEvent(new Event('change'))});
  assert.equal((await page.locator('#mvcPlus').textContent()).trim(),'＋ 0.0000001');
  assert.equal(await page.locator('#mvcPlus').getAttribute('aria-label'),'增加 0.0000001 N·m');
  assert.deepEqual(await page.locator('#mvcSteps button').allTextContents(),['0.0000001 N·m','0.000001 N·m','0.00001 N·m']);
  await page.click('#mvcPlus');assert.equal(await targetField(),'0.0000001');
  assert.equal(Number(await page.locator('#mvcTarget').inputValue()),1e-7,'slider value is not quantized away');
  await page.click('#mvcPlus');assert.equal(await targetField(),'0.0000002');
  await page.click('#mvcMinus');await page.click('#mvcMinus');assert.equal(await targetField(),'0');
  await page.evaluate(()=>{const t=document.getElementById('mvcOutLimit');t.value='2';t.dispatchEvent(new Event('change'))});
  await page.click('#mvcSteps button:nth-child(2)');
  // Speed control through the host PID: below target → positive torque.
  await page.click('#mvcKinds button:nth-child(2)');await page.waitForTimeout(100);
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='2';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(400);
  sp=(await motorCalls()).filter(c=>c.op==='setpoint');
  assert(sp.at(-1).values.t>0&&sp.at(-1).values.t<=2,'speed PID drives positive torque within the limit');
  // Speed → position: the target starts at the motor's present position (0.5 rad), not 0 or an old target.
  await page.click('#mvcKinds button:nth-child(3)');await page.waitForTimeout(100);
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(3),'0.500','position target = current position');
  assert.match(await page.locator('#mvcTargetLabel').textContent(),/目标位置（接管位置 ±行程）/);
  assert.equal((await page.locator('#mvcZero').textContent()),'回接管位置');
  await page.waitForTimeout(200);
  assert(Math.abs((await motorCalls()).filter(c=>c.op==='setpoint').at(-1).values.t)<0.5,'holds: no jump toward 0');
  await page.click('#mvcKinds button:nth-child(2)');await page.waitForTimeout(100);
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()),0,'speed starts at 0');
  assert.equal((await page.locator('#mvcZero').textContent()),'归零');
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='2';t.dispatchEvent(new Event('change'))});
  await page.screenshot({path:process.env.MOTOR_VISUAL_SCREENSHOT||'/tmp/motor-visual-control.png',fullPage:false});
  await page.evaluate(()=>document.getElementById('mvcPanel').scrollIntoView());
  await page.screenshot({path:process.env.MOTOR_VISUAL_PANEL_SCREENSHOT||'/tmp/motor-visual-panel.png',fullPage:true});
  assert((await motorCalls()).filter(c=>c.op==='keepalive').length>=2,'keepalive while armed');
  // Overspeed (> 1.5 × limit) trips.
  await page.evaluate(()=>{window.feedSpeed=20});
  await page.waitForTimeout(150);
  assert.equal(await phase(),'未接管');
  assert.equal((await motorCalls()).filter(c=>c.op!=='keepalive').at(-1).op,'stop');
  assert.match(await page.locator('#mvcStatus').textContent(),/超速保护/);
  assert(await page.locator('#mvcEstop').isHidden());
  await page.evaluate(()=>{window.feedSpeed=0});

  // Stale feedback stops; then the big stop button and Esc.
  const rearm=async()=>{await page.click('#mvcArm');await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),arm.key);await page.waitForTimeout(150);assert.equal(await phase(),'控制中')};
  await rearm();
  await page.evaluate(()=>clearInterval(window.feedTimer));
  await page.waitForTimeout(450);
  assert.equal(await phase(),'未接管');assert.match(await page.locator('#mvcStatus').textContent(),/反馈超过 300 ms/);
  await startFeed();
  // Drive fault / disable in the status nibble (3 consecutive samples) stops.
  await rearm();
  await page.evaluate(()=>{window.feedState=10});
  await page.waitForTimeout(150);
  assert.equal(await phase(),'未接管');assert.match(await page.locator('#mvcStatus').textContent(),/驱动器报告「过流」/);
  await page.evaluate(()=>{window.feedState=1});
  // A feedback rate below 50 Hz blocks arming (unreliable unwrapping and stale checks).
  await page.evaluate(()=>{document.getElementById('detailSampleHz').value='10';saveDetailSampleRate()});
  await page.waitForTimeout(150);
  assert(await page.locator('#mvcArm').isDisabled());assert.match(await page.locator('#mvcBlock').textContent(),/10 Hz，低于 50 Hz/);
  await page.evaluate(()=>{document.getElementById('detailSampleHz').value='100';saveDetailSampleRate()});
  await page.waitForTimeout(150);
  assert(!(await page.locator('#mvcArm').isDisabled()));assert(await page.locator('#mvcBlock').isHidden());
  await rearm();
  await page.evaluate(()=>{calls.length=0});await page.click('#mvcEstop');
  assert.equal((await motorCalls()).filter(c=>c.op!=='keepalive').at(-1).op,'stop');
  assert.equal(await phase(),'未接管');
  const quiet=await page.evaluate(()=>calls.length);await page.waitForTimeout(150);
  assert.equal(await page.evaluate(n=>calls.slice(n).filter(c=>c[0]==='motorControl'&&JSON.parse(c[1]).op==='setpoint').length,quiet),0,'no setpoints after stop');
  await rearm();
  await page.keyboard.press('Escape');
  assert.equal(await phase(),'未接管');
  // A native report ends control (device guard trip).
  await rearm();
  await page.evaluate(()=>onNative('motorControl',{armed:false,tripped:true,toast:true,message:'设备端看门狗：上位机心跳超时；保护已触发'}));
  assert.equal(await phase(),'未接管');
  // Disconnect stops; leaving the detail page stops and restores the subscription.
  await rearm();
  await page.evaluate(()=>{calls.length=0;onNative('state',{value:'idle',message:'已断开'})});
  await page.waitForTimeout(150);
  assert.equal(await phase(),'未接管');assert((await motorCalls()).some(c=>c.op==='stop'));
  await page.evaluate(()=>{calls.length=0;onNative('state',{value:'ready',name:'CAN',transport:'ble'});onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  // The mode read before the drop is withdrawn on reconnect: takeover waits for the re-read.
  assert(await page.locator('#mvcArm').isDisabled(),'no takeover with the mode from before the drop');
  await page.waitForTimeout(450);
  assert.equal((await motorCalls()).filter(c=>c.op==='readMode').length,1,'re-read after reconnect');
  {const s=await page.evaluate(()=>(window.feedStamp||0)+100000);await feed(frame(2,0x7ff,[1,0,0x33,0x0a],s),frame(1,0x11,[1,0,0x33,0x0a,1,0,0,0],s+5))}
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/);
  await rearm();
  await page.evaluate(()=>{calls.length=0;detailHome()});
  assert((await motorCalls()).some(c=>c.op==='stop'),'leaving the page stops the motor');
  assert(await page.locator('#mvcEstop').isHidden());
  assert.equal((await lastDashboard())[0].portFeedback,false,'raw feed released');
  await page.evaluate(()=>clearInterval(window.feedTimer));

  // Position-speed mode: only position control, frames carry position + speed limit.
  await page.evaluate(()=>{calls.length=0;openMotorDetail(watchedMotors[0]);onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  await page.waitForTimeout(400);
  assert.equal((await motorCalls()).filter(c=>c.op==='readMode').length,1);
  await feed(frame(2,0x7ff,[1,0,0x33,0x0a],3000),frame(1,0x11,[1,0,0x33,0x0a,2,0,0,0],3005));
  await page.waitForTimeout(150);
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['位置控制']);
  assert(await page.locator('#mvcPidBox').isHidden(),'drive closes the loop: no host PID');
  // Directly in position mode, before takeover: the target is the present position
  // and follows it; without a recent position there is no target to adjust.
  assert(await page.locator('#mvcTargetNumber').isDisabled(),'no position feedback yet: target disabled');
  assert.match(await page.locator('#mvcTargetValue').textContent(),/^—/);
  await startFeed();await page.waitForTimeout(250);
  assert(!(await page.locator('#mvcTargetNumber').isDisabled()));
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(3),'0.500','pre-arm target = current position');
  await page.evaluate(()=>clearInterval(window.feedTimer));
  await page.click('#mvcArm');
  assert.equal((await motorCalls()).at(-1).target.mode,'posvel');
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),arm.key);
  await startFeed();await page.waitForTimeout(200);
  // Start at 0.5 rad, P_MAX 12.5: the target range stops at +12.0 and says why.
  assert.equal(Number(await page.locator('#mvcTarget').getAttribute('max')).toFixed(3),'3.640','takeover 0.5 + travel 3.14');
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(3),'0.500','holds the takeover position');
  assert.match(await page.locator('#mvcTargetLabel').textContent(),/目标位置（接管位置 ±行程）/);
  await page.evaluate(()=>{const t=document.getElementById('mvcTravel');t.value='20';t.dispatchEvent(new Event('change'))});
  assert.equal(Number(await page.locator('#mvcTarget').getAttribute('max')).toFixed(3),'12.500');
  assert.match(await page.locator('#mvcTargetLabel').textContent(),/受 ±P_MAX 12.5 限制/);
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='1';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(200);
  const pv=(await motorCalls()).filter(c=>c.op==='setpoint').at(-1).values;
  assert.deepEqual(Object.keys(pv),['p','v']);assert(pv.p>0.5&&pv.p<=1,'ramped toward 1 rad (absolute)');assert.equal(pv.v,3);
  await page.click('#mvcEstop');
  await page.evaluate(()=>{clearInterval(window.feedTimer);closeMotorDetail()});

  // Force-position mode (CTRL_MODE 4): position only, frames carry position + speed limit + current limit.
  await page.evaluate(()=>{calls.length=0;openMotorDetail(watchedMotors[0]);onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  await page.waitForTimeout(400);
  await feed(frame(2,0x7ff,[1,0,0x33,0x0a],4000),frame(1,0x11,[1,0,0x33,0x0a,4,0,0,0],4005));
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/力位混合（已读取）/);
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['位置控制']);
  assert(await page.locator('#mvcPidBox').isHidden(),'drive closes the loop: no host PID');
  assert.match(await page.locator('#mvcLimits').textContent(),/电流限幅 · 标幺值（上限 1）/);
  assert.equal(await page.locator('#mvcOutLimit').inputValue(),'0.2','conservative default current limit');
  await startFeed();await page.waitForTimeout(250);
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(3),'0.500','pre-arm target = current position');
  await page.evaluate(()=>{const t=document.getElementById('mvcOutLimit');t.value='1.5';t.dispatchEvent(new Event('change'))});
  assert.equal(await page.locator('#mvcOutLimit').inputValue(),'0.2','current limit above 1 is refused');
  await page.evaluate(()=>{const t=document.getElementById('mvcOutLimit');t.value='0.3';t.dispatchEvent(new Event('change'))});
  await page.evaluate(()=>clearInterval(window.feedTimer));
  await page.click('#mvcArm');
  const fpArm=(await motorCalls()).at(-1);
  assert.equal(fpArm.target.mode,'forcepos');
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),fpArm.key);
  await startFeed();await page.waitForTimeout(200);
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(3),'0.500','holds the takeover position');
  const hold=(await motorCalls()).filter(c=>c.op==='setpoint').at(-1);
  assert.deepEqual(hold.values,{p:hold.values.p,v:3,i:.3});assert(Math.abs(hold.values.p-.5)<.01,'first frames hold the takeover position');
  assert.equal(hold.ttl,300);
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='0.12';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(400);
  const fp=(await motorCalls()).filter(c=>c.op==='setpoint').at(-1).values;
  assert.deepEqual(Object.keys(fp),['p','v','i']);assert(Math.abs(fp.p-.12)<1e-9,'reaches 0.12 rad (absolute)');
  assert.match(await page.locator('#mvcOutputValue').textContent(),/位置 \+ 速度 \/ 电流上限/);
  // Narrowing the limits while running bounds the very next frames (both
  // directions, with the current limit 0 and restored).
  const setField=(id,v)=>page.evaluate(([id,v])=>{const t=document.getElementById(id);t.value=String(v);t.dispatchEvent(new Event('change'))},[id,v]);
  const lastSetpoint=async()=>(await motorCalls()).filter(c=>c.op==='setpoint').at(-1).values;
  for(const [dir,current] of [[1,0],[-1,0.2]]){
   await setField('mvcSpeedLimit',3);await setField('mvcTravel',3.14);await setField('mvcOutLimit',current);
   await setField('mvcTargetNumber',0.5+2.5*dir);
   await page.waitForTimeout(1100);
   assert(Math.abs((await lastSetpoint()).p-(0.5+2.5*dir))<1e-9,'ramped out to the far target');
   await setField('mvcSpeedLimit',0.5);
   // Same task as the change, so no control tick slips in between.
   await page.evaluate(()=>{const t=document.getElementById('mvcTravel');t.value='0.1';window.seen=calls.length;t.dispatchEvent(new Event('change'))});
   await page.waitForTimeout(250);
   const after=(await motorCallsSince()).filter(c=>c.op==='setpoint').map(c=>c.values);
   assert(after.length>=3,'kept controlling');
   for(const f of after){assert(Math.abs(f.p-0.5)<=0.1+1e-3,'every frame after narrowing stays within the new travel (takeover 0.5 within feedback quantization): '+f.p);assert.equal(f.v,0.5);assert.equal(f.i,current)}
   assert.equal(await phase(),'控制中');
   await setField('mvcTargetNumber',0.5);await page.waitForTimeout(300);
  }
  await page.click('#mvcEstop');
  assert((await motorCalls()).at(-1).op==='stop','e-stop stops force-position control');
  await page.evaluate(()=>{clearInterval(window.feedTimer);closeMotorDetail()});

  // No reply: retried once, then a manual choice.
  await page.evaluate(()=>{calls.length=0;openMotorDetail(watchedMotors[0]);onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  await page.waitForTimeout(3200);
  assert.equal((await motorCalls()).filter(c=>c.op==='readMode').length,2);
  assert(await page.locator('#mvcManualMode').isVisible());
  await page.selectOption('#mvcManualSelect','velocity');
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['转速控制']);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/手动指定/);
  // The manual drive mode is locked while arming or running: a late change is
  // refused, the choice restored and no other mode's setpoint goes out.
  for(const [armedMode,other] of [['velocity','forcepos'],['forcepos','velocity']]){
   await page.selectOption('#mvcManualSelect',armedMode);
   await startFeed();await page.waitForTimeout(200);
   await page.click('#mvcArm');
   const a=(await motorCalls()).at(-1);assert.equal(a.target.mode,armedMode);
   assert(await page.locator('#mvcManualSelect').isDisabled(),'locked while arming');
   await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),a.key);
   await page.waitForTimeout(200);assert.equal(await phase(),'控制中');
   assert(await page.locator('#mvcManualSelect').isDisabled(),'locked while running');
   await page.evaluate(()=>{window.seen=calls.length});
   await page.evaluate(m=>{const e=document.getElementById('mvcManualSelect');e.value=m;e.dispatchEvent(new Event('change'))},other);
   await page.waitForTimeout(200);
   assert.equal(await page.locator('#mvcManualSelect').inputValue(),armedMode,'late change restored');
   const later=(await motorCallsSince()).filter(c=>c.op==='setpoint');
   assert(later.length>0);
   for(const c of later)assert.deepEqual(Object.keys(c.values),armedMode==='velocity'?['v']:['p','v','i'],'still '+armedMode+' setpoints');
   assert.equal(await phase(),'控制中');
   await page.click('#mvcEstop');await page.evaluate(()=>clearInterval(window.feedTimer));
   assert(!(await page.locator('#mvcManualSelect').isDisabled()),'unlocked after stopping');
  }
  // Back to the placeholder withdraws the manual mode: takeover is off and no arm
  // goes out with the mode the field no longer shows (it used to keep the old one).
  await startFeed();await page.waitForTimeout(200);
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'forcepos');
  assert(!(await page.locator('#mvcArm').isDisabled()),'armable with a manual mode');
  await page.selectOption('#mvcManualSelect','');
  assert(await page.locator('#mvcArm').isDisabled(),'placeholder: no takeover');
  assert.equal(await page.locator('#mvcKinds button').count(),0);
  assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/手动指定|力位混合/);
  await page.evaluate(()=>{window.seen=calls.length;document.getElementById('mvcArm').click()});
  await page.waitForTimeout(100);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0,'no takeover with the withdrawn mode');
  await page.evaluate(()=>clearInterval(window.feedTimer));
  // A new read clears the earlier manual choice: after it times out again the field
  // shows the placeholder, and picking the same mode as before takes effect.
  await page.selectOption('#mvcManualSelect','velocity');
  await page.click('#mvcReadMode');
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'','cleared when the read starts');
  await page.waitForTimeout(3200);
  assert(await page.locator('#mvcManualMode').isVisible());
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'','no stale choice after the timeout');
  assert(await page.locator('#mvcArm').isDisabled(),'no takeover until a mode is picked again');
  await page.selectOption('#mvcManualSelect','velocity');
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['转速控制'],'re-picking the earlier mode applies it');
  // Re-read while the raw feed is not ready yet (100 Hz non-raw telemetry): the
  // manual mode is withdrawn at once and takeover stays off while the read waits.
  await startFeed();await page.evaluate(()=>onNative('telemetryMode',{mode:2,quiet:false,hz:100}));await page.waitForTimeout(200);
  assert(!(await page.locator('#mvcArm').isDisabled()),'armable with the manual mode before the re-read');
  await page.evaluate(()=>{window.seen=calls.length});
  await page.click('#mvcReadMode');await page.waitForTimeout(500);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,0,'still waiting for the raw feed');
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'','old choice cleared at once');
  assert(await page.locator('#mvcManualMode').isHidden());
  assert(await page.locator('#mvcArm').isDisabled(),'no takeover while the read waits');
  assert.equal(await page.locator('#mvcKinds button').count(),0);
  assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/手动指定|速度/);
  await page.evaluate(()=>document.getElementById('mvcArm').click());await page.waitForTimeout(100);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0,'no arm with the withdrawn mode');
  // Raw feed back: the read goes out.
  await page.evaluate(()=>onNative('telemetryMode',{mode:0,quiet:false,hz:0}));await page.waitForTimeout(500);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'read sent once the raw feed is back');
  await page.evaluate(()=>clearInterval(window.feedTimer));
  // A menu opened on the manual field before a re-read (a reconnect re-reads the same
  // way) cannot override the mode read afterwards: the hidden field is locked, its
  // stale rows and late change events are refused, and takeover uses the read mode.
  await page.waitForTimeout(3200);
  assert(await page.locator('#mvcManualMode').isVisible(),'read timed out: manual choice offered');
  await page.evaluate(()=>SelectSheet.open(document.getElementById('mvcManualSelect')));
  await page.evaluate(()=>{window.seen=calls.length;document.getElementById('mvcReadMode').click()});
  await page.waitForTimeout(350);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1);
  assert(await page.locator('#mvcManualMode').isHidden());
  assert(await page.locator('#mvcManualSelect').isDisabled(),'hidden field locked');
  const replyStamp=await page.evaluate(()=>(window.feedStamp||0)+100000);
  await feed(frame(2,0x7ff,[1,0,0x33,0x0a],replyStamp),frame(1,0x11,[1,0,0x33,0x0a,1,0,0,0],replyStamp+5));
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/);
  await page.locator('.select-sheet-option',{hasText:/^速度$/}).click();
  assert(!(await page.evaluate(()=>SelectSheet.isOpen())));
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/,'stale menu row refused');
  await page.evaluate(()=>{const e=document.getElementById('mvcManualSelect');e.value='velocity';e.dispatchEvent(new Event('change'))});
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/,'late change refused');
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'');
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['力矩控制','转速控制','位置控制']);
  await startFeed();await page.waitForTimeout(200);
  await page.click('#mvcArm');
  assert.equal((await motorCalls()).filter(c=>c.op==='arm').at(-1).target.mode,'mit','takeover with the mode read from the device');
  await page.click('#mvcEstop');await page.evaluate(()=>clearInterval(window.feedTimer));
  // A later read that times out offers the manual choice again, and it works.
  await page.click('#mvcReadMode');await page.waitForTimeout(3200);
  assert(await page.locator('#mvcManualMode').isVisible());
  assert(!(await page.locator('#mvcManualSelect').isDisabled()),'manual choice usable again');
  await page.selectOption('#mvcManualSelect','velocity');
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['转速控制']);
  // Reconnect: the drive may have been reconfigured while the link was down. The
  // manual mode from before the drop is withdrawn as soon as the link changes,
  // before the delayed re-read goes out: a takeover click right after the reconnect
  // (Codex measured ~157 ms) sends nothing, then the read goes out once, and the
  // manual choice is offered again only after that read times out.
  const reconnect=async(gapMs)=>{
   // gapMs null: drop, connecting and ready replayed in one page task, between two
   // housekeeping ticks (backlogged notifications arriving together).
   if(gapMs===null)return page.evaluate(()=>{onNative('state',{value:'idle',message:'已断开'});onNative('state',{value:'connecting'});
    window.seen=calls.length;onNative('state',{value:'ready',name:'CAN',transport:'ble'});onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
   await page.evaluate(()=>onNative('state',{value:'idle',message:'已断开'}));
   await page.waitForTimeout(gapMs);
   await page.evaluate(()=>{window.seen=calls.length;onNative('state',{value:'ready',name:'CAN',transport:'ble'});onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  };
  await startFeed();await page.waitForTimeout(200);
  assert(!(await page.locator('#mvcArm').isDisabled()),'armable with the manual mode before the drop');
  await reconnect(250);
  // Click before the 100 ms housekeeping tick has seen the reconnect: refused at the click.
  await page.evaluate(()=>document.getElementById('mvcArm').click());
  await page.waitForTimeout(150);
  await page.evaluate(()=>document.getElementById('mvcArm').click());
  assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0,'no takeover with the mode from before the drop');
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,0,'read still delayed');
  assert(await page.locator('#mvcArm').isDisabled());
  assert(await page.locator('#mvcManualMode').isHidden());
  assert(await page.locator('#mvcManualSelect').isDisabled(),'manual field locked until the re-read ends');
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'');
  assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/手动指定|速度/);
  await page.waitForTimeout(300);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'then the read goes out');
  assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0);
  await page.waitForTimeout(3000);
  assert(await page.locator('#mvcManualMode').isVisible(),'manual choice offered after the read times out');
  assert(!(await page.locator('#mvcManualSelect').isDisabled()));
  // A menu opened before the drop: picking its stale row right after the reconnect
  // and then takeover also sends nothing.
  await page.selectOption('#mvcManualSelect','velocity');
  assert(!(await page.locator('#mvcArm').isDisabled()));
  await page.evaluate(()=>SelectSheet.open(document.getElementById('mvcManualSelect')));
  await reconnect(250);
  await page.locator('.select-sheet-option',{hasText:/^速度$/}).click();
  await page.evaluate(()=>document.getElementById('mvcArm').click());
  await page.waitForTimeout(150);
  await page.evaluate(()=>document.getElementById('mvcArm').click());
  assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0,'stale menu row and takeover refused after reconnect');
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'');
  assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/手动指定|速度/);
  await page.waitForTimeout(300);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'one read after the reconnect');
  // Drop and recovery notified back to back in one task (Codex: 31.5 ms apart on a
  // phone): both are handled as they arrive, so the mode is withdrawn and re-read.
  for(const staleMenu of [false,true]){
   await page.waitForTimeout(3000);
   assert(await page.locator('#mvcManualMode').isVisible(),'read timed out: manual choice offered');
   await page.selectOption('#mvcManualSelect','velocity');
   assert(!(await page.locator('#mvcArm').isDisabled()),'armable with the manual mode before the drop');
   if(staleMenu)await page.evaluate(()=>SelectSheet.open(document.getElementById('mvcManualSelect')));
   await reconnect(null);
   if(staleMenu)await page.locator('.select-sheet-option',{hasText:/^速度$/}).click();
   assert(await page.locator('#mvcArm').isDisabled(),'same-task reconnect: takeover off at once');
   await page.evaluate(()=>document.getElementById('mvcArm').click());
   await page.waitForTimeout(150);
   await page.evaluate(()=>document.getElementById('mvcArm').click());
   assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0,'same-task reconnect'+(staleMenu?' + stale menu':'')+': no takeover');
   assert.equal(await page.locator('#mvcManualSelect').inputValue(),'');
   assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/手动指定|速度/);
   await page.waitForTimeout(500);
   assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'same-task reconnect: re-read once');
   assert.equal((await motorCallsSince()).filter(c=>c.op==='arm').length,0);
  }
  await page.evaluate(()=>clearInterval(window.feedTimer));
  // Release check on fab83e4: after a reconnect the device confirmed the raw
  // subscription again right after the CTRL_MODE answer, which cleared motor.mode
  // before the 100 ms poll saw it; the read was retried and, with no second answer,
  // the MIT just read was replaced by 未读到. The answer now counts as it arrives.
  let answerStamp=await page.evaluate(()=>(window.feedStamp||0)+200000);
  const modeAnswer=(raw,ack)=>{answerStamp+=10;return page.evaluate(([h,ack])=>{for(const x of h)processPacket(x,0);if(ack)onNative('telemetryMode',{mode:0,quiet:false,hz:0})},
   [[frame(2,0x7ff,[1,0,0x33,0x0a],answerStamp),frame(1,0x11,[1,0,0x33,0x0a,raw,0,0,0],answerStamp+5)],ack])};
  await page.waitForTimeout(3000);
  await reconnect(250);
  await page.waitForTimeout(450);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1);
  await modeAnswer(1,true);
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/,'answer kept although telemetry was confirmed right after it');
  await page.waitForTimeout(2800);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'no second read after the answer');
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/,'MIT not replaced by 未读到');
  assert(await page.locator('#mvcManualMode').isHidden());
  // An answer that lands after the first try timed out, while the retry waits, also counts.
  await reconnect(250);
  await page.waitForTimeout(1800);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,2,'first try timed out, retried');
  await modeAnswer(2,false);
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/位置速度（已读取）/);
  await page.waitForTimeout(1500);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,2);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/位置速度（已读取）/);
  // An answer to a read from before the drop is not taken after the reconnect.
  await reconnect(250);
  await modeAnswer(1,false);
  await page.waitForTimeout(150);
  assert.doesNotMatch(await page.locator('#mvcDriveMode').textContent(),/已读取/,'stale answer from before the drop ignored');
  // Codex review 1 (PR 54): a manual pick ends the read. Another node on the bus
  // asking the same drive gets a MIT answer; withdrawing the manual pick afterwards
  // must leave the mode unknown and takeover off, not take that answer.
  await page.waitForTimeout(3000);
  assert.equal(await page.locator('#mvcDriveMode').textContent(),'未读到');
  await page.selectOption('#mvcManualSelect','velocity');
  await modeAnswer(1,false);
  await page.waitForTimeout(450);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/速度/,'manual pick kept');
  await page.selectOption('#mvcManualSelect','');
  await page.waitForTimeout(250);
  assert.equal(await page.locator('#mvcDriveMode').textContent(),'未读到','answer after the manual pick not taken');
  assert(await page.locator('#mvcArm').isDisabled(),'takeover stays off');
  assert(await page.locator('#mvcManualMode').isVisible());
  // Codex review 2 (PR 54): 重新读取 within the 250 ms after a reconnect cancels the
  // scheduled automatic read, so one answer settles it and no second request follows.
  await reconnect(250);
  await page.waitForTimeout(85);
  await page.evaluate(()=>document.getElementById('mvcReadMode').click());
  await modeAnswer(1,false);
  await page.waitForTimeout(150);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/);
  await page.waitForTimeout(3000);
  assert.equal((await motorCallsSince()).filter(c=>c.op==='readMode').length,1,'manual read after reconnect: one request');
  assert.match(await page.locator('#mvcDriveMode').textContent(),/MIT（已读取）/,'still MIT after 3 s');
  // Once answered, the read is over: a repeated answer (another node's query) does
  // not rebuild the panel under a field being edited.
  await page.evaluate(()=>{window.limitField=document.getElementById('mvcSpeedLimit');limitField.value='2'});
  await modeAnswer(1,false);
  await page.waitForTimeout(250);
  assert(await page.evaluate(()=>limitField.isConnected&&limitField.value==='2'),'field not rebuilt, edit kept');
  // Reopening the detail page starts from the placeholder too.
  await page.evaluate(()=>{closeMotorDetail();openMotorDetail(watchedMotors[0])});
  assert.equal(await page.locator('#mvcManualSelect').inputValue(),'');
  await page.evaluate(()=>closeMotorDetail());

  // UART data: no CTRL_MODE read is sent.
  await page.evaluate(()=>{window.uartMode=true;calls.length=0;openMotorDetail(watchedMotors[0]);onNative('telemetryMode',{mode:0,quiet:false,hz:0})});
  await page.waitForTimeout(500);
  assert.equal((await motorCalls()).filter(c=>c.op==='readMode').length,0);
  assert.match(await page.locator('#mvcDriveMode').textContent(),/UART/);
  await page.evaluate(()=>{window.uartMode=false;closeMotorDetail()});

  // DJI: no mode read, no raw feed, open-loop current plus host PID.
  await page.evaluate(()=>{calls.length=0;openMotorDetail(watchedMotors[1])});
  assert.equal((await lastDashboard())[1].portFeedback,false);
  assert.deepEqual(await page.locator('#mvcKinds button').allTextContents(),['电流控制','转速控制','位置控制']);
  assert(await page.locator('#mvcReadMode').isHidden());
  await page.click('#mvcKinds button:nth-child(3)');await page.waitForTimeout(100);
  assert(await page.locator('#mvcTargetNumber').isDisabled(),'DJI: no rotor angle yet, no position target');
  await page.click('#mvcArm');
  const djiArm=(await motorCalls()).at(-1);assert.equal(djiArm.target.mode,undefined);
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),djiArm.key);
  // C620 ID 2 feedback 0x202 in detail samples (event 11), rotor at 100°, 0 rpm.
  await page.evaluate(()=>onNative('telemetryMode',{mode:2,quiet:false,hz:100}));
  await page.evaluate(()=>{window.djiStamp=5000;window.djiFeed=()=>{const b=new Array(20).fill(0);b[0]=1;b[1]=11;b[3]=8;const raw=Math.round((window.djiAngle??100)*8192/360);b[8]=raw>>8;b[9]=raw&255;b[14]=30;window.djiStamp+=10;const s=window.djiStamp;b[16]=s&255;b[17]=(s>>8)&255;
   motorDetailSample({key:JSON.stringify(watchedMotors[1].config),hex:b.map(x=>x.toString(16).padStart(2,'0')).join(''),age:0})};window.djiTimer=setInterval(window.djiFeed,10)});
  await page.waitForTimeout(200);
  assert.equal(await phase(),'控制中');
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(1),'100.0','starts at the rotor angle');
  await page.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='190';t.dispatchEvent(new Event('change'))});
  await page.waitForTimeout(300);
  const dji=(await motorCalls()).filter(c=>c.op==='setpoint').at(-1);
  assert(Number.isInteger(dji.values.raw)&&dji.values.raw>0&&dji.values.raw<=3000,'position cascade → positive current within 3000');
  await page.screenshot({path:process.env.MOTOR_VISUAL_DJI_SCREENSHOT||'/tmp/motor-visual-dji.png',fullPage:false});
  // Running position readout keeps the fine target precision (travel ±0.01° → finest step 0.00001°).
  const setInput=(id,v)=>page.evaluate(([i,x])=>{const t=document.getElementById(i);t.value=x;t.dispatchEvent(new Event('change'))},[id,String(v)]);
  await setInput('mvcTravel',0.01);await page.click('#mvcZero');
  await page.click('#mvcSteps button:nth-child(1)');
  const fine0=Number(await page.locator('#mvcTargetNumber').inputValue());
  await page.click('#mvcPlus');await page.waitForTimeout(300);
  const fineText=await page.locator('#mvcTargetNumber').inputValue();
  assert.equal(Number(fineText),Number((fine0+.00001).toPrecision(12)),'finest step 0.00001°');
  assert.equal(await page.locator('#mvcTargetValue').textContent(),fineText+' °','running readout shows the same precision');
  // Switching to position control with the motor outside the travel window is
  // refused (no clamped target, no new output), at both ends; inside it holds.
  await setInput('mvcTravel',20);
  await page.click('#mvcKinds button:nth-child(1)');await page.waitForTimeout(100);await setInput('mvcTargetNumber',0);
  for(const angle of [124,76]){
   await page.evaluate(a=>{window.djiAngle=a},angle);await page.waitForTimeout(300);
   assert.equal(await phase(),'控制中','within the trip tolerance');
   await page.evaluate(()=>{calls.length=0});
   await page.click('#mvcKinds button:nth-child(3)');await page.waitForTimeout(100);await page.waitForTimeout(200);
   assert.equal(await page.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'电流控制','stays in current control at '+angle+'°');
   assert.match(await page.locator('#mvcStatus').textContent(),/超出位置目标范围/);
   const after=(await motorCalls()).filter(c=>c.op==='setpoint');
   assert(after.length>0&&after.every(c=>c.values.raw===0),'no output from a clamped target at '+angle+'°');
  }
  // Out-of-window feedback that lands after the last control step, with the
  // click before the next one: the switch is checked against that sample.
  await page.evaluate(()=>{window.djiAngle=100});await page.waitForTimeout(300);
  for(const angle of [121,79]){
   const result=await page.evaluate(a=>{
    clearInterval(window.djiTimer);calls.length=0;window.djiAngle=a;
    const b=new Array(20).fill(0);b[0]=1;b[1]=11;b[3]=8;const raw=Math.round(a*8192/360);b[8]=raw>>8;b[9]=raw&255;b[14]=30;window.djiStamp+=10;const s=window.djiStamp;b[16]=s&255;b[17]=(s>>8)&255;
    motorDetailSample({key:JSON.stringify(watchedMotors[1].config),hex:b.map(x=>x.toString(16).padStart(2,'0')).join(''),age:0});
    const fed=watchedMotors[1].feedback.values.position;
    document.querySelector('#mvcKinds button:nth-child(3)').click();
    window.djiTimer=setInterval(window.djiFeed,10);
    return fed;
   },angle);
   assert(Math.abs(result-angle)<0.1,'sample reached the page before the click: '+result);
   await page.waitForTimeout(250);
   assert.equal(await page.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'电流控制','refused at '+angle+'° (sample between steps)');
   const after=(await motorCalls()).filter(c=>c.op==='setpoint');
   assert(after.length>0&&after.every(c=>c.values.raw===0),'zero output after the refused switch at '+angle+'°');
   await page.evaluate(()=>{window.djiAngle=100});await page.waitForTimeout(200);
  }
  // Position, then back to current before the next control step: the last
  // choice wins, nothing switches and the output stays 0 as the motor moves.
  await page.evaluate(()=>{calls.length=0;const k=document.querySelectorAll('#mvcKinds button');k[2].click();k[0].click()});
  await page.waitForTimeout(150);
  assert.equal(await page.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'电流控制','reselecting the running kind cancels the pending switch');
  await page.evaluate(()=>{window.djiAngle=102});await page.waitForTimeout(200);
  assert((await motorCalls()).filter(c=>c.op==='setpoint').every(c=>c.values.raw===0),'still zero current after the motor moves');
  // Position, then speed before the next step: the later choice replaces the earlier one.
  await page.evaluate(()=>{const k=document.querySelectorAll('#mvcKinds button');k[2].click();k[1].click()});
  await page.waitForTimeout(150);
  assert.equal(await page.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'转速控制','later choice replaces the pending one');
  await page.click('#mvcKinds button:nth-child(1)');await page.waitForTimeout(100);await setInput('mvcTargetNumber',0);
  await page.evaluate(()=>{window.djiAngle=110});await page.waitForTimeout(300);
  await page.click('#mvcKinds button:nth-child(3)');await page.waitForTimeout(100);await page.waitForTimeout(200);
  assert.equal(await page.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'位置控制');
  assert.equal(Number(await page.locator('#mvcTargetNumber').inputValue()).toFixed(1),'110.0','inside the window: target = present position');
  await page.evaluate(()=>{delete window.djiAngle});
  // Turning developer mode off stops and hides the panel.
  await page.evaluate(()=>{calls.length=0;onNative('developerMode',{enabled:false})});
  assert((await motorCalls()).some(c=>c.op==='stop'));
  assert(await page.locator('#mvcPanel').isHidden());assert(await page.locator('#mvcEstop').isHidden());
  await page.evaluate(()=>clearInterval(window.djiTimer));
  assert.deepEqual(errors,[]);

  // Desktop: the injected motor_control.js owns the session; same panel, object requests.
  const desk=await browser.newPage({viewport:{width:1280,height:900},deviceScaleFactor:2}),deskErrors=[];desk.on('pageerror',e=>deskErrors.push(String(e)));
  await desk.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await desk.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{window.calls.push([name,...args])}})});
  await desk.goto('https://app.local/index.html');
  for(const file of ['desktop.js','motor_control.js'])await desk.addScriptTag({path:resolve(__dirname,'../desktop/can_scope',file)});
  await desk.evaluate(()=>{document.body.classList.add('desktop-app');onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'gm6020',id:1,canPort:1});openMotorDetail(watchedMotors[0]);onNative('telemetryMode',{mode:2,quiet:false,hz:100})});
  assert(await desk.locator('#mvcPanel').isVisible());
  assert.deepEqual(await desk.locator('#mvcKinds button').allTextContents(),['电压控制','转速控制','位置控制']);
  await desk.click('#mvcKinds button:nth-child(2)');await desk.waitForTimeout(100);
  await desk.click('#mvcArm');
  const deskCalls=()=>desk.evaluate(()=>calls.filter(c=>c[0]==='motorControl').map(c=>c[1]));
  const deskArm=(await deskCalls()).at(-1);
  assert.equal(typeof deskArm,'object','desktop requests are objects');assert.equal(deskArm.op,'arm');
  await desk.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),deskArm.key);
  await desk.evaluate(()=>{window.gmStamp=1;setInterval(()=>{const b=new Array(20).fill(0);b[0]=1;b[1]=11;b[3]=8;b[8]=4;b[11]=0;b[14]=30;window.gmStamp+=10;const s=window.gmStamp;b[16]=s&255;b[17]=(s>>8)&255;
   motorDetailSample({key:JSON.stringify(watchedMotors[0].config),hex:b.map(x=>x.toString(16).padStart(2,'0')).join(''),age:0})},10)});
  await desk.waitForTimeout(200);
  assert.equal(await desk.locator('#mvcPhase').textContent(),'控制中');
  await desk.evaluate(()=>{const t=document.getElementById('mvcTargetNumber');t.value='60';t.dispatchEvent(new Event('change'))});
  await desk.waitForTimeout(600);
  const gm=(await deskCalls()).filter(c=>c.op==='setpoint').at(-1);
  assert(gm.values.raw>0&&gm.values.raw<=6000&&gm.ttl===300,'GM6020 speed PID → voltage within the 6000 default');
  await desk.screenshot({path:process.env.MOTOR_VISUAL_DESKTOP_SCREENSHOT||'/tmp/motor-visual-desktop.png'});
  await desk.keyboard.press('Escape');
  assert.equal(await desk.locator('#mvcPhase').textContent(),'未接管');
  assert((await deskCalls()).some(c=>c.op==='stop'));
  assert.deepEqual(deskErrors,[]);
  console.log('Motor visual control: PID / unwrap / mode specs, CTRL_MODE read via raw feed, MIT / position-speed / velocity / force-position / DJI controls, TTL setpoints, limits and every stop path PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
