'use strict';
window.deviceUartWiring='';window.devicePollingSupported=false;window.deviceFdSupported=false;window.deviceFdChannels=0;window.bridgeBitrate=0;window.nameSaving=false;window.deviceSettingsBusy=false;
const bleNameDecoder=typeof TextDecoder==='function'?new TextDecoder('utf-8',{fatal:true}):null;
const REMOTE_UART_BAUDS=[9600,19200,38400,57600,115200,230400,460800,921600],REMOTE_CAN_RATES=[1000000,500000,250000,125000];
// Remote settings keep one choice per data mode; the right-hand list follows the selected mode.
let remoteChoice={uart:115200,can:0},remoteEdited={uart:false,can:false},remoteAutoRead=false,pendingCanRate=null,settingsGeneration=0;
let capabilities=0,currentBleName='',settingsRequest=null,nameEdited=false,settingsToken=1,hasConfigPacket=false;
function watchSettings(){const busy=!!settingsRequest||!!pendingCanRate;window.deviceSettingsBusy=busy;
 // The UART->CAN save is one operation: keep remote controls locked until both steps settle, and while a read is in flight.
 for(const id of ['remoteData','remoteRate','remoteRead','remoteSave'])$(id).disabled=busy;
 window.nameSaving=!!settingsRequest&&settingsRequest.kind==='name';$('saveBleName').disabled=!connected||!(capabilities&4)||!!settingsRequest;}
function settingsResultId(kind){return kind==='name'?'bleNameResult':'remoteResult'}
function finishSettings(message){if(!settingsRequest)return;const kind=settingsRequest.kind;clearTimeout(settingsRequest.timer);settingsRequest=null;$(settingsResultId(kind)).textContent=message;watchSettings()}
function deviceWriteFailed(message){finishSettings(message)}
function nameInputChanged(){nameEdited=true;$('bleNameResult').textContent=new TextEncoder().encode($('bleNameInput').value.trim()).length+' / 16 字节'}
function startSettings(kind,request,a){if(!connected)throw Error('请先连接设备');if(settingsRequest||(pendingCanRate&&kind!=='remoteRate'))throw Error('请等待当前设置完成');settingsRequest={kind,...request,timer:setTimeout(()=>finishSettings('未收到设置结果；状态未知，请重连确认'),7000)};watchSettings();$(settingsResultId(kind)).textContent=request.reading?'正在读取设备设置…':'正在保存到 ESP32…';invoke('send',hexOf(a))}
function saveBleName(){try{
 if(!(capabilities&4))throw Error('当前固件不支持永久保存名称，请更新固件');const name=$('bleNameInput').value.trim(),bytes=new TextEncoder().encode(name);
 if(!bytes.length||bytes.length>16||/[\u0000-\u001f\u007f-\u009f]/.test(name))throw Error('名称须为 1–16 个 UTF-8 字节，不能包含控制字符');
 const a=new Uint8Array(20);a[0]=1;a[1]=0x13;a[2]=bytes.length;a.set(bytes,4);startSettings('name',{name},a);
 }catch(e){$('bleNameResult').textContent=e.message}}
