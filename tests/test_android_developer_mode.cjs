// Android developer mode: the settings switch behind the native dialog and the
// native session plumbing. Control itself lives in the motor detail page's
// 开发者模式 tab (see test_motor_visual_control.cjs); there is no separate
// control panel on the motor configuration page any more.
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
  await page.evaluate(()=>{window.events=[];for(const t of ['developermode','motorcontrol'])addEventListener(t,e=>events.push([t,e.detail]))});
  // The switch never flips itself: the native dialog decides.
  await page.evaluate(()=>{showTab('app-settings');document.getElementById('androidDeveloperSwitch').click()});
  assert(!(await page.locator('#androidDeveloperSwitch').isChecked()),'the native dialog decides');
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c[0]==='setDeveloperMode')),[['setDeveloperMode',true]]);
  assert((await page.locator('#androidDeveloperPanel').innerText()).includes('「开发者模式」标签'));
  await page.evaluate(()=>{
   onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:2});
   commitWatch({profile:'c620',id:6,canPort:1});
   showTab('motor');
  });
  assert(await page.locator('#androidDeveloperSwitch').isChecked());
  assert.deepEqual(await page.evaluate(()=>events.at(-1)),['developermode',{enabled:true}]);
  // No separate control panel on the motor configuration page.
  assert.equal(await page.locator('#androidMotorPanel').count(),0);
  assert.equal(await page.locator('#view-motor').getByText('开发者模式').count(),0);
  // Visual control's requests reach the native session as JSON text.
  const key=await page.evaluate(()=>JSON.stringify(watchedMotors[0].config));
  await page.evaluate(k=>motorControlSend({op:'arm',key:k,target:watchedMotors[0].config}),key);
  assert.equal((await motorCalls()).at(-1).op,'arm');
  // Native reports are shared with the page; a pending report is not "armed".
  await page.evaluate(()=>{events.length=0;onNative('motorControl',{armed:false,pending:true,message:'正在启用设备端看门狗…'})});
  assert.deepEqual(await page.evaluate(()=>events.map(e=>e[0])),['motorcontrol']);
  await page.evaluate(()=>{calls.length=0;document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))});
  assert(!(await motorCalls()).some(c=>c.op==='stop'),'nothing armed yet');
  // Backstop: once armed, Esc stops.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))},key);
  assert((await motorCalls()).some(c=>c.op==='stop'));
  await page.evaluate(()=>onNative('motorControl',{armed:false,stopSent:true,message:'已停止'}));
  // A device-side trip shows a toast.
  await page.evaluate(()=>onNative('motorControl',{armed:false,tripped:true,toast:true,message:'设备端看门狗：上位机心跳超时；保护已触发'}));
  assert(await page.locator('#toast').isVisible());
  // Removing the configuration of the controlled motor stops it.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;removeWatchedMotor(watchedMotors[0])},key);
  assert((await motorCalls()).some(c=>c.op==='stop'));
  // Removing another motor does not.
  const other=await page.evaluate(()=>{commitWatch({profile:'c620',id:2,canPort:1});return JSON.stringify(watchedMotors.find(m=>m.config.id===2).config)});
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;removeWatchedMotor(watchedMotors.find(m=>m.config.id===6))},other);
  assert(!(await motorCalls()).some(c=>c.op==='stop'));
  // Turning developer mode off stops an armed session.
  await page.evaluate(()=>{calls.length=0;onNative('developerMode',{enabled:false})});
  assert((await motorCalls()).some(c=>c.op==='stop'));
  assert(!(await page.locator('#androidDeveloperSwitch').isChecked()));
  // Disconnect ends the page-side session.
  await page.evaluate(k=>{onNative('developerMode',{enabled:true});onNative('motorControl',{armed:true,key:k,message:'已接管'});onNative('state',{value:'idle',message:'已断开'});calls.length=0;document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))},other);
  assert(!(await motorCalls()).some(c=>c.op==='stop'));
  assert.deepEqual(errors,[]);

  // In the desktop app its own script takes over and this copy removes itself.
  const desktop=await browser.newPage({viewport:{width:1280,height:900}});
  await desktop.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await desktop.addInitScript(()=>{window.CanAndroid=new Proxy({},{get:()=>()=>{}})});
  await desktop.goto('https://app.local/index.html');
  for(const file of ['desktop.js','motor_control.js'])await desktop.addScriptTag({path:resolve(__dirname,'../desktop/can_scope',file)});
  await desktop.evaluate(()=>onNative('state',{value:'idle'}));
  assert.equal(await desktop.locator('#androidDeveloperPanel').count(),0);
  assert.equal(await desktop.locator('#developerModePanel').count(),1);
  console.log('Android developer mode: native confirmation gate, no separate control panel, JSON requests, shared events, Esc / removal / disable stop backstop, trip toast and desktop hand-off PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
