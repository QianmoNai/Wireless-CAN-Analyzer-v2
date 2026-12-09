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
  // Hidden until the native side confirms developer mode; the switch never flips itself.
  assert(await page.locator('#motorControlPanel').isHidden());
  await page.evaluate(()=>{showTab('app-settings');document.getElementById('developerModeSwitch').click()});
  assert(!(await page.locator('#developerModeSwitch').isChecked()));
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c[0]==='setDeveloperMode')),[['setDeveloperMode',true]]);
  await page.evaluate(()=>{
   onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});
   commitWatch({profile:'dm4310',id:1,master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:2});
   commitWatch({profile:'c620',id:6,canPort:1});
   commitWatch({profile:'dm4310',id:2,master:0x12,pollHz:100,mode:'forcepos',limits:{p:12.5,v:30,t:10}});
   showTab('motor');
  });
  assert(await page.locator('#developerModeSwitch').isChecked());
  assert(await page.locator('#motorControlPanel').isVisible());
  assert.equal(await page.locator('#motorControlTarget option').count(),2); // force-position is excluded
  assert.equal(await page.locator('#motorControlFields input').count(),5);
  await page.click('#motorControlArm');
  const arm=await page.evaluate(()=>calls.filter(c=>c[0]==='motorControl').at(-1)[1]);
  assert.equal(arm.op,'arm');assert.equal(arm.target.canPort,2);assert.equal(arm.target.mode,'mit');
  await page.evaluate(k=>onNative('motorControl',{armed:true,key:k,message:'已接管'}),arm.key);
  assert(await page.locator('#motorControlTarget').isDisabled());
  assert(!(await page.locator('#motorControlSend').isDisabled()));
  await page.fill('#mcV','1.5');await page.click('#motorControlSend');
  const setpoint=await page.evaluate(()=>calls.filter(c=>c[0]==='motorControl').at(-1)[1]);
  assert.deepEqual(setpoint,{op:'setpoint',values:{p:0,v:1.5,kp:0,kd:0,t:0},hz:50});
  await page.screenshot({path:process.env.MOTOR_CONTROL_SCREENSHOT||'/tmp/motor-control.png',fullPage:false});
  await page.waitForTimeout(600);
  assert(await page.evaluate(()=>calls.filter(c=>c[0]==='motorControl'&&c[1].op==='keepalive').length>=2));
  const beforeEscape=await page.evaluate(()=>calls.length);
  await page.keyboard.press('Escape');
  // A keepalive tick may land right after the stop; the stop itself must be there.
  assert(await page.evaluate(n=>calls.slice(n).some(c=>c[0]==='motorControl'&&c[1].op==='stop'),beforeEscape));
  await page.evaluate(()=>onNative('motorControl',{armed:false,stopSent:true,message:'已停止，已发送停止 / 失能指令'}));
  assert(await page.locator('#motorControlSend').isDisabled());
  const before=await page.evaluate(()=>calls.length);await page.waitForTimeout(400);
  assert.equal(await page.evaluate(n=>calls.slice(n).filter(c=>c[1]&&c[1].op==='keepalive').length,before),0);
  // Removing the configuration of a controlled motor stops it.
  await page.evaluate(k=>{onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0;removeWatchedMotor(watchedMotors[0])},arm.key);
  assert(await page.evaluate(()=>calls.some(c=>c[0]==='motorControl'&&c[1].op==='stop')));
  await page.evaluate(()=>onNative('developerMode',{enabled:false}));
  assert(await page.locator('#motorControlPanel').isHidden());
  assert.deepEqual(errors,[]);
  console.log('Desktop developer mode: native confirmation gate, controllable motors, arm/setpoint payloads, keepalive, Esc stop and hide on disable PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
