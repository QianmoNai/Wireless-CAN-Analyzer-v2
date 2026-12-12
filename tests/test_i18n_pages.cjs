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
  // The overview page.
  const home=await context.newPage();home.on('pageerror',e=>errors.push(e.message));
  await home.goto('https://home.local/home.html');
  await home.waitForTimeout(300);
  assert.deepEqual(await home.evaluate(leftover),[]);
  // Without a native host (previews, other tests) pages stay Chinese.
  const plain=await browser.newContext();
  await plain.route('https://**/*',route=>route.fulfill({path:resolve(assets,new URL(route.request().url()).pathname.slice(1))}));
  const preview=await plain.newPage();
  await preview.goto('https://app.local/index.html');
  assert.equal((await preview.locator('.tab[data-tab="motor"]').innerText()).trim(),'电机配置');
  await plain.close();
  assert.deepEqual(errors,[]);
  console.log('PASS: pages switch between Chinese and English, follow the native choice, and stay Chinese without a host.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
