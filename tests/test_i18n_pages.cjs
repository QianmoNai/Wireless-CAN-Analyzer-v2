// English interface on the real pages: every text node and labelled attribute switches,
// the settings control switches back and forth, and the choice goes to the native bridge.
const {chromium}=require('playwright');
const {resolve}=require('path');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
const bridge=()=>{window.languageCalls=[];window.CanAndroid={getLanguage(){return JSON.stringify({pref:'auto',system:'en'})},
 setLanguage(v){languageCalls.push(v)},networkState(){},scan(){}};window.HomeAndroid=window.CanAndroid;};
// Chinese left in text or labelled attributes, outside code and parts marked translate="no".
const leftover=()=>{
 const CJK=/[㐀-鿿豈-﫿]/,left=[];
 const walker=document.createTreeWalker(document.documentElement,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT);
 for(let n=walker.nextNode();n;n=walker.nextNode()){
  if(n.nodeType===3){const p=n.parentElement;if(!p||p.closest('script,style,[translate="no"]'))continue;if(CJK.test(n.data))left.push(n.data.trim())}
  else if(!n.closest('[translate="no"]'))for(const a of ['title','placeholder','aria-label','alt'])if(CJK.test(n.getAttribute(a)||''))left.push(`@${a} ${n.getAttribute(a)}`);
 }
 if(CJK.test(document.title))left.push('title '+document.title);
 return left;
};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{
  const context=await browser.newContext({viewport:{width:360,height:780}});
  await context.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  await context.addInitScript(bridge);
  const errors=[];
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  // System language English, choice "auto": the device page opens in English.
  await page.goto('https://channel-1.local/index.html');
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(()=>document.documentElement.lang),'en');
  assert.deepEqual(await page.evaluate(leftover),[]);
  const motorTab=page.locator('.tab[data-tab="motor"]');
  assert.equal((await motorTab.innerText()).trim(),'Motor configuration');
  // Text added later (status lines, lists) follows the language too.
  await page.evaluate(()=>{const p=document.createElement('p');p.id='later';p.textContent='保存';document.body.append(p)});
  await page.waitForFunction(()=>document.getElementById('later').textContent==='Save');
  // The settings control: Chinese and back; each choice goes to the native side.
  await page.evaluate(()=>showTab('app-settings'));
  const control=page.locator('#languageControl');
  assert.equal(await control.locator('[data-language-option="auto"]').getAttribute('aria-pressed'),'true');
  await control.locator('[data-language-option="zh"]').click();
  assert.equal((await motorTab.innerText()).trim(),'电机配置');
  assert.equal(await page.evaluate(()=>document.documentElement.lang),'zh-CN');
  assert.equal(await page.evaluate(()=>document.getElementById('later').textContent),'保存');
  assert.equal(await control.locator('[data-language-option="zh"]').getAttribute('aria-pressed'),'true');
  await control.locator('[data-language-option="en"]').click();
  assert.equal((await motorTab.innerText()).trim(),'Motor configuration');
  assert.deepEqual(await page.evaluate(()=>languageCalls),['zh','en']);
  // Page dialogs use the language as well.
  const dialog=page.waitForEvent('dialog');
  page.evaluate(()=>alert('保存')).catch(()=>{});
  const shown=await dialog;assert.equal(shown.message(),'Save');await shown.dismiss();
  // User data stays as received: UART text, the device name and Wi-Fi names that look like
  // interface words are never translated, through several switches; the export name uses the original.
  await page.evaluate(()=>{
   showTab('uart');document.getElementById('uartDisplay').value='text';
   const status=new Uint8Array(20);status.set([1,21,1,0]);new DataView(status.buffer).setUint32(4,115200,true);uartPacket(status);
   const bytes=new TextEncoder().encode('保存\n断开连接\n');let seq=1;
   for(let i=0;i<bytes.length;i+=12){const p=new Uint8Array(20),part=bytes.slice(i,i+12);p.set([1,19,part.length,0]);p.set(part,4);new DataView(p.buffer).setUint32(16,seq++,true);uartPacket(p)}
   onNative('deviceInfo',{name:'保存'});
   onNative('hostWifiScan',{scanning:false,rows:[{ssid:'保存',rssi:-42,secure:true,channel:36},{ssid:'Save',rssi:-42,secure:true,channel:36}]});
  });
  await page.waitForTimeout(300);
  const userData=()=>page.evaluate(()=>({log:document.getElementById('uartLog').textContent,name:document.getElementById('deviceName').textContent,
   source:canI18n.source(document.getElementById('deviceName')),nets:[...document.getElementById('wifiNetworks').options].map(o=>o.text)}));
  const first=await userData();
  assert.equal(first.log,'保存\n断开连接\n');assert.equal(first.name,'保存');assert.equal(first.source,'保存');
  assert.ok(first.nets.some(t=>t.startsWith('保存'))&&first.nets.some(t=>t.startsWith('Save')),first.nets.join(' | '));
  for(const choice of ['zh','en','zh','en']){
   await page.evaluate(v=>setAppLanguage(v),choice);await page.waitForTimeout(150);
   const now=await userData();
   assert.equal(now.log,'保存\n断开连接\n');assert.equal(now.name,'保存');assert.equal(now.source,'保存');
   assert.equal(now.nets.filter(t=>t.startsWith('保存')).length,1,now.nets.join(' | '));
   assert.equal(now.nets.filter(t=>t.startsWith('Save')).length,1,now.nets.join(' | '));
  }
  // The opened list (touch sheet / desktop popover) shows the same names as the options, and a tap fills in the original.
  for(const name of ['保存','Save']){
   await page.evaluate(()=>SelectSheet.open(document.getElementById('wifiNetworks')));
   const rows=await page.locator('.select-sheet-option').allInnerTexts();
   assert.equal(rows.filter(t=>t.startsWith('保存')).length,1,rows.join(' | '));
   assert.equal(rows.filter(t=>t.startsWith('Save')).length,1,rows.join(' | '));
   await page.locator('.select-sheet-option').filter({hasText:new RegExp('^'+name+' · ')}).click();
   await page.waitForTimeout(100);
   assert.equal(await page.evaluate(()=>document.getElementById('wifiSsid').value),name);
  }
  // Wi-Fi names keep every character, in both scan formats (Android dBm, desktop signal %, open networks):
  // the list, the opened sheet and the pick all show and fill in the name as scanned, through language round trips.
  const ssids=['Dev .1','Dev.1','Lab : 5G','Lab: 5G','Lab：5G','保存','Save','开放','信号','断开连接','Disconnect'];
  for(const format of [{rssi:-42,secure:false},{signal:78,secure:true}]){
   await page.evaluate(rows=>onNative('hostWifiScan',{scanning:false,rows}),ssids.map(ssid=>({ssid,channel:36,...format})));
   for(const choice of ['en','zh','en']){
    await page.evaluate(v=>setAppLanguage(v),choice);await page.waitForTimeout(150);
    const labels=await page.evaluate(()=>[...document.getElementById('wifiNetworks').options].slice(1).map(o=>o.text));
    assert.deepEqual(labels.map(t=>t.slice(0,t.lastIndexOf(' · CH')).split(' · ')[0]),ssids,labels.join(' | '));
   }
   for(const [i,ssid] of ssids.entries()){
    await page.evaluate(()=>SelectSheet.open(document.getElementById('wifiNetworks')));
    const rows=page.locator('.select-sheet-option');
    assert.ok((await rows.nth(i+1).innerText()).startsWith(ssid+' · '),ssid);
    await rows.nth(i+1).click();await page.waitForTimeout(50);
    assert.equal(await page.evaluate(()=>document.getElementById('wifiSsid').value),ssid);
   }
  }
  // Only the place where a name was inserted is kept: a device named like an interface word
  // ("设备") still gets the English fixed words around it.
  await page.evaluate(()=>onNative('detailSupport',{supported:true,maxHz:1000,channel:'设备 1 · '+canI18n.raw('设备')}));
  await page.evaluate(()=>{const probe=document.createElement('p');probe.id='sourceProbe';document.body.append(probe);setMarkedText(probe,'设备 1 · '+canI18n.raw('设备'))});
  await page.waitForFunction(()=>document.getElementById('sourceProbe').textContent==='Device 1 · 设备');
  // An empty log shows the waiting text in the current language.
  await page.evaluate(()=>document.getElementById('uartClear').click());
  await page.waitForFunction(()=>!/[㐀-鿿]/.test(document.getElementById('uartLog').textContent));
  // A page that opens in Chinese never fetches the English dictionary; choosing English loads it and switches.
  {
   const zhContext=await browser.newContext({viewport:{width:360,height:780}});
   const fetched=[];
   await zhContext.route('https://**/*',route=>{fetched.push(new URL(route.request().url()).pathname);route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))})});
   await zhContext.addInitScript(()=>{window.CanAndroid={getLanguage(){return JSON.stringify({pref:'auto',system:'zh'})},setLanguage(){},networkState(){},scan(){}};window.HomeAndroid=window.CanAndroid;});
   const zhPage=await zhContext.newPage();zhPage.on('pageerror',e=>errors.push(e.message));
   await zhPage.goto('https://channel-1.local/index.html');
   await zhPage.waitForTimeout(300);
   assert.equal(await zhPage.evaluate(()=>document.documentElement.lang),'zh-CN');
   assert.ok(!fetched.includes('/i18n_en.js'),fetched.join(' '));
   assert.equal(await zhPage.evaluate(()=>window.CAN_I18N_EN),undefined);
   await zhPage.evaluate(()=>showTab('app-settings'));
   await zhPage.locator('#languageControl [data-language-option="en"]').click();
   await zhPage.waitForFunction(()=>document.querySelector('.tab[data-tab="motor"]').innerText.trim()==='Motor configuration');
   assert.ok(fetched.includes('/i18n_en.js'));
   assert.equal(await zhPage.locator('#languageControl [data-language-option="en"]').getAttribute('aria-pressed'),'true');
   assert.deepEqual(await zhPage.evaluate(leftover),[]);
   await zhContext.close();
  }
  // The overview page.
  const home=await context.newPage();home.on('pageerror',e=>errors.push(e.message));
  await home.goto('https://home.local/home.html');
  await home.waitForTimeout(300);
  assert.deepEqual(await home.evaluate(leftover),[]);
  await home.evaluate(()=>updateHome([{slot:1,name:'连接',label:'已连接',connected:true,motors:[{key:'a',name:'设备',model:'C620',id:1,feedbackId:'0x201',canPort:1,connectionStatus:'online'}]}]));
  await home.waitForTimeout(200);
  assert.equal(await home.evaluate(()=>document.querySelector('.channel').textContent),'Device 1 · 连接Connected');
  assert.equal(await home.evaluate(()=>document.querySelector('.motor .source').textContent),'Device 1 · 连接 · CAN1');
  assert.equal(await home.evaluate(()=>document.querySelector('.motor h2').textContent),'设备');
  // The home page's own App settings (no device needed) is English too.
  await home.locator('#openAppSettings').click();
  assert.equal(await home.locator('#appSettingsTitle').textContent(),'App settings');
  assert.equal(await home.locator('#openAppSettings').getAttribute('aria-label'),'App settings');
  // Only the settings page: the overview above keeps the user's device names as written.
  assert.deepEqual(await home.evaluate(()=>{const CJK=/[㐀-鿿豈-﫿]/,left=[];for(const el of document.querySelectorAll('#appSettings, #appSettings *')){if(el.closest('[translate="no"],script,style'))continue;for(const n of el.childNodes)if(n.nodeType===3&&CJK.test(n.data))left.push(n.data.trim());for(const a of ['title','aria-label'])if(CJK.test(el.getAttribute(a)||''))left.push('@'+a+' '+el.getAttribute(a))}return left}),[]);
  // Without a native host (previews, other tests) pages stay Chinese.
  const plain=await browser.newContext();
  await plain.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  const preview=await plain.newPage();
  await preview.goto('https://app.local/index.html');
  assert.equal((await preview.locator('.tab[data-tab="motor"]').innerText()).trim(),'电机配置');
  await plain.close();
  // English at start but the dictionary fails to load, on both pages: one failure is
  // retried by the page itself; after two, choosing English again asks once more.
  for(const url of ['https://channel-1.local/index.html','https://home.local/home.html'])for(const failures of [1,2]){
   const ctx=await browser.newContext({viewport:{width:360,height:780}});
   let requests=0;
   await ctx.route('https://**/*',route=>{const path=new URL(route.request().url()).pathname;if(path==='/i18n_en.js'&&++requests<=failures)return route.abort();return route.fulfill({path:resolve(assets,path.slice(1))})});
   await ctx.addInitScript(bridge);
   const p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));
   await p.goto(url);
   if(failures===2){
    await p.waitForTimeout(300);
    assert.equal(await p.evaluate(()=>document.documentElement.lang),'zh-CN',url);
    assert.equal(requests,2,url);
    await p.evaluate(()=>{setAppLanguage('zh');setAppLanguage('en')});
   }
   await p.waitForFunction(()=>document.documentElement.lang==='en');
   await p.waitForTimeout(200);
   assert.equal(requests,failures+1,url);
   assert.deepEqual(await p.evaluate(leftover),[],url);
   await ctx.close();
  }
  assert.deepEqual(errors,[]);
  console.log('PASS: pages switch between Chinese and English, follow the native choice, and stay Chinese without a host.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
