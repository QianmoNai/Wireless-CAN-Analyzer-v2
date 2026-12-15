// 首页的「应用设置」：没有任何设备时也能打开，改语言、外观和开发者模式，并把选择交给原生端。
const {chromium}=require('playwright');
const {resolve}=require('path');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
// Android: HomeAndroid has the ThemeBridge getters; there is no device page (CanAndroid) at all.
const android=()=>{window.calls=[];window.HomeAndroid={
 getLanguage(){return JSON.stringify({pref:'zh',system:'zh'})},getTheme(){return 'auto'},getThemeAccent(){return '#65E6CB'},getThemeAppearance(){return '{}'},
 getDeveloperMode(){return sessionStorage.getItem('developerOn')==='1'},setTheme(v){calls.push(['theme',v])},setThemeAccent(v){calls.push(['accent',v])},
 setThemeAppearance(v){calls.push(['appearance',JSON.parse(v)])},setLanguage(v){calls.push(['language',v])},setDeveloperMode(v){calls.push(['developer',v])},
 addChannel(){calls.push(['add'])}}};
// Desktop: home.html talks to Qt through HomeAndroid only (no getters), and i18n.js runs in its Qt branch.
const desktop=()=>{window.calls=[];window.qt={webChannelTransport:{}};const send=name=>(...args)=>calls.push([name,...args]);
 window.HomeAndroid=Object.freeze(Object.fromEntries(['addChannel','connectAll','setTheme','setThemeAccent','setThemeAppearance','setLanguage','setDeveloperMode'].map(n=>[n,send(n)])))};
