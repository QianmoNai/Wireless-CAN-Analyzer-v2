// Desktop developer mode: the settings switch behind the native warning and the
// native session plumbing. Control itself lives in the motor detail page's
// 开发者模式 tab; there is no separate control panel on the motor page.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:900}}),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{if(name!=='dashboard')window.calls.push([name,...args])}})});
  await page.goto('https://app.local/index.html');
  for(const file of ['desktop.js','motor_control.js'])await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope',file)});
  const stops=()=>page.evaluate(()=>calls.filter(c=>c[0]==='motorControl'&&c[1].op==='stop').length);
  await page.evaluate(()=>{window.events=[];for(const t of ['developermode','motorcontrol'])addEventListener(t,e=>events.push([t,e.detail]))});
  // The switch never flips itself.
  await page.evaluate(()=>{showTab('app-settings');document.getElementById('developerModeSwitch').click()});
  assert(!(await page.locator('#developerModeSwitch').isChecked()));
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c[0]==='setDeveloperMode')),[['setDeveloperMode',true]]);
  assert((await page.locator('#developerModePanel').innerText()).includes('「开发者模式」标签'));
  await page.evaluate(()=>{
   onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:2});
   commitWatch({profile:'c620',id:6,canPort:1});
   showTab('motor');
  });
  assert(await page.locator('#developerModeSwitch').isChecked());
  assert.deepEqual(await page.evaluate(()=>events.at(-1)),['developermode',{enabled:true}]);
  assert.equal(await page.locator('#motorControlPanel').count(),0,'no separate control panel');
  // Object requests go straight to the native session.
  const key=await page.evaluate(()=>JSON.stringify(watchedMotors[0].config));
  await page.evaluate(k=>motorControlSend({op:'arm',key:k,target:watchedMotors[0].config}),key);
  assert.equal(await page.evaluate(()=>calls.filter(c=>c[0]==='motorControl').at(-1)[1].op),'arm');
  // Esc stops an armed session.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0},key);
  assert.equal(await page.evaluate(()=>events.at(-1)[0]),'motorcontrol');
  await page.keyboard.press('Escape');
  assert(await stops()>=1);
  await page.evaluate(()=>{onNative('motorControl',{armed:false,stopSent:true,message:'已停止'});calls.length=0});
  await page.keyboard.press('Escape');assert.equal(await stops(),0,'nothing armed');
  // Removing the configuration of a controlled motor stops it.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;removeWatchedMotor(watchedMotors[0])},key);
  assert(await stops()>=1);
  // Turning developer mode off stops an armed session.
  await page.evaluate(()=>{onNative('motorControl',{armed:true,key:JSON.stringify(watchedMotors[0].config),message:'已接管'});calls.length=0;onNative('developerMode',{enabled:false})});
  assert(await stops()>=1);
  assert(!(await page.locator('#developerModeSwitch').isChecked()));
  assert.deepEqual(errors,[]);
  console.log('Desktop developer mode: native confirmation gate, no separate control panel, object requests, shared events, Esc / removal / disable stop backstop PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
