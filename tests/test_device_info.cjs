// Exercise the production shared UI on phone + Linux/Windows desktop layout.
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']});
 try{
  for(const desktop of [false,true]){
   const page=await browser.newPage({viewport:desktop?{width:1320,height:920}:{width:412,height:915}}),errors=[];
   page.on('pageerror',e=>errors.push(String(e)));
   await page.route('https://app.local/**',r=>r.fulfill({path:resolve(__dirname,'../android/app/src/main/assets',new URL(r.request().url()).pathname.slice(1))}));
   await page.addInitScript(()=>{window.sentSettings=[];window.CanAndroid={send(hex){window.sentSettings.push(hex);},networkState(){},dashboard(){},setMonitorVisible(){},leaveDetail(){}};window.CAN_SCOPE_VERSION='2.0.2';});
   await page.goto('https://app.local/index.html');
   if(desktop)await page.addScriptTag({path:resolve(__dirname,'../desktop/can_scope/desktop.js')});
   await page.evaluate(()=>{onNative('state',{value:'ready'});showTab('settings');});
   assert((await page.locator('#deviceCompatibility').innerText()).includes('身份未知'));
   const identity=[1,28,2,3,2,0,1,2,2,0,2,1,3,7,1,3,0xe8,3,0x88,0x13];
   const send=async bytes=>page.evaluate(a=>processPacket(hexOf(new Uint8Array(a))),bytes);
   const lastSent=()=>page.evaluate(()=>Array.from(parsePacket(window.sentSettings.at(-1))));
   const remoteState=()=>page.evaluate(()=>({data:$('remoteData').value,rate:$('remoteRate').value,label:$('remoteRateLabel').textContent,options:Array.from($('remoteRate').options).filter(o=>!o.hidden).map(o=>o.value),text:document.querySelector('#view-settings').innerText}));
   // Opening device settings reads the device's current mode and baud as the defaults; no "keep unchanged" choice exists.
   const autoQuery=await lastSent();
   assert.deepEqual(autoQuery.slice(0,16),[1,0x19,...Array(14).fill(0)]);
   assert((await page.locator('#remoteResult').innerText()).includes('正在读取'));
   const autoReply=[...autoQuery];autoReply[1]=22;autoReply[3]=0;autoReply[4]=1;autoReply.splice(8,4,0x00,0xe1,0,0);await send(autoReply);
   let remote=await remoteState();
   assert.equal(remote.data,'1');assert.equal(remote.rate,'57600');assert.equal(remote.label,'UART 波特率');
   assert(!remote.text.includes('保持不变'));assert.deepEqual(remote.options,['9600','19200','38400','57600','115200','230400','460800','921600']);
   await page.selectOption('#remoteData','0');remote=await remoteState();
   assert.equal(remote.label,'CAN 波特率');assert.deepEqual(remote.options,['1000000','500000','250000','125000']);
   assert.equal(remote.rate,''); // CAN rate not reported yet: never preselect a UI default
   await page.selectOption('#remoteData','1');assert.equal((await remoteState()).rate,'57600');
   await page.evaluate(()=>showTab('settings'));assert.equal(await page.evaluate(()=>window.sentSettings.length),1); // one read per connection
   // UART status can precede the optional identity on any transport.
   await page.evaluate(()=>{const a=new Uint8Array(20);a.set([1,21,1,0]);put32(a,4,115200);processPacket(hexOf(a));showTab('settings');});
   assert(!(await page.locator('#uartModeHint').innerText()).includes('GPIO43'));
   await send(identity);
   assert((await page.locator('#uartModeHint').innerText()).includes('TX=GPIO11，RX=GPIO12'));
   assert((await page.locator('#deviceIdentity').innerText()).includes('ESP32-C5 · 硬件配置 v2.0 · 固件 2.0.2 · 协议 v1'));
   assert((await page.locator('#deviceCanPort').innerText()).includes('CAN1 · CN6'));
   assert((await page.locator('#deviceCompatibility').innerText()).includes('已识别 v2 C5'));
   assert((await page.locator('#deviceRadio').innerText()).includes('2.4 / 5 GHz'));
   assert((await page.locator('#deviceWiring').innerText()).includes('TX GPIO11 / RX GPIO12'));
   assert.equal(await page.locator('#firmwareUpgrade input,#firmwareUpgrade button').count(),0);
   assert((await page.locator('#firmwareUpgrade').innerText()).includes('仅支持 Wi-Fi OTA'));
   identity[6]=2;await send(identity);
   assert((await page.locator('#deviceIdentitySummary').innerText()).includes('CAN2 · CN5'));
   // v2mini has a distinct hardware profile; never show the old CAN2 wiring.
   identity[5]=1;identity[10]=1;await send(identity);
   assert((await page.locator('#deviceIdentity').innerText()).includes('v2mini'));
   assert((await page.locator('#deviceWiring').innerText()).includes('TX GPIO9 / RX GPIO10'));
   assert((await page.locator('#uartModeHint').innerText()).includes('TX=GPIO11，RX=GPIO12'));
   assert((await page.locator('#deviceWiring').innerText()).includes('K1 GPIO0 / K2 GPIO1'));
   assert.equal(await page.locator('#remoteNetwork').count(),0);
   await page.selectOption('#remoteRate','230400');await page.evaluate(()=>remoteDeviceSettings(true));
   const command=await lastSent();
   assert.deepEqual(command.slice(0,8),[1,0x19,1,6,0,1,0,0]);
   const reply=[...command];reply[1]=22;reply[2]=1;reply[3]=0;reply[4]=1;reply[5]=0;
   const stale=[...reply];stale[16]++;await send(stale);
   assert((await page.locator('#remoteResult').innerText()).includes('正在保存'));
   await send(reply);assert((await page.locator('#remoteResult').innerText()).includes('已保存到设备'));
   await page.evaluate(()=>remoteDeviceSettings(false));
   const query=await page.evaluate(()=>Array.from(parsePacket(window.sentSettings.at(-1))));
   assert.deepEqual(query.slice(2,16),Array(14).fill(0));
   reply[2]=0;reply.splice(16,4,...query.slice(16));await send(reply);
   assert((await page.locator('#remoteResult').innerText()).includes('已读取设备设置'));
   // UART -> CAN after a cold reconnect: no type5 exists while the device is in UART.
   await page.evaluate(()=>{
    window.t21=uart=>{const a=new Uint8Array(20);a.set([1,21,uart?1:0,0]);put32(a,4,115200);processPacket(hexOf(a));};
    window.t5=(rate,caps,seq)=>{const a=new Uint8Array(20);a.set([1,5,0,caps]);put32(a,4,rate);put32(a,16,seq||0);processPacket(hexOf(a));};
    window.lastCmd=()=>Array.from(parsePacket(window.sentSettings.at(-1)));
    window.ack22=(saved,data)=>{const q=lastCmd();q[1]=22;q[2]=saved;q[3]=0;q[4]=data;q[5]=0;put32(q,8,115200);processPacket(hexOf(new Uint8Array(q)));};
   });
   const reconnectUart=async()=>{
    await page.evaluate(()=>{onNative('state',{value:'idle'});onNative('state',{value:'ready'});t21(true);showTab('settings');});
    await page.waitForFunction(()=>window.lastCmd()[1]===0x19&&deviceSettingsBusy); // automatic read on the open settings page
    assert(await page.locator('#remoteData').isDisabled()); // late type22 cannot overwrite edits made during the read
    await page.evaluate(()=>ack22(0,1));
    assert.equal(await page.evaluate(()=>bridgeBitrate),0);
   };
   const sentCount=()=>page.evaluate(()=>window.sentSettings.length);
   // Either report order after the save ack, each report delivered exactly once (summary subscriptions filter repeats).
   for(const [target,reported,rateFirst] of [[1000000,1000000,false],[250000,500000,false],[1000000,1000000,true],[250000,1000000,true]]){
    await reconnectUart();
    await page.selectOption('#remoteData','0');await page.selectOption('#remoteRate',String(target));await page.evaluate(()=>remoteDeviceSettings(true));
    const canSave=await lastSent();assert.deepEqual(canSave.slice(0,16),[1,0x19,1,2,0,0,...Array(10).fill(0)]);
    await page.evaluate(()=>ack22(1,0));
    const before=await sentCount();
    assert(await page.evaluate(()=>deviceSettingsBusy));assert(await page.locator('#remoteRead').isDisabled());
    await page.evaluate(()=>remoteDeviceSettings(false));assert.equal(await sentCount(),before); // reads stay isolated
    if(rateFirst){
     await page.evaluate(r=>t5(r,1),reported);assert.equal(await sentCount(),before); // still UART: never 0x12 yet
     await page.evaluate(()=>t21(false));
    }else{
     await page.evaluate(()=>t21(false));assert.equal(await sentCount(),before); // wait for a fresh type5 first
     await page.evaluate(r=>t5(r,1),reported);
    }
    if(target===reported){
     assert.equal(await sentCount(),before);
     assert((await page.locator('#remoteResult').innerText()).includes('已保存到设备 · CAN 1 Mbit/s'));
     await page.waitForTimeout(50);assert.equal(await sentCount(),before);
    }else{
     const rateCommand=await lastSent();assert.equal(await sentCount(),before+1);
     assert.deepEqual(rateCommand.slice(0,8),[1,0x12,0,0,0x90,0xd0,0x03,0]);
     await page.evaluate(([r,seq])=>t5(r,1,seq),[target,rateCommand[16]|rateCommand[17]<<8]);
     assert((await page.locator('#remoteResult').innerText()).includes('CAN 波特率已应用'));
    }
    assert(!await page.evaluate(()=>deviceSettingsBusy));
    remote=await remoteState();assert.equal(remote.data,'0');assert.equal(remote.rate,String(target));
   }
   // Unedited CAN rate is never written: only the data mode changes, whichever entry the user came from.
   const expectNoRateWrite=async(from)=>{
    const after=await page.evaluate(f=>window.sentSettings.slice(f).map(h=>parsePacket(h)[1]),from);
    assert.deepEqual(after,[]);assert(!await page.evaluate(()=>deviceSettingsBusy));
    assert((await page.locator('#remoteResult').innerText()).includes('CAN 速率保持设备当前值'));
    assert.equal((await remoteState()).rate,'1000000');
   };
   // (a) CAN connected, read answered, no type5 yet; save without touching the form.
   await page.evaluate(()=>{onNative('state',{value:'idle'});onNative('state',{value:'ready'});t21(false);showTab('settings');});
   await page.waitForFunction(()=>deviceSettingsBusy);await page.evaluate(()=>ack22(0,0));
   assert.equal((await remoteState()).rate,'');
   await page.evaluate(()=>remoteDeviceSettings(true));
   assert.deepEqual((await lastSent()).slice(0,16),[1,0x19,1,2,0,0,...Array(10).fill(0)]);
   await page.evaluate(()=>ack22(1,0));let from=await sentCount();
   await page.evaluate(()=>{t5(1000000,1);t21(false);});await expectNoRateWrite(from);
   // (b) UART cold connect, only the mode changes to CAN.
   await reconnectUart();await page.selectOption('#remoteData','0');assert.equal((await remoteState()).rate,'');
   await page.evaluate(()=>remoteDeviceSettings(true));await page.evaluate(()=>ack22(1,0));from=await sentCount();
   await page.evaluate(()=>{t5(1000000,1);t21(false);});await expectNoRateWrite(from);
   // (c) Control: an explicit 500 kbit/s choice is applied once.
   await reconnectUart();await page.selectOption('#remoteData','0');await page.selectOption('#remoteRate','500000');
   await page.evaluate(()=>remoteDeviceSettings(true));await page.evaluate(()=>ack22(1,0));from=await sentCount();
   await page.evaluate(()=>{t5(1000000,1);t21(false);});
   const explicit=await page.evaluate(f=>window.sentSettings.slice(f).map(h=>Array.from(parsePacket(h))),from);
   assert.equal(explicit.length,1);assert.deepEqual(explicit[0].slice(0,8),[1,0x12,0,0,0x20,0xa1,0x07,0]);
   await page.evaluate(seq=>t5(500000,1,seq),explicit[0][16]|explicit[0][17]<<8);
   assert((await page.locator('#remoteResult').innerText()).includes('CAN 波特率已应用'));
   // The first rate report can arrive while the real select menu is open; the tapped row must still win.
   const rateLabels={1000000:'1 Mbit/s',500000:'500 kbit/s',250000:'250 kbit/s',125000:'125 kbit/s'};
   for(const reported of [1000000,500000,250000,125000])for(const chosen of [1000000,500000,250000,125000]){
    await page.evaluate(()=>{onNative('state',{value:'idle'});onNative('state',{value:'ready'});t21(false);showTab('settings');});
    await page.waitForFunction(()=>deviceSettingsBusy);await page.evaluate(()=>ack22(0,0));
    await page.locator('#remoteRate').click();assert(await page.evaluate(()=>SelectSheet.isOpen()));
    await page.evaluate(r=>t5(r,1),reported);
    await page.locator('.select-sheet-option',{hasText:rateLabels[chosen]}).click();
    assert.equal(await page.evaluate(()=>$('remoteRate').value),String(chosen));
    await page.evaluate(()=>remoteDeviceSettings(true));await page.evaluate(()=>ack22(1,0));
    const sent=await page.evaluate(()=>Array.from(parsePacket(window.sentSettings.at(-1))));
    if(chosen===reported)assert.equal(sent[1],0x19);
    else{assert.equal(sent[1],0x12);assert.equal(sent[4]|sent[5]<<8|sent[6]<<16,chosen);await page.evaluate(([r,seq])=>t5(r,1,seq),[chosen,sent[16]|sent[17]<<8]);}
    assert(!await page.evaluate(()=>deviceSettingsBusy));
   }
   // Timeout protection: a rate report alone never sends 0x12 while UART exit is unconfirmed.
   await reconnectUart();
   await page.selectOption('#remoteData','0');await page.selectOption('#remoteRate','250000');await page.evaluate(()=>remoteDeviceSettings(true));
   await page.evaluate(()=>{ack22(1,0);t5(1000000,1);});const beforeTimeout=await sentCount();
   await page.waitForFunction(()=>!deviceSettingsBusy,null,{timeout:9000});
   assert.equal(await sentCount(),beforeTimeout);assert((await page.locator('#remoteResult').innerText()).includes('仍未退出 UART'));
   // A disconnect while waiting abandons the second step and never sends 0x12.
   await reconnectUart();
   await page.selectOption('#remoteData','0');await page.selectOption('#remoteRate','125000');await page.evaluate(()=>remoteDeviceSettings(true));
   await page.evaluate(()=>ack22(1,0));let before=await sentCount();
   await page.evaluate(()=>onNative('state',{value:'idle'}));assert.equal(await sentCount(),before);
   assert((await page.locator('#remoteResult').innerText()).includes('连接变化'));
   await page.evaluate(()=>{onNative('state',{value:'ready'});t21(false);t5(500000,1);});
   assert(!(await page.evaluate(b=>window.sentSettings.slice(b).map(h=>parsePacket(h)[1]),before)).includes(0x12));
   // Known CAN device without the bitrate capability is refused before any write.
   await page.waitForFunction(()=>deviceSettingsBusy);await page.evaluate(()=>{ack22(0,0);t5(500000,0);});
   assert(!await page.evaluate(()=>deviceSettingsBusy));
   before=await sentCount();await page.selectOption('#remoteData','0');await page.selectOption('#remoteRate','250000');await page.evaluate(()=>remoteDeviceSettings(true));
   assert.equal(await sentCount(),before);assert((await page.locator('#remoteResult').innerText()).includes('不支持'));
   await page.evaluate(()=>{const a=new Uint8Array(20);a.set([1,21,1,0]);put32(a,4,115200);processPacket(hexOf(a));});
   await page.screenshot({path:desktop?'/tmp/v2mini-desktop-settings.png':'/tmp/v2mini-android-settings.png',fullPage:true});
   identity[5]=0;identity[10]=0;await send(identity);
   // Invalid schema, reserved bytes and impossible port never overwrite identity.
   for(const [index,value] of [[2,1],[15,0],[6,3],[7,0]]){const bad=[...identity];bad[index]=value;await send(bad);assert((await page.locator('#deviceCanPort').innerText()).includes('CAN2 · CN5'));}
   // Future / mismatched firmware is explicit, never silently labelled v2 ready.
   identity[11]=2;await send(identity);assert((await page.locator('#deviceCompatibility').innerText()).includes('协议版本不兼容'));
   identity[11]=1;identity[8]=1;await send(identity);assert((await page.locator('#deviceCompatibility').innerText()).includes('不匹配'));
   Object.assign(identity,{3:2,4:1,6:1,7:1,8:2,12:1});await send(identity);
   assert((await page.locator('#deviceCompatibility').innerText()).includes('旧目标兼容模式'));
   assert((await page.locator('#uartModeHint').innerText()).includes('TX=GPIO43，RX=GPIO44'));
   assert((await page.locator('#deviceRadio').innerText()).includes('STA：2.4 GHz'));
   assert(!(await page.locator('#deviceWiring').innerText()).includes('GPIO3/4'));
   await page.evaluate(()=>onNative('hostWifiScan',{scanning:false,rows:[{ssid:'Lab5',rssi:-42,secure:true,channel:36},{ssid:'Lab2',rssi:-58,secure:true,channel:6},{ssid:'Old',rssi:-60,secure:false},{ssid:'Unknown',rssi:-65,secure:true,channel:255}]}));
   const options=await page.locator('#wifiNetworks option').allTextContents();
   assert(options[1].includes('5 GHz · CH 36')&&options[2].includes('2.4 GHz · CH 6'));
   assert(!options[3].includes('GHz')&&!options[4].includes('GHz'));
   await page.waitForTimeout(4100);assert((await page.locator('#deviceCompatibility').innerText()).includes('已超时'));
   assert((await page.locator('#deviceIdentitySummary').innerText()).includes('端口未知'));
   assert(!await page.evaluate(()=>!!window.deviceUartWiring));
   await send(identity);await page.evaluate(()=>onNative('state',{value:'idle'}));
   await send(identity); // A delayed batch from a closed connection stays unknown.
   assert(!(await page.locator('#deviceIdentity').innerText()).includes('ESP32-S3'));
   assert((await page.locator('#deviceCanPort').innerText()).includes('端口未知'));
   // Old devices need no new command or packet to retain capability-based UI.
   await page.evaluate(()=>{onNative('state',{value:'ready'});const a=new Uint8Array(20);a.set([1,5,0,255]);put32(a,4,500000);processPacket(hexOf(a));});
   assert.equal(await page.locator('#busBitrate,#saveBitrate').count(),0); // CAN rate now lives only in remote settings
   assert((await page.locator('#deviceCompatibility').innerText()).includes('身份未知'));
   assert.deepEqual(errors,[]);await page.close();
  }
  console.log('Device identity UI: C5 CAN1/CAN2, versions, compatibility, legacy/malformed/expiry/disconnect, dual-band scan labels PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