const DEFAULTS={darkSurface:'black',radius:'standard',contrast:'standard',glass:'strong',fontSize:'standard',density:'standard',motion:'standard'};
const pressed=(page,selector)=>page.locator(selector).getAttribute('aria-pressed');
// Nothing in the open page sticks out sideways.
const overflow=page=>page.evaluate(()=>{const w=document.documentElement.clientWidth,out=[];
 if(document.documentElement.scrollWidth>w)out.push('page '+document.documentElement.scrollWidth+'>'+w);
 for(const el of document.querySelectorAll('#appSettings *, #homeMain header *')){if(el.closest('[hidden]'))continue;const r=el.getBoundingClientRect();if(r.width&&(r.right>w+0.5||r.left<-0.5))out.push((el.id||el.className||el.tagName)+' '+Math.round(r.left)+'..'+Math.round(r.right))}
 return out});
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const errors=[];
  const context=await browser.newContext({viewport:{width:360,height:780}});
  await context.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await context.addInitScript(android);
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.goto('https://home.local/home.html');
  await page.evaluate(()=>updateHome([]));
  // Zero devices: the overview shows its empty state and the settings button is right there.
  assert.equal(await page.locator('#appSettings').isHidden(),true);
  assert.equal(await page.locator('#openAppSettings').isVisible(),true);
  assert.equal(await page.locator('#openAppSettings').getAttribute('aria-label'),'应用设置');
  // Layout size, not the on-screen box: the page's entrance animation scales it for a moment.
  const target=id=>page.locator(id).evaluate(el=>[el.offsetWidth,el.offsetHeight]);
  assert.deepEqual(await target('#openAppSettings'),[44,44],'settings button is a 44 pt target');
  assert.deepEqual(await overflow(page),[]);
  await page.locator('#openAppSettings').click();
  assert.equal(await page.locator('#appSettings').isVisible(),true);
  assert.equal(await page.locator('#homeMain').isHidden(),true);
  assert.equal(await page.locator('#openAppSettings').getAttribute('aria-expanded'),'true');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'appSettingsTitle');
  assert.deepEqual(await target('#closeAppSettings'),[44,44],'back button is a 44 pt target');
  assert.deepEqual(await overflow(page),[]);
  // Theme, accent and appearance go to the native shell and show as chosen.
  await page.locator('#themeModeControl [data-theme-option="dark"]').click();
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'dark');
  assert.equal(await pressed(page,'#themeModeControl [data-theme-option="dark"]'),'true');
  assert.equal(await pressed(page,'#themeModeControl [data-theme-option="auto"]'),'false');
  await page.locator('#accentControl [data-accent-option="#007AFF"]').click();
  assert.equal(await pressed(page,'#accentControl [data-accent-option="#007AFF"]'),'true');
  assert.equal(await pressed(page,'#accentControl [data-accent-option="#65E6CB"]'),'false');
  assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--can-accent').trim()),'#007AFF');
  await page.locator('#radiusControl [data-appearance-value="round"]').click();
  await page.locator('#fontSizeControl [data-appearance-value="large"]').click();
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.radius),'round');
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.fontSize),'large');
  assert.equal(await pressed(page,'#radiusControl [data-appearance-value="round"]'),'true');
  assert.equal(await pressed(page,'#radiusControl [data-appearance-value="standard"]'),'false');
  assert.deepEqual(await page.evaluate(()=>calls),[['theme','dark'],['accent','#007AFF'],['appearance',{...DEFAULTS,radius:'round'}],['appearance',{...DEFAULTS,radius:'round',fontSize:'large'}]]);
  assert.deepEqual(await overflow(page),[],'large text still fits');
  // A value pushed by the native shell (changed on a device page) moves the buttons too, without echoing back.
  const before=(await page.evaluate(()=>calls)).length;
  await page.evaluate(()=>{applyAppTheme('light',{force:true,persist:false});applyAppAccent('#AF52DE',{persist:false});applyAppAppearance({density:'compact'})});
  assert.equal((await page.evaluate(()=>calls)).length,before);
  assert.equal(await pressed(page,'#themeModeControl [data-theme-option="light"]'),'true');
  assert.equal(await pressed(page,'#accentControl [data-accent-option="#AF52DE"]'),'true');
  assert.equal(await pressed(page,'#densityControl [data-appearance-value="compact"]'),'true');
  // Light interface: 深色背景 is dimmed and explained; picking one switches the interface to dark.
  assert.equal(await page.locator('#darkSurfaceHint').isVisible(),true);
  assert.equal(await page.locator('#darkSurfaceControl').evaluate(el=>el.classList.contains('theme-inactive')),true);
  await page.evaluate(()=>{calls.length=0});
  await page.locator('#darkSurfaceControl [data-appearance-value="gray"]').click();
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'dark');
  assert.deepEqual(await page.evaluate(()=>calls.map(c=>c[0]==='appearance'?[c[0],c[1].darkSurface]:c)),[['theme','dark'],['appearance','gray']]);
  assert.equal(await page.locator('#darkSurfaceHint').isHidden(),true);
  await page.evaluate(()=>{applyAppTheme('light',{force:true,persist:false});applyAppAppearance({density:'compact'})});
  assert.equal(await pressed(page,'#radiusControl [data-appearance-value="standard"]'),'true');
  // A colour outside the presets marks the custom swatch.
  await page.evaluate(()=>applyAppAccent('#123456',{persist:false}));
  assert.equal(await page.locator('#accentCustomLabel').textContent(),'#123456');
  assert.equal(await page.locator('#accentCustom').evaluate(el=>el.classList.contains('active')),true);
  // 恢复默认外观 resets all three and says so.
  await page.evaluate(()=>{calls.length=0});
  await page.locator('.appearance-reset').click();
  assert.deepEqual(await page.evaluate(()=>calls),[['theme','auto'],['accent','#65E6CB'],['appearance',DEFAULTS]]);
  assert.equal(await page.locator('#appearanceStatus').textContent(),'已恢复默认外观');
  assert.equal(await pressed(page,'#densityControl [data-appearance-value="standard"]'),'true');
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.density),undefined);
  // Language: the choice goes native and the page switches right away.
  await page.evaluate(()=>{calls.length=0});
  await page.locator('#languageControl [data-language-option="en"]').click();
  assert.deepEqual(await page.evaluate(()=>calls),[['language','en']]);
  await page.waitForFunction(()=>document.getElementById('appSettingsTitle').textContent==='App settings');
  assert.equal(await pressed(page,'#languageControl [data-language-option="en"]'),'true');
  assert.deepEqual(await overflow(page),[],'English fits');
  await page.locator('#languageControl [data-language-option="zh"]').click();
  await page.waitForFunction(()=>document.getElementById('appSettingsTitle').textContent==='应用设置');
  // Developer mode: the switch asks native (which shows the risk warning) and only follows its answer.
  await page.evaluate(()=>{calls.length=0});
  assert.equal(await page.locator('#homeDeveloperPanel').isVisible(),true);
  await page.locator('label:has(#homeDeveloperSwitch)').click();
  assert.deepEqual(await page.evaluate(()=>calls),[['developer',true]]);
  assert.equal(await page.locator('#homeDeveloperSwitch').isChecked(),false,'stays off until confirmed');
  await page.evaluate(()=>homeDeveloperMode(true));
  assert.equal(await page.locator('#homeDeveloperSwitch').isChecked(),true);
  await page.locator('label:has(#homeDeveloperSwitch)').click();
  assert.deepEqual((await page.evaluate(()=>calls)).at(-1),['developer',false]);
  await page.evaluate(()=>homeDeveloperMode(false));
  assert.equal(await page.locator('#homeDeveloperSwitch').isChecked(),false);
  // Escape and the Android back key close the page and return to the overview.
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#appSettings').isHidden(),true);
  assert.equal(await page.locator('#homeMain').isVisible(),true);
  assert.equal(await page.evaluate(()=>document.activeElement.id),'openAppSettings');
  assert.equal(await page.evaluate(()=>consumeHomeBack()),false,'back leaves the app from the overview');
  await page.locator('#openAppSettings').click();
  assert.equal(await page.evaluate(()=>consumeHomeBack()),true);
  assert.equal(await page.locator('#appSettings').isHidden(),true);
  await page.locator('#openAppSettings').click();
  await page.locator('#closeAppSettings').click();
  assert.equal(await page.locator('#homeMain').isVisible(),true);
  // The developer state is read from native when the page loads.
  await page.evaluate(()=>sessionStorage.setItem('developerOn','1'));await page.reload();
  assert.equal(await page.locator('#homeDeveloperSwitch').isChecked(),true);
  // Small phones and the desktop's smallest window.
  for(const [width,height] of [[320,640],[900,650]]){
   await page.setViewportSize({width,height});
   await page.evaluate(()=>{updateHome([]);closeAppSettings()});
   assert.deepEqual(await overflow(page),[],width+' overview');
   await page.locator('#openAppSettings').click();
   assert.deepEqual(await overflow(page),[],width+' settings');
  }
  // Desktop (Qt): the same page talks to HomeAndroid; language goes there too.
  const qt=await browser.newContext({viewport:{width:900,height:650}});
  await qt.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await qt.addInitScript(desktop);
  const desk=await qt.newPage();desk.on('pageerror',e=>errors.push(e.message));
  await desk.goto('https://home.local/home.html');
  await desk.locator('#openAppSettings').click();
  await desk.locator('#languageControl [data-language-option="en"]').click();
  await desk.locator('#themeModeControl [data-theme-option="light"]').click();
  await desk.locator('label:has(#homeDeveloperSwitch)').click();
  assert.deepEqual(await desk.evaluate(()=>calls),[['setLanguage','en'],['setTheme','light'],['setDeveloperMode',true]]);
  await qt.close();
  assert.deepEqual(errors,[]);
  console.log('PASS: home App settings open without devices, change language, appearance and developer mode, and fit narrow screens.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
