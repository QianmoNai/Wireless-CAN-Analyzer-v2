// Phone keyboard: the bottom tab bar stays fixed while the keyboard is open
// (adjustResize shrinks the viewport), so a focused field near the bottom must
// be scrolled clear of the bar. Release check on fab83e4: on a Redmi the bar
// covered the RX 上限 field by ~11 px.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:393,height:780},isMobile:true,hasTouch:true}),errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.CanAndroid=new Proxy({},{get:()=>()=>{}})});
  await page.goto('https://app.local/index.html');
  await page.evaluate(()=>{onNative('state',{value:'ready',name:'CAN',transport:'ble'});showTab('app-settings')});
  const gap=id=>page.evaluate(id=>{const r=document.getElementById(id).getBoundingClientRect(),b=document.querySelector('.app > .tabs').getBoundingClientRect();return b.top-r.bottom},id);
  // Keyboard heights that leave 380–480 px: both bar layouts (short screens use the lower bar).
  for(const height of [380,420,450,480]){
   await page.setViewportSize({width:393,height:780});
   await page.evaluate(()=>{document.activeElement&&document.activeElement.blur();window.scrollTo(0,0)});
   await page.focus('#rxLimit');
   await page.setViewportSize({width:393,height});
   // Chromium only brings the focused field into the viewport, under the fixed bar.
   await page.evaluate(()=>document.getElementById('rxLimit').scrollIntoView({block:'nearest'}));
   await page.waitForTimeout(300);
   assert(await gap('rxLimit')>=8,height+' px: RX 上限 clear of the tab bar ('+await gap('rxLimit')+' px)');
  }
  // Fields that are not covered are left where they are.
  await page.setViewportSize({width:393,height:780});
  await page.evaluate(()=>{document.activeElement.blur();window.scrollTo(0,0)});
  const top=await page.evaluate(()=>scrollY);
  await page.evaluate(()=>{const f=[...document.querySelectorAll('#view-app-settings input[type=number]')].find(i=>{const r=i.getBoundingClientRect();return r.height&&r.bottom<300});f&&f.focus()});
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(()=>scrollY),top,'visible field: no scroll');
  assert.deepEqual(errors,[]);
  console.log('Keyboard: focused field scrolled clear of the fixed tab bar PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
