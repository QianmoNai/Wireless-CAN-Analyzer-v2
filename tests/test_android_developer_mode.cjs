const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:390,height:844},deviceScaleFactor:2}),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  // Android's JavascriptInterface takes strings: every motor request is JSON text.
  await page.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{if(name!=='dashboard')window.calls.push([name,...args])}})});
  await page.goto('https://app.local/index.html');
  const motorCalls=()=>page.evaluate(()=>calls.filter(c=>c[0]==='motorControl').map(c=>{if(typeof c[1]!=='string')throw Error('non-string motor request');return JSON.parse(c[1])}));
  assert(await page.locator('#androidMotorPanel').isHidden());
  await page.evaluate(()=>{showTab('app-settings');document.getElementById('androidDeveloperSwitch').click()});
  assert(!(await page.locator('#androidDeveloperSwitch').isChecked()),'the native dialog decides');
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c[0]==='setDeveloperMode')),[['setDeveloperMode',true]]);
  await page.evaluate(()=>{
   onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:2});
   commitWatch({profile:'c620',id:6,canPort:1});
   commitWatch({profile:'gm3510',id:1,canPort:1});
   showTab('motor');
  });
  assert(await page.locator('#androidDeveloperSwitch').isChecked());
  assert(await page.locator('#androidMotorPanel').isVisible());
  assert.equal(await page.locator('#androidMotorTarget option').count(),2,'GM3510 is excluded');
  assert.equal(await page.locator('#androidMotorFields input').count(),5);
  await page.click('#androidMotorArm');
  const arm=(await motorCalls()).at(-1);
  assert.equal(arm.op,'arm');assert.equal(arm.target.canPort,2);assert.equal(arm.target.mode,'mit');assert.equal(arm.target.limits.t,10);
  await page.evaluate(()=>onNative('motorControl',{armed:false,pending:true,message:'正在启用设备端看门狗…'}));
  assert(await page.locator('#androidMotorArm').isDisabled(),'arm stays disabled while pending');
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),arm.key);
  assert(await page.locator('#androidMotorTarget').isDisabled());
  assert(!(await page.locator('#androidMotorSend').isDisabled()));
  await page.fill('#amV','1.5');await page.click('#androidMotorSend');
  assert.deepEqual((await motorCalls()).at(-1),{op:'setpoint',values:{p:0,v:1.5,kp:0,kd:0,t:0},hz:50});
  await page.fill('#amT','');await page.click('#androidMotorSend');
  assert.equal((await motorCalls()).at(-1).op,'setpoint','empty field is not sent as zero');
  assert.equal((await motorCalls()).filter(c=>c.op==='setpoint').length,1);
  await page.fill('#amT','0');
  await page.screenshot({path:process.env.ANDROID_MOTOR_SCREENSHOT||'/tmp/android-motor-control.png',fullPage:false});
  await page.waitForTimeout(600);
  assert((await motorCalls()).filter(c=>c.op==='keepalive').length>=2);
  await page.evaluate(()=>{calls.length=0});await page.click('#androidMotorStop');
  assert((await motorCalls()).some(c=>c.op==='stop'));
  await page.evaluate(()=>onNative('motorControl',{armed:false,stopSent:true,message:'已停止，已发出停止 / 失能指令'}));
  assert(await page.locator('#androidMotorSend').isDisabled());
  const before=await page.evaluate(()=>calls.length);await page.waitForTimeout(400);
  assert.equal(await page.evaluate(n=>calls.slice(n).filter(c=>c[0]==='motorControl').length,before),0,'no keepalive after stop');
  // A device-side trip shows a toast and ends control.
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),arm.key);
  await page.evaluate(()=>onNative('motorControl',{armed:false,tripped:true,toast:true,message:'设备端看门狗：上位机心跳超时；保护已触发'}));
  assert(await page.locator('#toast').isVisible());
  assert(await page.locator('#androidMotorStop').isDisabled());
  // Removing the configuration of a controlled motor stops it.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;removeWatchedMotor(watchedMotors[0])},arm.key);
  assert((await motorCalls()).some(c=>c.op==='stop'));
  // Disconnect ends the page-side session.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});onNative('state',{value:'idle',message:'已断开'})},arm.key);
  assert(await page.locator('#androidMotorStop').isDisabled());
  await page.evaluate(()=>onNative('developerMode',{enabled:false}));
  assert(await page.locator('#androidMotorPanel').isHidden());
  assert(!(await page.locator('#androidDeveloperSwitch').isChecked()));
  // Delayed confirmation: the target stays locked; setpoints only for the confirmed motor.
  await page.evaluate(()=>{onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   while(watchedMotors.length)removeWatchedMotor(watchedMotors[0]);
   commitWatch({profile:'c620',id:1,canPort:1});commitWatch({profile:'c620',id:2,canPort:1});showTab('motor')});
  await page.waitForTimeout(50);
  const [keyA,keyB]=await page.evaluate(()=>[...document.querySelectorAll('#androidMotorTarget option')].map(o=>o.value));
  await page.selectOption('#androidMotorTarget',keyA);
  await page.click('#androidMotorArm');
  assert(await page.locator('#androidMotorTarget').isDisabled(),'target locked while the arm is pending');
  assert(await page.locator('#androidMotorArm').isDisabled());
  assert(!(await page.locator('#androidMotorStop').isDisabled()),'a pending arm can be cancelled');
  // A late report about an earlier stop does not unlock the pending arm.
  await page.evaluate(()=>onNative('motorControl',{armed:false,stopSent:true,attempt:'',message:'已停止'}));
  assert(await page.locator('#androidMotorTarget').isDisabled());
  // Even if the selector changed anyway, the confirmation shows the armed motor.
  await page.evaluate(k=>{const s=document.getElementById('androidMotorTarget');s.value=k},keyB);
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),keyA);
  assert.equal(await page.locator('#androidMotorTarget').inputValue(),keyA);
  assert(!(await page.locator('#androidMotorSend').isDisabled()));
  await page.evaluate(k=>{const s=document.getElementById('androidMotorTarget');s.value=k;s.onchange()},keyB);
  assert(await page.locator('#androidMotorSend').isDisabled(),'no setpoints for a motor that is not armed');
  await page.evaluate(k=>onNative('motorControl',{armed:false,stopSent:true,message:'已停止'}),keyA);
  // A failed arm unlocks the target.
  await page.click('#androidMotorArm');
  assert(await page.locator('#androidMotorTarget').isDisabled());
  await page.evaluate(k=>onNative('motorControl',{armed:false,attempt:k,message:'未接管：旧固件'}),keyB);
  assert(!(await page.locator('#androidMotorTarget').isDisabled()));
  assert(!(await page.locator('#androidMotorArm').isDisabled()));
  // Stop while pending when the native side has nothing left: unlock.
  await page.click('#androidMotorArm');await page.click('#androidMotorStop');
  await page.evaluate(()=>onNative('motorControl',{armed:false,idle:true,message:'当前没有接管的电机'}));
  assert(!(await page.locator('#androidMotorTarget').isDisabled()));
  // Guard confirmed, enable not back, stop: the release result names the arm and unlocks.
  await page.click('#androidMotorArm');
  const pendingArm=(await motorCalls()).at(-1).key;
  await page.evaluate(()=>onNative('motorControl',{armed:false,pending:true,message:'正在启用设备端看门狗…'}));
  await page.click('#androidMotorStop');
  await page.evaluate(()=>onNative('motorControl',{armed:false,info:true,stopFailed:true,toast:true,message:'设备端停止帧未收到 CAN ACK'}));
  assert(await page.locator('#androidMotorTarget').isDisabled(),'a device result alone does not unlock');
  await page.evaluate(k=>onNative('motorControl',{armed:false,stopSent:true,attempt:k,message:'已停止，已发出停止 / 失能指令'}),pendingArm);
  assert(!(await page.locator('#androidMotorTarget').isDisabled()));
  assert(!(await page.locator('#androidMotorArm').isDisabled()));
  // Results that arrive after the disconnect state are still shown.
  await page.evaluate(()=>{onNative('state',{value:'idle',message:'已断开连接'});
   onNative('motorControl',{armed:false,stopSent:true,message:'连接即将断开，已发出停止 / 失能指令'});
   onNative('motorControl',{armed:false,info:true,toast:true,message:'连接已断开，未收到设备端停止帧的 CAN 发送结果，停机结果未知；请确认电机已停止'})});
  const lines=await page.locator('#androidMotorStatus .manual-result').allTextContents();
  assert(lines[0].includes('停机结果未知')&&lines[1].includes('连接即将断开'));
  assert.equal(await page.locator('#androidMotorStatus .manual-result').first().getAttribute('data-state'),'unknown');
  assert(await page.locator('#toast').isVisible());
  assert.deepEqual(errors,[]);

  // In the desktop app its own panel takes over and this copy removes itself.
  const desktop=await browser.newPage({viewport:{width:1280,height:900}});
  await desktop.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await desktop.addInitScript(()=>{window.CanAndroid=new Proxy({},{get:()=>()=>{}})});
  await desktop.goto('https://app.local/index.html');
  for(const file of ['desktop.js','motor_control.js'])await desktop.addScriptTag({path:resolve(__dirname,'../desktop/can_scope',file)});
  await desktop.evaluate(()=>onNative('state',{value:'idle'}));
  assert.equal(await desktop.locator('#androidDeveloperPanel').count(),0);
  assert.equal(await desktop.locator('#androidMotorPanel').count(),0);
  assert.equal(await desktop.locator('#developerModePanel').count(),1);
  console.log('Android developer mode: native confirmation gate, JSON requests, pending arm, setpoint validation, keepalive, stop, trip toast and desktop hand-off PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
