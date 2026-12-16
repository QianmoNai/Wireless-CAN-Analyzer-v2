// Android keeps one app-wide accent/appearance natively; channel and home pages must read and write it there.
const {chromium}=require('playwright');
const {resolve}=require('path');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
const bridge=()=>{window.calls=[];window.CanAndroid={getTheme(){return 'dark'},getThemeAccent(){return '#5856d6'},
 getThemeAppearance(){return '{"darkSurface":"gray","radius":"round","contrast":"standard"}'},
 setTheme(v){calls.push(['theme',v])},setThemeAccent(v){calls.push(['accent',v])},setThemeAppearance(v){calls.push(['appearance',JSON.parse(v)])},networkState(){},scan(){}};
 window.HomeAndroid=window.CanAndroid;};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const context=await browser.newContext({viewport:{width:360,height:780}});
  await context.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await context.addInitScript(bridge);
  const errors=[];
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  // A channel page whose own storage disagrees must still follow the native values.
  await page.goto('https://channel-2.local/index.html');
  await page.evaluate(()=>{localStorage.setItem('canScopeAccentV1','#FF9500');localStorage.setItem('canScopeAppearanceV1','{"radius":"compact"}')});
  await page.reload();
  assert.equal(await page.evaluate(()=>getAppAccent()),'#5856D6');
  assert.deepEqual(await page.evaluate(()=>getAppAppearance()),{darkSurface:'gray',radius:'round',contrast:'standard',glass:'strong',fontSize:'standard',density:'standard',motion:'standard'});
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.radius),'round');
  await page.locator('.tab[data-tab="app-settings"]').click();
  await page.locator('#radiusControl [data-appearance-value="compact"]').click();
  await page.locator('[data-accent-option="#34C759"]').click();
  assert.deepEqual((await page.evaluate(()=>calls)).slice(-2),[['appearance',{darkSurface:'gray',radius:'compact',contrast:'standard',glass:'strong',fontSize:'standard',density:'standard',motion:'standard'}],['accent','#34C759']]);
  // Native broadcasts (refreshTheme → applyAppAccent/applyAppAppearance with persist:false) do not echo back.
  const before=(await page.evaluate(()=>calls)).length;
  await page.evaluate(()=>{applyAppAccent('#FF2D55',{persist:false});applyAppAppearance({darkSurface:'tinted'},{persist:false})});
  assert.equal((await page.evaluate(()=>calls)).length,before);
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.darkSurface),'tinted');
  // The home page mirrors the same values.
  const home=await context.newPage();home.on('pageerror',e=>errors.push(e.message));
  await home.goto('https://home.local/home.html');
  assert.equal(await home.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--can-accent').trim()),'#5856D6');
  assert.equal(await home.evaluate(()=>document.documentElement.dataset.darkSurface),'gray');
  // Both pages follow the system 降低透明度 switch live, and bring the chosen glass back when it is turned off again.
  await page.evaluate(()=>applyAppAppearance({darkSurface:'tinted',glass:'strong'},{persist:false}));
  await home.evaluate(()=>applyAppAppearance({darkSurface:'gray',glass:'strong'}));
  const glassOf=p=>p.evaluate(()=>document.documentElement.dataset.glass||'off');
  assert.equal(await glassOf(page),'strong');assert.equal(await glassOf(home),'strong');
  const cdp=[await context.newCDPSession(page),await context.newCDPSession(home)];
  const setReduced=value=>Promise.all(cdp.map(s=>s.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-transparency',value}]})));
  await setReduced('reduce');
  assert.equal(await page.evaluate(()=>matchMedia('(prefers-reduced-transparency: reduce)').matches),true);
  await page.waitForFunction(()=>!document.documentElement.dataset.glass);
  await home.waitForFunction(()=>!document.documentElement.dataset.glass);
  assert.equal(await home.evaluate(()=>document.documentElement.dataset.darkSurface),'gray');
  await setReduced('no-preference');
  await page.waitForFunction(()=>document.documentElement.dataset.glass==='strong');
  await home.waitForFunction(()=>document.documentElement.dataset.glass==='strong');
  assert.equal((await page.evaluate(()=>calls)).length,before,'system changes are not saved as a choice');
  assert.deepEqual(errors,[]);
  await context.close();
  // 大 字号 in English on a 320px phone: the bottom tab bar still fits and 应用设置 stays on screen.
  for(const width of [320,393]){
   const narrow=await browser.newContext({viewport:{width,height:740}});
   await narrow.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
   await narrow.addInitScript(bridge);
   await narrow.addInitScript(()=>{CanAndroid.getLanguage=()=>'{"pref":"en","system":"en"}';CanAndroid.getThemeAppearance=()=>'{"fontSize":"large","glass":"strong"}'});
   const p=await narrow.newPage();p.on('pageerror',e=>errors.push(e.message));
   await p.goto('https://channel-1.local/index.html');
   assert.equal(await p.evaluate(()=>document.documentElement.lang),'en');
   assert.equal(await p.evaluate(()=>document.documentElement.dataset.fontSize),'large');
   const bar=await p.evaluate(()=>{const t=document.querySelector('.app > .tabs'),last=t.querySelector('.tab[data-tab="app-settings"]').getBoundingClientRect();
    return {scroll:t.scrollWidth,client:t.clientWidth,right:last.right,clipped:[...t.querySelectorAll('.tab')].some(b=>b.scrollWidth>b.clientWidth+1)}});
   assert.ok(bar.scroll<=bar.client+1,`${width}px: tab bar content ${bar.scroll}px is wider than ${bar.client}px`);
   assert.ok(bar.right<=width,`${width}px: App settings tab ends at ${bar.right}px`);
   assert.equal(bar.clipped,false,`${width}px: a tab label is cut off`);
   await narrow.close();
  }
  assert.deepEqual(errors,[]);
  console.log('PASS: channel and home pages share the native accent/appearance and do not echo native broadcasts.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
