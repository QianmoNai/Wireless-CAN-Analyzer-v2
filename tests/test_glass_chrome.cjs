// The home page tells the app when the system 降低透明度 switch is on, so the native top
// bars (Android status bar and device tabs, desktop toolbar and tab strip) drop glass with
// the pages: at load, when it is turned on while running, and when it is turned off again.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  const cdp=await page.context().newCDPSession(page);
  const reduce=on=>cdp.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-transparency',value:on?'reduce':'no-preference'}]});
  await page.route('https://home.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.reports=[];window.HomeAndroid={reducedTransparency(v){reports.push(v)},getThemeAppearance(){return '{"glass":"strong"}'}}});
  await reduce(true);
  await page.goto('https://home.local/home.html');
  assert.deepEqual(await page.evaluate(()=>reports),[true],'on at start: reported at load');
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.glass),undefined,'page drops glass too');
  await reduce(false);await page.waitForTimeout(100);
  assert.deepEqual(await page.evaluate(()=>reports),[true,false],'turned off: reported');
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.glass),'strong','saved choice back');
  await reduce(true);await page.waitForTimeout(100);
  assert.deepEqual(await page.evaluate(()=>reports),[true,false,true],'turned on while running: reported');
  // A device page in front while the switch changes reports it too (review on PR 55: the hidden
  // home page alone left the native bars stale until the home tab was shown again).
  await reduce(false);
  const device=await browser.newPage();device.on('pageerror',e=>errors.push(String(e)));
  const dcdp=await device.context().newCDPSession(device);
  const dreduce=on=>dcdp.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-transparency',value:on?'reduce':'no-preference'}]});
  await device.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await device.addInitScript(()=>{window.reports=[];window.CanAndroid=new Proxy({},{get:(_,name)=>name==='reducedTransparency'?v=>reports.push(v):name==='getThemeAppearance'?()=>'{"glass":"strong"}':()=>{}})});
  await device.goto('https://app.local/index.html');
  assert.deepEqual(await device.evaluate(()=>reports),[false],'device page reports at load');
  for(const [on,expected] of [[true,[false,true]],[false,[false,true,false]],[true,[false,true,false,true]]]){
   await dreduce(on);await device.waitForTimeout(100);
   assert.deepEqual(await device.evaluate(()=>reports),expected,'device page reports each change');
   assert.equal(await device.evaluate(()=>document.documentElement.dataset.glass),on?undefined:'strong');
  }
  assert.deepEqual(errors,[]);
  console.log('Glass chrome: home and device pages report the system reduce-transparency switch at load and on change PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
