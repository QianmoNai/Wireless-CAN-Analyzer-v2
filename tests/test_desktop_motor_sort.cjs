const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const context=await browser.newContext({viewport:{width:1280,height:900}});
  const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.calls=[];window.CanAndroid=new Proxy({},{get:(_,name)=>(...args)=>{if(name!=='dashboard')window.calls.push([name,...args])}})});
  const load=async()=>{
   await page.goto('https://app.local/index.html');
   for(const file of ['desktop.js','motor_control.js'])await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope',file)});
   await page.evaluate(()=>{showTab('motor');publishDashboard()});
  };
  const names=()=>page.$$eval('#desktopMotors .desktop-motor-card',b=>b.map(x=>x.textContent.split(' · ')[0]));
  const roster=()=>page.evaluate(()=>watchedMotors.map(m=>m.config.name));
  await load();
  await page.evaluate(()=>{for(const [id,name] of [[1,'A'],[2,'B'],[3,'C'],[4,'D']])commitWatch({profile:'c620',id,name,canPort:1});publishDashboard()});
  assert.deepEqual(await names(),['A','B','C','D']);
  // Mouse drag of A onto C: A lands after C; no detail page opens.
  const box=i=>page.locator('#desktopMotors .desktop-motor-card').nth(i).boundingBox();
  let a=await box(0),c=await box(2);
  await page.mouse.move(a.x+30,a.y+30);await page.mouse.down();await page.mouse.move(a.x+40,a.y+36,{steps:3});
  assert.equal(await page.locator('.desktop-motor-ghost').count(),1);
  // Live refresh while dragging must not snap the card back.
  await page.evaluate(()=>publishDashboard());
  await page.mouse.move(c.x+c.width/2,c.y+c.height/2,{steps:10});await page.waitForTimeout(200);
  await page.screenshot({path:process.env.MOTOR_SORT_SCREENSHOT||'/tmp/desktop-motor-sort.png'});
  await page.mouse.up();await page.waitForTimeout(50);
  assert.equal(await page.locator('.desktop-motor-ghost').count(),0);
  assert.equal(await page.locator('.desktop-motor-card.dragging').count(),0);
  assert.deepEqual(await names(),['B','C','A','D']);
  assert(!(await page.evaluate(()=>document.body.classList.contains('motor-detail'))),'drag must not open the motor detail');
  // Display order only: the device roster keeps its index order.
  assert.deepEqual(await roster(),['A','B','C','D']);
  await page.evaluate(()=>publishDashboard());assert.deepEqual(await names(),['B','C','A','D']);
  // Escape cancels and restores the saved order.
  a=await box(0);const d=await box(3);
  await page.mouse.move(a.x+30,a.y+30);await page.mouse.down();await page.mouse.move(d.x+d.width/2,d.y+d.height/2,{steps:10});
  await page.keyboard.press('Escape');await page.mouse.up();
  assert.deepEqual(await names(),['B','C','A','D']);
  // Keyboard reorder.
  await page.locator('#desktopMotors .desktop-motor-card').nth(3).focus();await page.keyboard.press('Alt+ArrowLeft');
  assert.deepEqual(await names(),['B','C','D','A']);
  // Persisted across reload, also after renaming a motor (name is not part of the slot key).
  await load();assert.deepEqual(await names(),['B','C','D','A']);
  await page.evaluate(()=>{const m=watchedMotors.find(m=>m.config.name==='C');removeWatchedMotor(m);commitWatch({profile:'c620',id:3,name:'C2',canPort:1});commitWatch({profile:'c620',id:5,name:'E',canPort:1});publishDashboard()});
  assert.deepEqual(await names(),['B','C2','D','A','E']);
  // Removing the card being dragged: no ghost left behind, and it is never re-inserted.
  a=await box(0);let b=await box(2);
  await page.mouse.move(a.x+30,a.y+30);await page.mouse.down();await page.mouse.move(a.x+50,a.y+40,{steps:3});
  assert.equal(await page.locator('.desktop-motor-ghost').count(),1);
  await page.evaluate(()=>{removeWatchedMotor(watchedMotors.find(m=>m.config.name==='B'));publishDashboard()});
  await page.mouse.move(b.x+b.width/2,b.y+b.height/2,{steps:8});await page.mouse.up();
  assert.equal(await page.locator('.desktop-motor-ghost').count(),0);
  assert.deepEqual(await names(),['C2','D','A','E']);
  await page.evaluate(()=>publishDashboard());assert.deepEqual(await names(),['C2','D','A','E']);
  // Same for a press removed before it crossed the drag threshold.
  a=await box(0);b=await box(2);
  await page.mouse.move(a.x+30,a.y+30);await page.mouse.down();
  await page.evaluate(()=>{removeWatchedMotor(watchedMotors.find(m=>m.config.name==='C2'));publishDashboard()});
  await page.mouse.move(b.x+b.width/2,b.y+b.height/2,{steps:8});await page.mouse.up();
  assert.equal(await page.locator('.desktop-motor-ghost').count(),0);
  assert.deepEqual(await names(),['D','A','E']);
  // Esc during a short drag that ends over the same card: no click/detail, and the armed motor still gets its stop.
  await page.evaluate(()=>{onNative('developerMode',{enabled:true});onNative('state',{value:'ready',name:'CAN',transport:'ble'});commitWatch({profile:'dm4310',id:1,name:'M',master:0x11,pollHz:100,mode:'mit',limits:{p:12.5,v:30,t:10},canPort:1});publishDashboard()});
  assert.deepEqual(await names(),['D','A','E','M']);
  const armKey=await page.evaluate(()=>JSON.stringify(watchedMotors.find(m=>m.config.name==='M').config));
  await page.evaluate(k=>{motorControlSend({op:'arm',key:k});onNative('motorControl',{armed:true,key:k,message:'已接管'});calls.length=0},armKey);
  const m=await box(3);
  await page.mouse.move(m.x+30,m.y+30);await page.mouse.down();await page.mouse.move(m.x+50,m.y+42,{steps:4});
  assert.equal(await page.locator('.desktop-motor-ghost').count(),1);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.desktop-motor-ghost').count(),0);
  await page.mouse.move(m.x+55,m.y+45);await page.mouse.up();await page.waitForTimeout(50);
  assert(!(await page.evaluate(()=>document.body.classList.contains('motor-detail'))),'cancelled drag must not open the detail');
  assert(await page.evaluate(()=>calls.some(c=>c[0]=='motorControl'&&c[1].op==='stop')),'Esc must still stop the armed motor');
  assert.deepEqual(await names(),['D','A','E','M']);
  await page.evaluate(()=>onNative('developerMode',{enabled:false}));
  // A plain click still opens the detail page.
  await page.locator('#desktopMotors .desktop-motor-card').first().click();
  assert(await page.evaluate(()=>document.body.classList.contains('motor-detail')));
  assert.deepEqual(errors,[]);
  console.log('Desktop motor cards: mouse drag, live refresh during drag, Esc cancel (no stray click, motor stop kept), card removed mid-drag, Alt+arrow, persisted order across reload and rename, click still opens PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