function remoteRateText(uart,value){return uart?String(value):value>=1000000?value/1000000+' Mbit/s':value/1000+' kbit/s'}
function renderRemoteRate(){
 const uart=$('remoteData').value==='1',list=uart?REMOTE_UART_BAUDS:REMOTE_CAN_RATES,select=$('remoteRate');
 // An unknown CAN rate is shown as such; a UI default must never be written to the device unless the user picks it.
 const value=uart?remoteChoice.uart:remoteChoice.can||bridgeBitrate,known=list.includes(value);
 $('remoteRateLabel').textContent=uart?'UART 波特率':'CAN 波特率';
 // Rebuild options only when the mode changes: an open select menu keeps references to the existing option nodes.
 const mode=uart?'uart':'can';
 if(select.dataset.mode!==mode){
  const waiting=new Option(uart?'未知':'等待设备上报','');waiting.hidden=true;waiting.disabled=true;
  select.replaceChildren(waiting,...list.map(v=>new Option(remoteRateText(uart,v),String(v))));select.dataset.mode=mode;
 }
 select.value=known?String(value):'';
}
function remoteModeChanged(){renderRemoteRate()}
function remoteRateChanged(){const uart=$('remoteData').value==='1',value=Number($('remoteRate').value);if(uart){remoteChoice.uart=value;remoteEdited.uart=true}else{remoteChoice.can=value;remoteEdited.can=true}}
function remoteSettingsShown(){
 // Read once per connection so the selectors start from the device's current values.
 if(!connected||remoteAutoRead||settingsRequest)return;remoteAutoRead=true;remoteDeviceSettings(false);
}
function remoteDeviceSettings(save){try{
 const a=new Uint8Array(20);a[0]=1;a[1]=0x19;let canRate=0,waitExit=false;
 if(save){
  // Hosts only offer CAN/UART selection and the matching baud; network mode stays on the device.
  const uart=$('remoteData').value==='1',rate=Number($('remoteRate').value);
  if(uart){if(!REMOTE_UART_BAUDS.includes(rate))throw Error('无效 UART 波特率');a[3]=6;a[5]=1;put32(a,8,rate);}
  else{
   // Only a rate the user explicitly picked is applied; otherwise just switch the data mode and keep the device's rate.
   const explicit=remoteEdited.can&&$('remoteRate').value!=='';
   if(explicit&&!REMOTE_CAN_RATES.includes(rate))throw Error('无效 CAN 波特率');
   // type5 is only published in CAN mode, so capability bits stay unknown while the device is in UART.
   waitExit=!!window.uartMode;
   if(explicit&&!waitExit&&hasConfigPacket&&rate!==bridgeBitrate&&!(capabilities&1))throw Error('当前固件不支持设置 CAN 波特率');
   a[3]=2;canRate=explicit?rate:0;
  }
  a[2]=1;
 }
 const seq=settingsToken++;put32(a,16,seq);startSettings('remote',{seq,canRate,waitExit,reading:!save},a);
 }catch(e){$('remoteResult').textContent=e.message}}
