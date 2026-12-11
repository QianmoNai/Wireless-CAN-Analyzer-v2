// Phone Wi-Fi OTA entry in the shared settings page: visible only with the
// Android bridge, enabled only on a ready Wi-Fi link, and driven by native events.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  for(const android of [false,true]){
   const page=await browser.newPage({viewport:{width:412,height:915}}),errors=[];
   page.on('pageerror',e=>errors.push(String(e)));
   await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
   await page.addInitScript(android=>{
    window.otaCalls=0;
    window.CanAndroid={send(){},networkState(){},dashboard(){},setMonitorVisible(){},leaveDetail(){},connectionMode(){}};
    if(android)window.CanAndroid.firmwareUpdate=()=>{window.otaCalls++;};
   },android);
   await page.goto('https://app.local/index.html');
   await page.evaluate(()=>showTab('settings'));
   assert((await page.locator('#firmwareUpgrade').innerText()).includes('仅支持 Wi-Fi OTA'));
   if(!android){
    // Desktop / preview: no phone OTA button; desktop uses its own menu.
    assert.equal(await page.locator('#firmwareOta').isVisible(),false);
    await page.close();assert.deepEqual(errors,[]);continue;
   }
   const button=page.locator('#firmwareOtaButton');
   assert(await button.isVisible());
   assert(await button.isDisabled());
   assert((await page.locator('#firmwareOtaStatus').innerText()).includes('局域网 Wi-Fi'));
   // BLE link: still disabled.
   await page.evaluate(()=>{onNative('networkMode',{mode:'ble'});onNative('state',{value:'ready',transport:'ble',name:'x'});});
   assert(await button.isDisabled());
   await page.evaluate(()=>{onNative('networkMode',{mode:'wifi',ip:'192.168.1.20'});onNative('state',{value:'ready',transport:'wifi',name:'x'});});
   assert(await button.isEnabled());
   assert((await page.locator('#firmwareOtaStatus').innerText()).includes('can_scope_v2mini.bin'));
   await button.click();
   assert.equal(await page.evaluate(()=>window.otaCalls),1);
   // Progress pauses the link; the button stays busy until the result.
   await page.evaluate(()=>{onNative('otaProgress',{message:'正在传输固件 42%',busy:true,phase:'upload',percent:42});onNative('state',{value:'idle',transport:'wifi',name:'x'});});
   assert(await button.isDisabled());
   assert.equal(await page.locator('#firmwareOtaProgress').evaluate(e=>e.value),42);
   assert(await page.locator('#firmwareOtaProgress').isVisible());
   await page.evaluate(()=>onNative('otaProgress',{message:'已尝试启动切换但未收到完整确认，正在核对设备构建',busy:true,phase:'verify',percent:100}));
   assert((await page.locator('#firmwareOtaStatus').innerText()).includes('未收到完整确认'));
   await page.evaluate(()=>onNative('otaResult',{message:'升级完成，已通过 Wi-Fi 核对重启后的完整固件构建标识。可重新连接继续采集',busy:false,ok:true,outcome:'verified',commitAcknowledged:false}));
   assert(!(await page.locator('#firmwareOtaProgress').isVisible()));
   assert((await page.locator('#firmwareOtaStatus').innerText()).includes('升级完成'));
   assert(await page.locator('#firmwareOtaStatus').evaluate(e=>e.classList.contains('ota-ok')));
   // The result stays readable after a reconnect, and the button comes back.
   await page.evaluate(()=>onNative('state',{value:'ready',transport:'wifi',name:'x'}));
   assert(await button.isEnabled());
   assert((await page.locator('#firmwareOtaStatus').innerText()).includes('升级完成'));
   await page.evaluate(()=>onNative('otaResult',{message:'请先通过 Wi-Fi 连接要升级的分析仪（蓝牙不支持固件升级）',busy:false,ok:false}));
   assert(await page.locator('#firmwareOtaStatus').evaluate(e=>e.classList.contains('ota-fail')));
   assert.deepEqual(errors,[]);
   await page.close();
  }
 }finally{await browser.close();}
 console.log('android firmware OTA UI OK');
})().catch(e=>{console.error(e);process.exit(1);});
