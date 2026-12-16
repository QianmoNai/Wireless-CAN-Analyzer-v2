// Shared Android WebView / desktop scripts, simulated native bridges only.
const {chromium}=require('playwright');
const {resolve}=require('node:path');
const {readFileSync}=require('node:fs');
const {runInNewContext}=require('node:vm');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
const Zdt=runInNewContext(readFileSync(resolve(assets,'zdt_uart.js'),'utf8')+'\nZdtUart',{performance});
const bytes=hex=>Uint8Array.from(Buffer.from(hex.replace(/ /g,''),'hex'));
// Emm42 V5.0 Rev1.3 p.50 and a synthetic X frame with distinct units and offsets.
const emm=bytes('01 43 1F 09 5C 67 00 03 43 EB 01 00 01 00 00 00 00 00 01 00 01 00 00 01 00 00 00 08 03 03 6B');
const x=bytes('01 43 25 0C 5C 67 00 6B 02 73 30 B5 43 EB 01 00 00 0E 10 01 05 DC 00 00 00 00 10 01 00 00 00 08 01 05 03 0D 6B');
function protocol(){
 const result=[];
 const make=(profile='emm',check='6b',address=1)=>Zdt.create(address,profile,check,(code,data)=>result.push({...data}));
 const decoder=make();
 for(const addr of [0,256,1.5,NaN])assert.equal(make('emm','6b',addr),null);
 assert.throws(()=>decoder.request(0xf6));
 assert.deepEqual([...decoder.request(0x43)],[1,0x43,0x7a,0x6b]);
 for(let i=1;i<emm.length;i++){
  decoder.push(emm.slice(0,i));assert.equal(result.length,0);
  decoder.push(emm.slice(i));
  assert.deepEqual(result.pop(),{voltage:23655,phase:3,encoder:17387,target:-360,speed:0,position:-360,error:-8*360/65536,home:3,flags:3});
 }
 decoder.push(emm.slice(0,4),100);
 decoder.push(bytes('01 35 01 05 DC 6B'),3100);
 assert.deepEqual(result.splice(0),[{speed:-1500}],'passive partial frame expires after idle');
 const other=emm.slice();other[0]=2;other.set([1,0x3a,3,0x6b],4);
 for(const frame of [other,x])for(const b of frame)decoder.push(Uint8Array.of(b));
 for(const index of [2,3,10,15,18,23,30]){
  const bad=emm.slice();bad[index]=0xff;decoder.push(bad);
 }
 decoder.push(bytes('01 35 02 00 01 6B 01 00 EE 6B 01 43 7A 6B'));
 assert.equal(result.length,0,'reject wrong address, profile, length, count, sign, checksum and echo');
 decoder.push(bytes('00 FF 01 24 5C 6A 6B 01 27 02 73 6B 01 31 8D 9E 6B 01 35 01 05 DC 6B 01 3A 83 6B 01 3B 03 6B'));
 assert.deepEqual(result.splice(0),[{voltage:23658},{phase:627},{encoder:36254},{speed:-1500},{flags:0x83},{home:3}]);
 decoder.push(bytes('01 33 01 FF FF FF FF 6B 01 36 00 00 01 00 00 6B 01 37 01 00 00 00 08 6B'));
 assert.deepEqual(result.splice(0),[{target:-0xffffffff*360/65536},{position:360},{error:-8*360/65536}]);
 const xd=make('x');
 xd.push(emm);
 for(const b of x)xd.push(Uint8Array.of(b));
 assert.deepEqual(result.splice(0),[{voltage:23655,busCurrent:107,phase:627,rawEncoder:12469,encoder:17387,
  target:-360,speed:-150,position:1.6,error:-0.08,temperature:-5,home:3,flags:13}]);
 // A truncated passive report can reach the app after the click. While a read
 // waits, the later complete frame wins; the 292 mV splice is never reported.
 const late=(...parts)=>{
  const d=make();d.discard();d.expect(0x24);
  parts.forEach((part,n)=>d.push(bytes(part),1000+n*20));
  return result.splice(0);
 };
 assert.deepEqual(late('01 24','01 24 6B 10 6B'),[{voltage:27408}],'fragment after click');
 assert.deepEqual(late('01 24 01 24 6B 10 6B'),[{voltage:27408}],'fragment and reply in one batch');
 assert.deepEqual(late('01 24','01 24 6B','10 6B'),[{voltage:27408}],'reply split after fragment');
 assert.deepEqual(late('01','24 6B','10 6B'),[{voltage:27408}],'ordinary split reply');
 assert.deepEqual(late('01 24 01 24 6B'),[],'ambiguous reply waits rather than shows a splice');
 assert.deepEqual(late('01 24 5C 6A 6B 01 24 5C 6A 6B'),[{voltage:23658},{voltage:23658}],'later frames stay passive');
 // A fragment of another function code must neither answer the read nor
 // swallow the real reply, in either direction, batched or split.
 for(const parts of [['01 24','01 31 6B 10 6B'],['01 24 01 31 6B 10 6B'],['01 24','01 31 6B','10 6B']])
  assert.deepEqual(late(...parts),[{encoder:27408}],'voltage fragment before encoder report');
 for(const parts of [['01 31','01 24 6B 10 6B'],['01 31 01 24 6B 10 6B'],['01 31','01 24 6B','10 6B']])
  assert.deepEqual(late(...parts),[{voltage:27408}],'encoder fragment before voltage reply');
 assert.deepEqual(late('01 27 01 31 6B'),[],'reply whose value holds a header waits');
 assert.deepEqual(late('01 36 00 01 24 5C 6A 6B'),[{position:0x01245c6a*360/65536}],'frame inside a frame is payload');
 assert.deepEqual(late('02 24 5C 6A 6B 01 24 6B 10 6B'),[{voltage:27408}],'other motors are still skipped whole');
 // Every way of cutting the stream into batches gives the same answer.
 const splits=(hex,code,expect,label)=>{
  const all=bytes(hex);
  for(let mask=0;mask<1<<(all.length-1);mask++){
   const d=make();d.expect(code);
   let start=0,n=0;
   for(let cut=1;cut<=all.length;cut++)if(cut===all.length||mask&(1<<(cut-1))){d.push(all.slice(start,cut),1000+n++);start=cut;}
   assert.deepEqual(result.splice(0),expect,`${label} split ${mask}`);
  }
 };
 splits('01 24 01 24 6B 10 6B',0x24,[{voltage:27408}],'same-code fragment');
 splits('01 24 01 31 6B 10 6B',0x24,[{encoder:27408}],'voltage fragment');
 splits('01 31 01 24 6B 10 6B',0x24,[{voltage:27408}],'encoder fragment');
 // Consecutive complete reports keep their boundaries, even when the first
 // payload holds a position header; the read stays open until a real 0x36.
 const target={target:0x13600*360/65536};
 splits('01 33 00 00 01 36 00 6B 01 3A 03 6B',0x36,[target,{flags:3}],'target then status');
 const open=make();open.expect(0x36);
 open.push(bytes('01 33 00 00 01 36 00 6B 01 3A 03 6B'),0);
 open.push(bytes('01 36 00 00 00 01 00 6B'),20);
 assert.deepEqual(result.splice(0),[target,{flags:3},{position:256*360/65536}]);
 const status=make();status.expect(0x43);
 status.push(emm.slice(0,4),0);status.push(emm,20);
 assert.equal(result.splice(0).length,1,'late system status fragment');
 const passive=make();
 passive.push(bytes('01 24'),0);passive.push(bytes('01 24 6B 10 6B'),20);
 assert.deepEqual(result.splice(0),[{voltage:292}],'passive stream has no request to anchor it');
 const xor=make('emm','xor',255),crc=make('emm','crc8');
 assert.deepEqual([...xor.request(0x35)],[255,0x35,0xca]);
 xor.push(bytes('FF 3A 03 6B FF 3A 03 C6'));
 assert.deepEqual([...crc.request(0x43)],[1,0x43,0x7a,0x8c]);
 crc.push(bytes('01 35 01 05 DC 00 01 35 01 05 DC E6'));
 assert.deepEqual(result,[{flags:3},{speed:-1500}]);
}
async function ui(browser,desktop){
 const page=await browser.newPage({viewport:{width:desktop?1280:360,height:840}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('https://app.local/**',r=>r.fulfill({path:resolve(assets,new URL(r.request().url()).pathname.slice(1))}));
 await page.addInitScript(()=>{
  window.writes=[];
  window.CanAndroid=new Proxy({send:p=>writes.push(p),uartSend:(id,data)=>writes.push({id,data})},{get:(obj,key)=>obj[key]||(()=>{})});
 });
 await page.goto('https://app.local/index.html');
 if(desktop)await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope/desktop.js')});
 await page.evaluate(()=>{
  window.report=(baud=115200,mode=1)=>{
   const p=new Uint8Array(20);p.set([1,21,mode,0]);put32(p,4,baud);uartPacket(p);
  };
  onNative('state',{value:'ready',name:'UART'});report();
  window.heartbeat=setInterval(()=>report(),1000);
  $('uartFormat').value='text';$('uartEnding').value='crlf';$('uartInput').value='draft';
 });
 assert(await page.locator('#zdtBody').isHidden());
 await page.selectOption('#zdtModel',desktop?'x':'emm42');
 for(const address of ['0','256','1.5','1000']){
  await page.fill('#zdtAddress',address);assert(await page.isDisabled('#zdtRead'));
 }
 await page.fill('#zdtAddress','1');
 assert.equal(await page.evaluate(()=>writes.length),0);
 // Old prefix plus the first three response bytes can look like a valid 292 mV report.
 await page.selectOption('#zdtCode','24');
 await page.evaluate(()=>{
  uartBatch({uart:'0124',first:1,last:1});
  $('zdtRead').click();
  uartBatch({uart:'01246b',first:2,last:2});
  uartMotor.render();
 });
 assert.equal(await page.innerText('#zdtValues'),'');
 await page.evaluate(desktop=>{
  const write=writes.shift();
  if(desktop)onNative('uartTx',{uartTx:{id:write.id,confirmed:3,total:3,done:true}});
  else{
   const p=parsePacket(write);p[1]=20;p[3]=p[2];p[2]=0;uartPacket(p);onNative('writeDone',{success:true});
  }
  uartBatch({uart:'106b',first:3,last:3});
  uartMotor.render();
 },desktop);
 assert.match(await page.innerText('#zdtValues'),/27408 mV/);
 await page.evaluate(()=>$('uartClear').click());
 // The same fragment can still be on the radio link when the read starts.
 await page.evaluate(()=>{
  $('zdtRead').click();
  uartBatch({uart:'0124',first:1,last:1});
  uartBatch({uart:'01246b',first:2,last:2});
  uartMotor.render();
 });
 assert.equal(await page.innerText('#zdtValues'),'');
 await page.evaluate(desktop=>{
  const write=writes.shift();
  if(desktop)onNative('uartTx',{uartTx:{id:write.id,confirmed:3,total:3,done:true}});
  else{
   const p=parsePacket(write);p[1]=20;p[3]=p[2];p[2]=0;uartPacket(p);onNative('writeDone',{success:true});
  }
  uartBatch({uart:'106b',first:3,last:3});
  uartMotor.render();
 },desktop);
 assert.match(await page.innerText('#zdtValues'),/27408 mV/);
 assert(await page.isEnabled('#zdtRead'));
 // A late voltage fragment before an encoder report must not read as 305 mV.
 await page.evaluate(()=>$('uartClear').click());
 await page.evaluate(desktop=>{
  $('zdtRead').click();
  const write=writes.shift();
  if(desktop)onNative('uartTx',{uartTx:{id:write.id,confirmed:3,total:3,done:true}});
  else{
   const p=parsePacket(write);p[1]=20;p[3]=p[2];p[2]=0;uartPacket(p);onNative('writeDone',{success:true});
  }
  uartBatch({uart:'0124',first:1,last:1});
  uartBatch({uart:'01316b',first:2,last:2});
  uartBatch({uart:'106b',first:3,last:3});
  uartMotor.render();
 },desktop);
 assert.doesNotMatch(await page.innerText('#zdtValues'),/mV/);
 assert(await page.isDisabled('#zdtRead'),'another parameter does not answer the read');
 await page.evaluate(()=>{uartBatch({uart:'01246b106b',first:4,last:4});uartMotor.render();});
 assert.match(await page.innerText('#zdtValues'),/27408 mV/);
 assert(await page.isEnabled('#zdtRead'));
 // Two genuine reports whose first payload holds a position header.
 await page.evaluate(()=>$('uartClear').click());
 await page.selectOption('#zdtCode','36');
 await page.evaluate(desktop=>{
  $('zdtRead').click();
  const write=writes.shift();
  if(desktop)onNative('uartTx',{uartTx:{id:write.id,confirmed:3,total:3,done:true}});
  else{
   const p=parsePacket(write);p[1]=20;p[3]=p[2];p[2]=0;uartPacket(p);onNative('writeDone',{success:true});
  }
  uartBatch({uart:'013300000136006b',first:1,last:1});
  uartBatch({uart:'013a036b',first:2,last:2});
  uartMotor.render();
 },desktop);
 assert(await page.isDisabled('#zdtRead'),'no position reply has arrived');
 assert.doesNotMatch(await page.innerText('#zdtValues'),/9861561/);
 await page.evaluate(()=>{uartBatch({uart:'013600000001006b',first:3,last:3});uartMotor.render();});
 assert(await page.isEnabled('#zdtRead'));
 await page.evaluate(()=>$('uartClear').click());
 await page.selectOption('#zdtCode','43');
 await page.click('#zdtRead');
 assert(await page.isDisabled('#uartSend'));
 assert.equal(await page.inputValue('#uartInput'),'draft');
 const sent=await page.evaluate(desktop=>{
  const write=writes[0];
  if(desktop){
   onNative('uartTx',{uartTx:{id:write.id,confirmed:4,total:4,done:true}});
   return write.data.toLowerCase();
  }
  const p=parsePacket(write);p[1]=20;p[3]=p[2];p[2]=0;uartPacket(p);onNative('writeDone',{success:true});
  return hexOf(p.slice(4,4+p[3])).toLowerCase();
 },desktop);
 assert.equal(sent,'01437a6b');
 assert(await page.isEnabled('#uartSend'));
 assert(await page.isDisabled('#zdtRead'),'TX confirmation is not motor feedback');
 await page.evaluate(({desktop,frame})=>{
  for(let i=0;i<frame.length;i+=10){
   const seq=i/10+1,data=frame.slice(i,i+10);
   if(desktop)uartBatch({uart:hexOf(data),first:seq,last:seq});
   else{const p=new Uint8Array(20);p.set([1,19,data.length,0,...data]);put32(p,16,seq);uartPacket(p);}
  }
 },{desktop,frame:[...(desktop?x:emm)]});
 await page.waitForFunction(()=>$('zdtValues').innerText.includes('23655 mV'));
 assert(await page.isEnabled('#zdtRead'));
 assert.match(await page.innerText('#zdtValues'),desktop?/堵转保护/:/已到位/);
 assert.match(await page.innerText('#uartLog'),/01 43/);
 await page.evaluate(()=>applyAppLanguage('en','en'));
 await page.waitForFunction(()=>!/[㐀-鿿]/.test($('uartMotor').innerText));
 assert.equal(await page.evaluate(()=>$('uartMotor').scrollWidth<=$('uartMotor').clientWidth+1),true);
 await page.evaluate(()=>{
  $('uartClear').click();
  uartBatch({uart:'013501',first:1,last:1});uartBatch({uart:'05dc6b',first:3,last:3});
  uartMotor.render();
 });
 assert.equal(await page.innerText('#zdtValues'),'','sequence gap discards partial reply');
 await page.evaluate(()=>{uartBatch({uart:'01350105dc6b',first:4,last:4});uartMotor.render();});
 assert.match(await page.innerText('#zdtValues'),/RPM/);
 await page.evaluate(()=>{clearInterval(heartbeat);report(9600);});
 assert.equal(await page.innerText('#zdtValues'),'');
 // A plain composer write still owns the same transport and retains its CRLF.
 await page.click('#uartSend');
 assert(await page.isDisabled('#zdtRead'));
 assert.equal(await page.evaluate(desktop=>desktop?writes[1].data:hexOf(parsePacket(writes[1]).slice(4,11)),desktop),'64726166740d0a');
 await page.evaluate(()=>{report(9600,0);onNative('state',{value:'idle'});});
 assert(await page.isDisabled('#zdtRead'));
 assert.equal(await page.evaluate(()=>writes.length),2,'no automatic replay');
 if(desktop){
  // A stale prefix just before timeout cannot swallow the next query's reply.
  await page.evaluate(()=>{
   onNative('state',{value:'ready',name:'UART'});report();
   window.heartbeat=setInterval(()=>report(),1000);
  });
  await page.selectOption('#zdtModel','emm42');
  await page.selectOption('#zdtCode','43');
  await page.click('#zdtRead');
  await page.evaluate(()=>{
   onNative('uartTx',{uartTx:{id:writes.at(-1).id,confirmed:4,total:4,done:true}});
   uartBatch({uart:'013a036b',first:1,last:1});
   setTimeout(()=>uartBatch({uart:'01431f09',first:2,last:2}),1500);
  });
  assert(await page.isDisabled('#zdtRead'),'other parameters do not complete the request');
  await page.waitForFunction(()=>$('zdtStatus').innerText.includes('No matching feedback'),null,{timeout:6000});
  assert(await page.isEnabled('#zdtRead'));
  assert.equal(await page.evaluate(()=>writes.length),3,'no retry on motor timeout');
  await page.selectOption('#zdtCode','35');
  await page.click('#zdtRead');
  assert.equal(await page.evaluate(()=>writes.at(-1).data),'01356b');
  await page.evaluate(()=>{
   onNative('uartTx',{uartTx:{id:writes.at(-1).id,confirmed:3,total:3,done:true}});
   uartBatch({uart:'01350105dc6b',first:3,last:3});
  });
  await page.waitForFunction(()=>$('zdtValues').innerText.includes('-1500.0 RPM'));
  assert(await page.isEnabled('#zdtRead'));
 }
 assert.deepEqual(errors,[]);await page.close();
}
(async()=>{
 protocol();
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||undefined,args:['--no-sandbox']});
 try{await ui(browser,false);await ui(browser,true);}finally{await browser.close();}
 console.log('PASS: ZDT Emm and X feedback, checksums, gaps, UART transfers and mode isolation');
})().catch(e=>{console.error(e);process.exitCode=1});
