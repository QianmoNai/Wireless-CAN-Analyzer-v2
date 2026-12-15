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
  assert.deepEqual(await page.evaluate(()=>getAppAppearance()),{darkSurface:'gray',radius:'round',contrast:'standard'});
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.radius),'round');
  await page.locator('.tab[data-tab="app-settings"]').click();
  await page.locator('#radiusControl [data-appearance-value="compact"]').click();
  await page.locator('[data-accent-option="#34C759"]').click();
  assert.deepEqual((await page.evaluate(()=>calls)).slice(-2),[['appearance',{darkSurface:'gray',radius:'compact',contrast:'standard',glass:'off',fontSize:'standard',density:'standard',motion:'standard'}],['accent','#34C759']]);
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
  assert.deepEqual(errors,[]);
  console.log('PASS: channel and home pages share the native accent/appearance and do not echo native broadcasts.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