function cancelPendingCanRate(message){if(!pendingCanRate)return;clearTimeout(pendingCanRate.timer);pendingCanRate=null;if(message)$('remoteResult').textContent=message;watchSettings()}
function queueCanRate(rate,waitExit){
 // Firmware rejects 0x12 while UART is selected; wait for this connection to report CAN and a fresh type5.
 remoteEdited.can=true;
 // The rate report (type5) and the UART-exit report (type21) may arrive in either order after the save ack.
 pendingCanRate={rate,generation:settingsGeneration,exited:!waitExit||!window.uartMode,configSeen:!waitExit&&hasConfigPacket,timer:setTimeout(()=>{
  if(!pendingCanRate)return;
  cancelPendingCanRate(pendingCanRate.exited&&!pendingCanRate.configSeen?'已切换为 CAN，但未收到设备 CAN 速率上报，CAN 波特率未应用；请稍后再保存一次':'已保存为 CAN，但设备仍未退出 UART，CAN 波特率未应用；请稍后再保存一次');
 },8000)};
 $('remoteResult').textContent=!pendingCanRate.exited?'已保存为 CAN，等待设备退出 UART…':pendingCanRate.configSeen?'已保存为 CAN，正在应用 CAN 波特率…':'已切换为 CAN，等待设备上报 CAN 速率…';
 watchSettings();
 advanceCanRate();
}
function advanceCanRate(){
 const job=pendingCanRate;if(!job||!job.exited||!job.configSeen||!connected||job.generation!==settingsGeneration||settingsRequest)return;
 clearTimeout(job.timer);pendingCanRate=null;
 if(job.rate===bridgeBitrate){remoteEdited.can=false;watchSettings();$('remoteResult').textContent='已保存到设备 · CAN '+remoteRateText(false,job.rate);return;}
 if(!(capabilities&1)){remoteEdited.can=false;remoteChoice.can=bridgeBitrate;renderRemoteRate();watchSettings();$('remoteResult').textContent='已切换为 CAN；当前固件不支持设置 CAN 波特率，仍为 '+remoteRateText(false,bridgeBitrate);return;}
 const a=new Uint8Array(20);a[0]=1;a[1]=0x12;put32(a,4,job.rate);const seq=settingsToken++;put32(a,16,seq);
 try{startSettings('remoteRate',{seq,rate:job.rate},a);$('remoteResult').textContent='已切换为 CAN，正在应用 CAN 波特率…';}
 catch(e){watchSettings();$('remoteResult').textContent='已切换为 CAN，但 CAN 波特率未应用：'+e.message}
}
window.remoteDataModeReported=uart=>{
 // Only a type21 from the current connection can move the UART->CAN save forward.
 const job=pendingCanRate;if(!connected||!job||job.exited||job.generation!==settingsGeneration||uart)return;
 job.exited=true;
 if(job.configSeen)advanceCanRate();else $('remoteResult').textContent='已切换为 CAN，等待设备上报 CAN 速率…';
};
function devicePacket(a){
 if(a[1]===22){
  if(!connected||!settingsRequest||settingsRequest.kind!=='remote'||u32(a,16)!==settingsRequest.seq||a[2]>2||a[3]>4||a[4]>1||a.slice(5,8).some(x=>x)||a.slice(12,16).some(x=>x)||![9600,19200,38400,57600,115200,230400,460800,921600].includes(u32(a,8)))return;
  const canRate=settingsRequest.canRate,waitExit=settingsRequest.waitExit;
  $('remoteData').value=String(a[4]);remoteChoice.uart=u32(a,8);remoteChoice.can=bridgeBitrate;remoteEdited={uart:false,can:false};renderRemoteRate();
  finishSettings(a[2]===2?'设备保存失败，显示的是原设置':a[2]===1?(a[4]===0&&!canRate?'已保存到设备 · CAN 速率保持设备当前值':'已保存到设备'):'已读取设备设置');
  if(a[2]===1&&canRate&&a[4]===0){$('remoteData').value='0';remoteChoice.can=canRate;renderRemoteRate();queueCanRate(canRate,waitExit);}
  return;
 }
 if(a[1]===28){receiveDeviceIdentity(a);return;}
 if(a[1]===5){
  const reportedRate=u32(a,4),caps=a[3],job=pendingCanRate,noteConfig=connected&&!!job&&job.generation===settingsGeneration&&!job.configSeen;
  if(hasConfigPacket&&reportedRate===bridgeBitrate&&caps===capabilities&&window.cleanTxCounters===!!(caps&32)&&window.devicePollingSupported===!!(caps&8)&&!(settingsRequest&&settingsRequest.kind==='remoteRate')){if(noteConfig){job.configSeen=true;advanceCanRate();}return;}
  if(bridgeBitrate&&bridgeBitrate!==reportedRate){resetChannelLoads();clearDeviceRates();}
  bridgeBitrate=reportedRate;capabilities=caps;hasConfigPacket=true;
  window.cleanTxCounters=!!(capabilities&32);renderFailureCount();window.devicePollingSupported=!!(capabilities&8);
  $('bitrateValue').textContent=bridgeBitrate/1000;$('settingsBitrate').textContent=bridgeBitrate/1000+' kbit/s';
  if(!(capabilities&4))$('bleNameResult').textContent='当前 ESP32 固件需更新后才能永久保存蓝牙名称';
  if(!remoteEdited.can){remoteChoice.can=bridgeBitrate;if($('remoteData').value==='0'&&!(settingsRequest&&settingsRequest.kind==='remote'))renderRemoteRate();}
  if(settingsRequest&&settingsRequest.kind==='remoteRate'&&u32(a,16)===settingsRequest.seq)finishSettings(a[2]===0?'已保存到设备 · CAN 波特率已应用（重启后恢复固件默认值）':'已切换为 CAN，但 CAN 波特率修改失败，请检查设备状态');
  watchSettings();if(noteConfig){job.configSeen=true;advanceCanRate();}return;
 }
 if(a[1]!==7||a[3]<1||a[3]>16||a[2]>2)return;let name;try{name=(bleNameDecoder||new TextDecoder('utf-8',{fatal:true})).decode(a.subarray(4,4+a[3]))}catch(e){return}
 if(a[2]!==2&&window.deviceNameReported)window.deviceNameReported(name);
 if(name===currentBleName&&!(settingsRequest&&settingsRequest.kind==='name'))return;
 currentBleName=name;$('bleNameCurrent').textContent='设备当前名称：'+name;if(!nameEdited&&!window.nameSaving)$('bleNameInput').value=name;
 if(settingsRequest&&settingsRequest.kind==='name'){
  if(a[2]===1&&name===settingsRequest.name){nameEdited=false;$('bleNameInput').value=name;finishSettings('已永久保存；断电重启保留，重新扫描时显示新名称')}
  else if(a[2]===2)finishSettings('设备保存失败，请重试或重连确认名称');
 }
}
function deviceConnection(){
 if(settingsRequest)finishSettings('连接变化，设置结果未知；重连后确认');
 resetDeviceIdentity();
 settingsGeneration++;cancelPendingCanRate('连接变化，CAN 波特率未应用；重连后确认');remoteAutoRead=false;remoteChoice={uart:115200,can:0};remoteEdited={uart:false,can:false};$('remoteData').value=window.uartMode?'1':'0';
 hasConfigPacket=false;window.dualMotorBus=false;window.devicePollingSupported=false;bridgeBitrate=0;capabilities=0;currentBleName='';nameEdited=false;$('bleNameInput').value='';$('bleNameCurrent').textContent='连接后读取设备名称';$('bitrateValue').textContent='—';$('settingsBitrate').textContent='等待报告';renderRemoteRate();watchSettings();
 if(connected&&!$('view-settings').hidden)setTimeout(remoteSettingsShown,0);
}
renderRemoteRate();watchSettings();

