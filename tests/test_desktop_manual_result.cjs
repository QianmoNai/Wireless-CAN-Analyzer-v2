const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
// Desktop manual-send result lines: a frame the device flushed on a motor stop
// (engine status 已取消…) is neutral, not a red failure.
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
  await page.addInitScript(()=>{window.CanAndroid={dashboard(){},showDetail(){},leaveDetail(){},setPolling(){}}});
  await page.goto('https://app.local/index.html');
  await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope/desktop.js')});
  const rows=await page.evaluate(()=>{
   const statuses={1:'CAN 发送成功（已收到 ACK）',2:'CAN 发送失败，错误标志 0x08',3:'已取消：设备在电机停机或切换 UART 时清空了发送队列，此帧未发送到总线',4:'连接已断开，结果未知'};
   for(const token of [1,2,3,4]){onNative('manualResult',{token,status:'等待 CAN 发送结果'});onNative('manualResult',{token,status:statuses[token]})}
   return [...document.querySelectorAll('#sendResult .manual-result')].map(l=>[l.dataset.token,l.dataset.state,getComputedStyle(l).color]);
  });
  const state=Object.fromEntries(rows.map(([t,s])=>[t,s])),color=Object.fromEntries(rows.map(([t,,c])=>[t,c]));
  assert.deepEqual(state,{1:'success',2:'failed',3:'cancelled',4:'unknown'});
  assert.notEqual(color[3],color[2]);
  assert.deepEqual(errors,[]);
  console.log('Desktop manual result: success/failed/unknown and stop-flushed frame shown as neutral cancelled PASS');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
