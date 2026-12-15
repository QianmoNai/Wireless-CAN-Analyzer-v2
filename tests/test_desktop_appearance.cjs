// Desktop device page: desktop.js replaces setAppAppearance, and a 深色背景 picked in a light interface
// must still switch the interface to 深色 and tell the desktop shell, like the shared page does.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  for(const scheme of ['light','dark']){
   const context=await browser.newContext({colorScheme:scheme});
   const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
   await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
   await page.addInitScript(()=>{window.calls=[];window.CanAndroid={dashboard(){},showDetail(){},leaveDetail(){},setPolling(){},
    setTheme(v){calls.push(['theme',v])},setThemeAccent(v){calls.push(['accent',v])},setThemeAppearance(v){calls.push(['appearance',JSON.parse(v).darkSurface])}}});
   await page.goto('https://app.local/index.html');
   await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope/desktop.js')});
   // The settings view may be on another tab, so read the hint's own hidden flag.
   const hintHidden=()=>page.evaluate(()=>document.getElementById('darkSurfaceHint').hidden);
   // Explicit light, then (on a light system) following the system: both are a light interface.
   for(const mode of scheme==='light'?['light','auto']:['light']){
    await page.evaluate(m=>{setAppTheme(m);calls.length=0},mode);
    assert.equal(await hintHidden(),false,mode+': hint shows in a light interface');
    await page.evaluate(()=>setAppAppearance({darkSurface:'gray'}));
    assert.deepEqual(await page.evaluate(()=>calls),[['theme','dark'],['appearance','gray']],mode+': switches to dark, then saves gray');
    assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'dark');
    assert.equal(await hintHidden(),true);
   }
   // Already dark: a 深色背景 pick only changes the background.
   await page.evaluate(()=>{calls.length=0;setAppAppearance({darkSurface:'tinted'})});
   assert.deepEqual(await page.evaluate(()=>calls),[['appearance','tinted']]);
   // Other appearance changes never touch the theme, and reset still goes back to 跟随系统.
   await page.evaluate(()=>{setAppTheme('light');calls.length=0;setAppAppearance({radius:'round'})});
   assert.deepEqual(await page.evaluate(()=>calls.map(c=>c[0])),['appearance']);
   await page.evaluate(()=>{calls.length=0;resetAppAppearance()});
   assert.equal(await page.evaluate(()=>calls.find(c=>c[0]==='theme')[1]),'auto');
   assert.deepEqual(errors,[]);
   await context.close();
  }
  console.log('Desktop appearance: 深色背景 picked in a light interface switches to dark through the desktop bridge; other picks and reset unchanged PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