// Optional type28 control telemetry is shared by Android and both desktop OSes.
let identityTimer=null,identityLastAt=0,hasIdentity=false,lastId0=0,lastId1=0,lastId2=0,lastId3=0,lastId4=0;
function onIdentityTimeout(){
 identityTimer=null;
 if(!hasIdentity)return;
 const remain=4000-(performance.now()-identityLastAt);
 if(remain>20){identityTimer=setTimeout(onIdentityTimeout,remain);return;}
 resetDeviceIdentity('设备身份报告已超时，请重连确认；不使用旧端口信息。');
}
function resetDeviceIdentity(message){
 clearTimeout(identityTimer);identityTimer=null;identityLastAt=0;hasIdentity=false;window.deviceUartWiring='';window.deviceFdSupported=false;window.deviceFdChannels=0;if(window.uartIdentityChanged)uartIdentityChanged();if(window.manualSenderIdentityChanged)manualSenderIdentityChanged();
 $('deviceIdentity').textContent=connected?'等待设备身份报告；旧固件可能不支持':'连接后读取芯片、硬件配置与固件版本';
 $('deviceCompatibility').textContent=message||'身份未知；旧固件仍可使用已报告的 v1 协议功能。';
 $('deviceCanPort').textContent='本地 CAN 端口未知；不按设备名称推断硬件。';
 $('deviceIdentitySummary').textContent='设备身份待报告 · 本地 CAN 端口未知';
 $('deviceRadio').textContent='C5 支持 BLE 与 2.4 / 5 GHz Wi-Fi；实际能力以设备报告为准。';
 $('deviceWiring').textContent='请等待设备身份确认接线；v2 与 v2mini 的 CAN2 / UART 引脚不同。';
}
function receiveDeviceIdentity(a){
 if(!connected||a.length!==20||a[0]!==1||(a[2]!==1&&a[2]!==2)||(a[2]===1&&(a[14]|a[15]|a[16]|a[17]|a[18]|a[19])!==0)||a[2]===2&&(a[14]>1||(a[15]&~3)||a[16]!==0xe8||a[17]!==3||a[18]!==0x88||a[19]!==0x13)||!a[6]||a[6]>a[7]||a[7]>2||(a[12]&~3)||(a[13]&~7))return;
 identityLastAt=performance.now();
 if(!identityTimer)identityTimer=setTimeout(onIdentityTimeout,4000);
 const id0=u32(a,0),id1=u32(a,4),id2=u32(a,8),id3=u32(a,12),id4=u32(a,16);
 if(hasIdentity&&id0===lastId0&&id1===lastId1&&id2===lastId2&&id3===lastId3&&id4===lastId4)return;
 hasIdentity=true;lastId0=id0;lastId1=id1;lastId2=id2;lastId3=id3;lastId4=id4;
 const chip=({1:'ESP32',2:'ESP32-S3',3:'ESP32-C5'})[a[3]]||'未知芯片 '+a[3],hardware=a[4]+'.'+a[5],firmware=a[8]+'.'+a[9]+'.'+a[10];
 if(a[7]===2&&!window.dualMotorBus){window.dualMotorBus=true;if(window.publishDashboard)publishDashboard()}
 const mini=a[3]===3&&a[4]===2&&a[5]===1;
 window.deviceUartWiring=mini?'H1 · TX=GPIO11，RX=GPIO12':a[3]===3?'H1 · TX=GPIO11，RX=GPIO12':a[3]===2?'TX=GPIO43，RX=GPIO44':'';if(window.uartIdentityChanged)uartIdentityChanged();
 const c5=a[3]===3,port='CAN'+a[6]+(c5?(a[6]===1?' · CN6':' · CN5'):'');
 $('deviceIdentity').textContent=chip+(mini?' · v2mini':'')+' · 硬件配置 v'+hardware+' · 固件 '+firmware+' · 协议 v'+a[11];
 $('deviceIdentitySummary').textContent=chip+' · HW '+hardware+' · FW '+firmware+' · '+port;
 const fdChannels=a[2]>=2?(a[15]&3):0,fd=a[2]>=2&&a[14]===1&&fdChannels!==0,channels=a[2]>=2?(a[15]&3):a[7]>=2;
 window.deviceFdSupported=fd;window.deviceFdChannels=fd?fdChannels:0;if(window.manualSenderIdentityChanged)manualSenderIdentityChanged();
 $('deviceCompatibility').textContent=(a[11]!==1?'协议版本不兼容，请核对配套固件。':c5&&a[4]===2&&a[8]===2?'已识别 v2 C5 · v1 通信协议兼容':c5?'C5 的硬件或固件主版本与本客户端不匹配，请核对版本。':a[3]===1||a[3]===2?'旧目标兼容模式 · 请使用对应芯片的固件，不能使用 C5 镜像。':'未知硬件；仅按已报告的 v1 协议能力使用，升级前确认目标.')+' · '+(channels?'双路 CAN':'单路 CAN')+' · '+(fd?'支持 CAN FD':'此硬件不支持 CAN FD');
 const arb=(a[16]|a[17]<<8)*1000,data=(a[18]|a[19]<<8)*1000;
 $('deviceCanPort').textContent='当前本地端口：'+port+' · 板上 '+a[7]+' 路，支持两路同时监控；'+(fd?'CAN FD，仲裁段上限 '+(arb/1000)+' kbit/s，数据段上限 '+(data/1000000)+' Mbit/s':'经典 CAN')+(c5?'；每路可独立配置':'');
 const bands=a[12]===3?'2.4 / 5 GHz':a[12]===1?'2.4 GHz':a[12]===2?'5 GHz':'未报告';
 $('deviceRadio').textContent='Wi-Fi STA：'+bands+' · '+((a[13]&1)?'BLE 低功耗蓝牙':'BLE 未报告')+' · ESP-NOW 固定 2.4 GHz';
 $('deviceWiring').textContent=mini?'v2mini：CAN1 TX GPIO3 / RX GPIO4 → CN6；CAN2 TX GPIO9 / RX GPIO10 → CN5。H1 UART1：TX GPIO11 / RX GPIO12，3.3 V TTL。K1 GPIO0 / K2 GPIO1；GPIO7 CAN2 灯（启动后输出），GPIO5 设置灯。无本地显示或背光。':c5?'CAN1：TX GPIO3 / RX GPIO4 → CN6；CAN2：TX GPIO6 / RX GPIO7 → CN5。H1 UART1：TX GPIO11 / RX GPIO12，3.3 V TTL。本地显示、拨轮与 LED 由设备固件管理。':a[3]===2?'v1 S3：CAN TX GPIO4 / RX GPIO5；UART1 TX GPIO43 / RX GPIO44。按实际板型核对收发器与供电。':a[3]===1?'旧 ESP32 配置：CAN TX GPIO21 / RX GPIO22；无原生 USB / UART1 桥。':'未知硬件，请核对设备文档。';
}
