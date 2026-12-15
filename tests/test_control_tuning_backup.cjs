// Developer-mode visual control tuning (PID, limits, kind, loop rate) is saved
// per motor and drive mode, exported with the channel config and restored on
// import. Importing never sends anything to the device.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');

globalThis.Motors=require('../android/app/src/main/assets/motors.js');
const IO=require('../android/app/src/main/assets/config_io.js');
{
 const motors=[{profile:'c620',name:'轮',id:1,feedbackId:0x201},{profile:'dm4310',name:'关节',id:1,master:0x11,feedbackId:0x11,mode:'mit',limits:{p:12.5,v:30,t:10}}];
 const pid={kp:1,ki:2,kd:0};
 const base={slot:1,name:'x',address:'',historyLimits:{rx:300,tx:300},motors};
 const dji=IO.motorRateKey(motors[0]),dm=IO.motorRateKey(motors[1]);
 const tuning={[dji]:{dji:{kind:'speed',outLimit:2000,speedLimit:900,travel:720,rate:100,speed:pid,position:pid,command:{current:16384}},mit:{kind:'torque'}},
  [dm]:{mit:{kind:'position',outLimit:2,speedLimit:4,travel:3,speed:pid,position:pid},velocity:{kind:'speed',speedLimit:5},forcepos:{kind:'position',outLimit:.2,speedLimit:2},hybrid:{kind:'torque'}},
  'c620:9:521':{dji:{kind:'torque'}}};
 const c=IO.channel({...base,controlTuning:tuning});
 assert.deepEqual(Object.keys(c.controlTuning).sort(),[dji,dm].sort(),'tuning of motors not in the roster is dropped');
 assert.deepEqual(Object.keys(c.controlTuning[dji]),['dji'],'only the modes of the motor family are kept');
 assert.deepEqual(Object.keys(c.controlTuning[dm]).sort(),['forcepos','mit','velocity']);
 assert.deepEqual(c.controlTuning[dm].forcepos,{kind:'position',outLimit:.2,speedLimit:2},'force-position tuning is kept');
 assert.equal(c.controlTuning[dji].dji.command,undefined,'unknown fields are dropped');
 assert.equal(c.controlTuning[dji].dji.rate,100);
 assert.equal(IO.channel(base).controlTuning,undefined,'files without tuning stay valid');
 for(const bad of [{kind:'fly'},{outLimit:-1},{speedLimit:'1'},{travel:2e6},{rate:20},{speed:{kp:1,ki:1}},{position:{kp:NaN,ki:0,kd:0}},{speed:[]}])
  assert.throws(()=>IO.channel({...base,controlTuning:{[dji]:{dji:bad}}}),undefined,JSON.stringify(bad));
 assert.throws(()=>IO.channel({...base,controlTuning:[]}));
 assert.throws(()=>IO.channel({...base,controlTuning:{[dji]:'x'}}));
}

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const ctx=await browser.newContext({viewport:{width:390,height:844}}),errors=[];
  await ctx.route('https://**/*',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await ctx.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{window.calls.push([name,...args])}})});
  const open=async origin=>{const page=await ctx.newPage();page.on('pageerror',e=>errors.push(String(e)));await page.goto('https://'+origin+'/index.html');return page};
  const set=(page,id,value)=>page.evaluate(([id,value])=>{const e=document.getElementById(id);e.value=value;e.dispatchEvent(new Event('change'))},[id,value]);
  const fields=page=>page.evaluate(()=>['mvcOutLimit','mvcSpeedLimit','mvcTravel','mvcSpKp','mvcSpKi','mvcSpKd','mvcPosKp','mvcPosKi','mvcPosKd','mvcRate'].map(id=>document.getElementById(id).value));

  const source=await open('source.local');
  await source.evaluate(()=>{onNative('state',{value:'ready',name:'CAN',transport:'ble'});commitWatch({profile:'c620',name:'左轮',id:1,canPort:1});commitWatch({profile:'gm6020',name:'云台',id:2,canPort:1});onNative('developerMode',{enabled:true});openMotorDetail(watchedMotors[0])});
  assert(await source.locator('#mvcPanel').isVisible());
  const defaults=await fields(source);
  await set(source,'mvcSpKp','7.5');await set(source,'mvcSpKi','55');await set(source,'mvcPosKp','2.25');
  await set(source,'mvcOutLimit','2500');await set(source,'mvcSpeedLimit','800');await set(source,'mvcRate','100');
  await source.click('#mvcKinds button:nth-child(3)');
  const tuned=await fields(source);
  assert.notDeepEqual(tuned,defaults);
  assert.deepEqual(tuned,['2500','800','36000','7.5','55','0','2.25','0','0','100']);

  // Another motor keeps its own defaults; coming back restores the first motor's values.
  await source.evaluate(()=>{closeMotorDetail();openMotorDetail(watchedMotors[1])});
  assert.equal(await source.locator('#mvcSpKp').inputValue(),'30','GM6020 default speed Kp');
  assert.equal(await source.locator('#mvcRate').inputValue(),'50','an untuned motor starts at 50 Hz, not the previous motor\'s rate');
  await set(source,'mvcSpKp','31');
  assert.equal(await source.evaluate(()=>ConfigIO.exportChannel(1,'','').controlTuning[ConfigIO.motorRateKey(watchedMotors[1].config)].dji.rate),50);
  await source.evaluate(()=>{closeMotorDetail();openMotorDetail(watchedMotors[0])});
  assert.deepEqual(await fields(source),tuned,'saved tuning restored when the detail page reopens');
  assert.equal(await source.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'位置控制');

  // Export → validate as the import does → install into a fresh channel origin.
  const exported=await source.evaluate(()=>ConfigIO.exportChannel(1,'底盘',''));
  const key=await source.evaluate(()=>ConfigIO.motorRateKey(watchedMotors[0].config));
  assert.deepEqual(exported.controlTuning[key].dji,{kind:'position',outLimit:2500,speedLimit:800,travel:36000,speed:{kp:7.5,ki:55,kd:0},position:{kp:2.25,ki:0,kd:0},rate:100});
  assert.equal(exported.controlTuning[key].dji.target,undefined,'the target is never exported');
  const parsed=await source.evaluate(text=>ConfigIO.parse(text),JSON.stringify({format:'can-scope-config',version:1,channels:[exported]}));
  assert.deepEqual(parsed.channels[0].controlTuning,exported.controlTuning);

  const target=await open('target.local');
  assert.deepEqual(await target.evaluate(c=>ConfigIO.install(c,'rev-1'),parsed.channels[0]),{ok:true,reload:true});
  await target.reload();
  assert.equal(await target.evaluate(()=>calls.filter(c=>c[0]==='motorControl').length),0,'import sends no motor commands');
  // Edits elsewhere in the channel record keep the tuning.
  await target.evaluate(()=>{$('rxLimit').value=50;applyHistoryLimits()});
  await target.evaluate(()=>{onNative('state',{value:'ready',name:'CAN',transport:'ble'});onNative('developerMode',{enabled:true});openMotorDetail(watchedMotors[0])});
  assert.deepEqual(await fields(target),tuned,'imported tuning appears in the visual control panel');
  assert.equal(await target.evaluate(()=>calls.filter(c=>c[0]==='motorControl').length),0,'opening the restored panel sends nothing');

  // Removing a motor drops its tuning from the next save and export.
  await target.evaluate(()=>{closeMotorDetail();openMotorDetail(watchedMotors[1])});
  await set(target,'mvcSpKp','12');
  const gmKey=await target.evaluate(()=>ConfigIO.motorRateKey(watchedMotors[1].config));
  await target.evaluate(()=>{closeMotorDetail();watchedMotors.splice(0,1);saveWatchedMotors();openMotorDetail(watchedMotors[0])});
  await set(target,'mvcSpKp','13');
  const after=await target.evaluate(()=>ConfigIO.exportChannel(1,'底盘','').controlTuning);
  assert.deepEqual(Object.keys(after),[gmKey]);assert.equal(after[gmKey].dji.speed.kp,13);

  // Removing a motor drops its tuning at once; undo brings it back; a new motor at the same address starts from defaults.
  const removal=await open('removal.local');
  await removal.evaluate(()=>{commitWatch({profile:'c620',name:'A',id:1,canPort:1});onNative('developerMode',{enabled:true});openMotorDetail(watchedMotors[0])});
  await set(removal,'mvcSpKp','7.5');
  const aKey=await removal.evaluate(()=>ConfigIO.motorRateKey(watchedMotors[0].config));
  await removal.evaluate(()=>{closeMotorDetail();removeWatchedMotor(watchedMotors[0])});
  assert.deepEqual(await removal.evaluate(()=>ConfigIO.readField('controlTuning')),{},'stored tuning pruned with the roster');
  // A storage failure during undo changes nothing and keeps the undo available.
  const beforeUndo=await removal.evaluate(()=>localStorage.getItem('canScopeChannelV1'));
  await removal.evaluate(()=>{window.realSet=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new DOMException('quota','QuotaExceededError')}});
  await removal.evaluate(()=>undoWatchRemove());
  await removal.evaluate(()=>{Storage.prototype.setItem=window.realSet});
  assert.equal(await removal.evaluate(()=>localStorage.getItem('canScopeChannelV1')),beforeUndo,'nothing half-written');
  assert.equal(await removal.evaluate(()=>watchedMotors.length),0,'page roster unchanged');
  assert(await removal.locator('#rosterUndo').isVisible(),'undo still offered');
  assert.match(await removal.locator('#rosterResult').textContent(),/恢复失败/);
  await removal.evaluate(()=>undoWatchRemove());
  assert.equal(await removal.evaluate(()=>watchedMotors.length),1);
  assert(await removal.locator('#rosterUndo').isHidden());
  assert.deepEqual(await removal.evaluate(()=>ConfigIO.readField('watchedMotors').map(c=>c.name)),['A']);
  assert.equal(await removal.evaluate(k=>ConfigIO.readField('controlTuning')[k].dji.speed.kp,aKey),7.5,'undo restores the tuning');
  await removal.evaluate(()=>openMotorDetail(watchedMotors[0]));
  assert.equal(await removal.locator('#mvcSpKp').inputValue(),'7.5');
  await removal.evaluate(()=>closeMotorDetail());
  await removal.evaluate(()=>{removeWatchedMotor(watchedMotors[0]);commitWatch({profile:'c620',name:'B',id:1,canPort:1});openMotorDetail(watchedMotors[0])});
  assert.equal(await removal.locator('#mvcSpKp').inputValue(),'4','re-added address gets the C620 default');

  // Damiao: a drive mode opened for the first time starts at 50 Hz and its own defaults.
  const dm=await open('dm.local');
  await dm.evaluate(()=>{commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:1});onNative('developerMode',{enabled:true});openMotorDetail(watchedMotors[0])});
  // The manual field is offered (and accepts a choice) only after a mode read failed;
  // this page has no device, so let the first read attempt pass and show the field.
  await dm.waitForTimeout(400);await dm.evaluate(()=>{document.getElementById('mvcManualMode').hidden=false});
  await set(dm,'mvcManualSelect','mit');
  await set(dm,'mvcRate','100');await set(dm,'mvcSpeedLimit','4');
  await set(dm,'mvcManualSelect','velocity');
  assert.equal(await dm.locator('#mvcRate').inputValue(),'50');
  await set(dm,'mvcSpeedLimit','3');
  const dmTuning=await dm.evaluate(()=>ConfigIO.exportChannel(1,'','').controlTuning[ConfigIO.motorRateKey(watchedMotors[0].config)]);
  assert.equal(dmTuning.mit.rate,100);assert.equal(dmTuning.mit.speedLimit,4);
  assert.equal(dmTuning.velocity.rate,50);assert.equal(dmTuning.velocity.speedLimit,3);
  await set(dm,'mvcManualSelect','mit');
  assert.equal(await dm.locator('#mvcRate').inputValue(),'100','switching back restores the MIT rate');

  // Out-of-range PID input is rejected and not saved.
  await set(target,'mvcSpKp','2000000');
  assert.equal(await target.evaluate(k=>ConfigIO.readField('controlTuning')[k].dji.speed.kp,gmKey),13);
  // A zero output limit (allowed minimum) saves, shows a zero step and reopens.
  const zero=await open('zero.local');
  await zero.evaluate(()=>{onNative('state',{value:'ready',name:'CAN',transport:'ble'});commitWatch({profile:'c620',name:'Z',id:3,canPort:1});onNative('developerMode',{enabled:true});openMotorDetail(watchedMotors[0])});
  const zeroKey=await zero.evaluate(()=>ConfigIO.motorRateKey(watchedMotors[0].config)),savedOut=()=>zero.evaluate(k=>ConfigIO.readField('controlTuning')[k].dji.outLimit,zeroKey);
  assert.equal(await zero.locator('#mvcKinds button[aria-pressed="true"]').textContent(),'电流控制');
  await set(zero,'mvcOutLimit','1200');assert.equal(await savedOut(),1200);
  await set(zero,'mvcOutLimit','0');assert.equal(await savedOut(),0,'zero limit is saved');
  assert.equal((await zero.locator('#mvcPlus').textContent()).trim(),'＋ 0');
  assert.deepEqual(await zero.locator('#mvcSteps button').allTextContents(),['0 raw','0 raw','0 raw']);
  assert.equal(await zero.locator('#mvcTargetNumber').inputValue(),'0');
  await zero.evaluate(()=>{closeMotorDetail();openMotorDetail(watchedMotors[0])});
  assert.equal(await zero.locator('#mvcOutLimit').inputValue(),'0','zero limit reopens as 0');
  assert.equal((await zero.locator('#mvcPlus').textContent()).trim(),'＋ 0');
  assert.equal(await zero.evaluate(()=>ConfigIO.exportChannel(1,'','').controlTuning[ConfigIO.motorRateKey(watchedMotors[0].config)].dji.outLimit),0,'and exports as 0');
  assert.deepEqual(errors,[]);
  console.log('Control tuning backup: per-motor/per-mode save, restore on reopen, export/parse/install round trip, roster pruning, removal / undo (incl. storage failure) / re-add, per-mode default rate, validation, no motor commands PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
