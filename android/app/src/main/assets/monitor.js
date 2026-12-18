'use strict';
const $=id=>document.getElementById(id);
function consumeChannelBack(){
 if(typeof closeDetailChartFullscreen==='function'&&closeDetailChartFullscreen())return true;
 const devices=$('deviceModal');if(devices&&!devices.hidden&&devices.getClientRects().length){closeDevices();return true}
 const editor=$('watchEditor');if(editor&&!editor.hidden&&editor.getClientRects().length&&typeof closeWatchEditor==='function'){closeWatchEditor();return true}
 return false;
}
window.addEventListener('keydown',event=>{if(event.key==='Escape'&&consumeChannelBack()){event.preventDefault();event.stopImmediatePropagation()}});
let connected=false,connectionPending=false,paused=false,dirty=false,framePaintTimer=0,lastFramePaintAt=-Infinity,lastPaintedRxVersion=0,lastPaintedTxVersion=0,toastTimer,deviceMap=new Map(),lastStatus=0,firmwareDrops=0,appDrops=0;
const frameHistory=new FrameHistory();
Object.defineProperty(window,'frames',{get:()=>frameHistory.snapshot(),set:records=>frameHistory.replace(records)});
let frameFilter='all',displayedFrameHistory=[],frozenFrameHistory=null;
const fdFragments=new Map();
let cleanFailureCount=null;window.cleanTxCounters=false;
let bucketRx=0,bucketTx=0,rxHistory=Array(30).fill(0),txHistory=Array(30).fill(0),graphHead=0,graphScaleMax=4,gotStatus=false;
const native=()=>window.CanAndroid;
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,4500)}
function invoke(name,...args){if(native()&&typeof native()[name]==='function')native()[name](...args);else if(!native())toast('请在安卓 App 中连接设备；此处为界面预览。')}
function connectAction(){if(connected||connectionPending){invoke('disconnect');return} $('deviceModal').hidden=false;scan()}
function scan(){deviceMap.clear();$('deviceList').replaceChildren();$('scanHint').textContent=typeof transportMode!=='undefined'&&transportMode==='usb'?'正在扫描 USB 串口…':typeof transportMode!=='undefined'&&transportMode==='wifi'?'正在寻找局域网中的已配对设备…':'正在扫描附近的 ESP32…';invoke('scan')}
function closeDevices(){$('deviceModal').hidden=true}
function renderChannelTab(name){invalidateVisibleScopeCache();document.querySelectorAll('.tabs .tab').forEach(b=>{const active=b.dataset.tab===name;b.classList.toggle('active',active);if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});document.querySelectorAll('.view').forEach(v=>v.hidden=v.id!=='view-'+name);if(native()&&typeof native().setMonitorVisible==='function')native().setMonitorVisible(name==='live'||name==='uart');if(name==='live'){if(!paused&&!document.hidden&&hasPendingFramePaint())flushFramePaint();}else cancelFramePaint()}
document.querySelector('.tabs').addEventListener('click',event=>{
 const button=event.target.closest('button[data-tab]');
 if(!button)return;
 const page=document.getElementById('view-'+button.dataset.tab);
 if(page&&!page.hidden)page.scrollIntoView({block:'start'});
});
function showTab(name){if(window.uartMode&&(name==='motor'||name==='live'))name='uart';else if(!window.uartMode&&name==='uart')name='motor';if(!['motor','live','settings','app-settings','uart'].includes(name))return;if(window.closeMotorDetail)closeMotorDetail(true,name);renderChannelTab(name);if(name==='settings'&&window.remoteSettingsShown)remoteSettingsShown()}
// Phone: the bottom tab bar stays fixed while the keyboard is open, but Chromium
// scrolls a focused field only into the viewport, so the bar could still cover
// it (Redmi: RX 上限 hidden by ~11 px). After focus and after each resize the
// keyboard causes, scroll the focused field clear of the bar.
function keepFocusedFieldAboveTabs(){
 const field=document.activeElement,bar=document.querySelector('.app > .tabs');
 if(!field||!bar||document.body.classList.contains('desktop-app')||!field.matches('input:not([type=checkbox]):not([type=radio]):not([type=range]),textarea,[contenteditable="true"]')||field.closest('.modal,.select-sheet'))return;
 const barRect=bar.getBoundingClientRect();if(!barRect.height||getComputedStyle(bar).position!=='fixed')return;
 const overlap=field.getBoundingClientRect().bottom+8-barRect.top;
 if(overlap>0)window.scrollBy(0,Math.ceil(overlap));
}
let focusedFieldTimer=0;
function scheduleFocusedFieldCheck(){clearTimeout(focusedFieldTimer);focusedFieldTimer=setTimeout(keepFocusedFieldAboveTabs,120)}
document.addEventListener('focusin',scheduleFocusedFieldCheck);
window.addEventListener('resize',scheduleFocusedFieldCheck);
if(window.visualViewport)visualViewport.addEventListener('resize',scheduleFocusedFieldCheck);
function setConnection(d){
 connected=d.value==='ready';connectionPending=d.value==='connecting';$('connectionMessage').textContent=d.message||'';$('badgeText').textContent=connected?'已连接':connectionPending?'连接中':d.value==='scanning'?'扫描中':'未连接';$('connectionBadge').classList.toggle('online',connected);$('connectButton').textContent=connected?'断开连接':connectionPending?'取消连接':'连接设备';$('connectButton').disabled=false;updateFrameViewState();$('deviceName').textContent=connected?d.name:'连接 CAN 设备';if(connected)keepI18n($('deviceName'),rawI18n(d.name));
 resetMonitorMetrics();gotStatus=false;lastStatus=Date.now();rxHistory.fill(0);txHistory.fill(0);graphHead=0;graphScaleMax=4;bucketRx=bucketTx=0;
 if(window.deviceConnection)deviceConnection();if(window.resetWatchedFeedback)resetWatchedFeedback();if(window.androidManualConnectionChanged)androidManualConnectionChanged();if(window.motorControlConnectionChanged)motorControlConnectionChanged();
 if(connected)closeDevices();else $('busStatus').textContent='未连接';if(d.value==='idle')$('scanHint').textContent=d.message||'';
}
function u32(a,o){return (a[o]|a[o+1]<<8|a[o+2]<<16|a[o+3]<<24)>>>0}
function put32(a,o,n){for(let i=0;i<4;i++)a[o+i]=(n>>>(8*i))&255}
function hexOf(a){return Array.from(a,x=>x.toString(16).padStart(2,'0')).join('')}
const HEX_BYTES=Array.from({length:256},(_,i)=>i.toString(16).toUpperCase().padStart(2,'0'));
const DEC2=Array.from({length:60},(_,i)=>i<10?'0'+i:String(i));
const EMPTY_FRAME_DATA=Object.freeze([]);
const packetNibbles=new Int8Array(128).fill(-1);
for(let i=0;i<16;i++){packetNibbles['0123456789abcdef'.charCodeAt(i)]=i;packetNibbles['0123456789ABCDEF'.charCodeAt(i)]=i;}
const rxPacketScratch=new Uint8Array(20);
function parsePacketInto(hex,out){
 if(typeof hex!=='string'||hex.length!==40)return false;
 for(let i=0;i<20;i++){const hi=packetNibbles[hex.charCodeAt(i*2)],lo=packetNibbles[hex.charCodeAt(i*2+1)];if(hi===undefined||lo===undefined||hi<0||lo<0)return false;out[i]=(hi<<4)|lo;}
 return out[0]===1;
}
function parsePacket(hex){
 const a=new Uint8Array(20);
 return parsePacketInto(hex,a)?a:null;
}
let lastDropFw=-1,lastDropApp=-1;
function renderDropCounts(){
 if(firmwareDrops===lastDropFw&&appDrops===lastDropApp){updateHistoryNote();return;}
 lastDropFw=firmwareDrops;lastDropApp=appDrops;
 const status=$('dropStatus');
 setFrameText(status,'设备 '+firmwareDrops+' · App '+appDrops);
 // Keep the compact counter readable on a phone, but expose the scope of each
 // counter to touch users and screen readers. The device value is the ESP32
 // lifetime total (CAN/bridge/dual forwarding); the App value is this process'
 // bounded delivery queue total. Neither number is a CAN bus error count.
 const label='设备累计丢弃 '+firmwareDrops+'；App 本次运行丢弃 '+appDrops+'；不含 CAN 错误计数';
 status.title=label;status.setAttribute('aria-label',label);
 status.dataset.state=(firmwareDrops||appDrops)?'congested':'clear';
 updateHistoryNote()
}
// Device status and App queue totals arrive on independent clocks. Average
// each delta over its own observed interval; never carry it across a session.
const BUS_STATUS_LABELS=['正常 · Error active','错误警告 · Error warning','错误被动 · Error passive','总线离线 · 正在恢复'];
function isValidBitrate(b){return b===125000||b===250000||b===500000||b===1000000;}
const dropWindows={device:{},app:{}};
let dropWindowStart=-Infinity,dropRatesEl=null,lastDropRatesActive=false,lastDropDevRate=-2,lastDropDevTenths=-2,lastDropAppRate=-2,lastDropAppTenths=-2;
function resetDropWindows(){
 dropWindowStart=performance.now();
 dropWindows.device={};dropWindows.app={};renderDropRates(dropWindowStart);
}
function sampleDropCount(sample,count,age){
 if(!connected||monitorMode!==0||window.uartMode||!Number.isSafeInteger(count)||count<0)return;
 const now=performance.now(),time=now-age;
 if(!Number.isFinite(time)||age<0||age>3000||time<dropWindowStart||time<=sample.lastTime)return;
 const elapsed=time-sample.start;
 if(sample.start===undefined||elapsed>3000||count<sample.lastCount){
  sample.rate=null;sample.start=time;sample.count=count;
 }else if(elapsed>=750){
  sample.rate=(count-sample.count)*1000/elapsed;sample.seconds=elapsed/1000;
  sample.end=time;sample.start=time;sample.count=count;
 }
 sample.lastTime=time;sample.lastCount=count;
}
function formatDropRateLabel(sample,now){
 if(sample.rate==null||now-sample.end>3000)return '—';
 return (sample.rate===0?'0':formatRate(sample.rate))+' 条/秒（'+sample.seconds.toFixed(1)+' 秒）';
}
function renderDropRates(now){
 const dev=dropWindows.device,app=dropWindows.app;
 const devFresh=dev.rate!=null&&now-dev.end<=3000,appFresh=app.rate!=null&&now-app.end<=3000;
 const devRate=devFresh?dev.rate:-1,devTenths=devFresh?Math.round(dev.seconds*10):-1;
 const appRate=appFresh?app.rate:-1,appTenths=appFresh?Math.round(app.seconds*10):-1;
 if(devRate===lastDropDevRate&&devTenths===lastDropDevTenths&&appRate===lastDropAppRate&&appTenths===lastDropAppTenths)return;
 lastDropDevRate=devRate;lastDropDevTenths=devTenths;lastDropAppRate=appRate;lastDropAppTenths=appTenths;
 const active=(devFresh&&devRate>0)||(appFresh&&appRate>0);
 const node=dropRatesEl||(dropRatesEl=$('dropRates'));
 setFrameText(node,'近期监控丢弃 · 设备 '+formatDropRateLabel(dev,now)+' · App '+formatDropRateLabel(app,now));
 if(active!==lastDropRatesActive){node.classList.toggle('red',active);lastDropRatesActive=active;}
}
function updateAppDrops(value,age){
 if(!Number.isSafeInteger(value)||value<0)return;
 sampleDropCount(dropWindows.app,value,age);
 if(value!==appDrops){appDrops=value;renderDropCounts()}
}
let inPacketBatch=false;
function deferHeavyMetricPaint(){
 return inPacketBatch&&!paused&&!document.hidden&&lastPaintDeltaFrames>=250&&!!(viewLiveEl&&!viewLiveEl.hidden);
}
function nativePacket(item,deliveryAge,batchNow){if(item&&item.uart!==undefined&&window.uartBatch)uartBatch(item);else if(typeof item==='string')processPacket(item,deliveryAge,undefined,batchNow);else if(item)processPacket(item.hex,(item.age||0)+deliveryAge,item.txChannel,batchNow)}
function processPacket(hex,age=0,txChannel,batchNow){
 if(!parsePacketInto(hex,rxPacketScratch))return;
 const a=rxPacketScratch,kind=a[1];
 if((kind===19||kind===20||kind===21)&&window.uartPacket&&uartPacket(a))return;
 if((kind===5||kind===7||kind===22||kind===25||kind===28)&&window.devicePacket)devicePacket(a);
 if((kind===1||kind===2)&&window.watchedPacket)watchedPacket(a,age);
 if(kind===1&&typeof portDetail==='function'&&portDetail()){
  if(connected&&detailReady)appendDetailSample(detailMotor,a,age,true);
  return;
 }
 if(kind===4){const now=batchNow||Date.now();gotStatus=true;lastStatus=now-(age>0?age:0);cleanFailureCount=u32(a,12);renderFailureCount();firmwareDrops=u32(a,16);sampleDropCount(dropWindows.device,firmwareDrops,age);setFrameText(busStatusEl||(busStatusEl=$('busStatus')),BUS_STATUS_LABELS[a[2]]||'未知状态');renderDropCounts();return}
 if(kind===0x22){receiveChannelLoad(a,age);return}
 if(kind===14){receiveDeviceRates(a,age);return}
 if(kind===3&&((a[2]&0xfc)===0x80||(a[2]&0xfc)===0xa0))return; // pure arbitration is diagnostic only
 // Bits 6+7: queued before a motor stop or UART switch and dropped by the
 // device without reaching the bus. Not a TX attempt, so not a failure event.
 if(kind===3&&(a[2]&0xfc)===0xc0)return;
 if(kind===0x1d){
  const now=batchNow||Date.now(),receivedAt=now-(age>0?age:0);
  if(fdFragments.size>=64){
   for(const [k,v] of fdFragments){if(now-v.receivedAt>5000||fdFragments.size>=64)fdFragments.delete(k);if(fdFragments.size<48)break;}
  }
  const seq=u32(a,16),id=u32(a,4),flags=a[2],key=seq+':'+id+':'+a[11]+':'+(flags&0x7f);
  let entry=fdFragments.get(key);
  if(!entry){entry={parts:new Array(a[9]),received:0,count:a[9],length:a[10],flags,id,dlc:a[3],channel:a[11],receivedAt};fdFragments.set(key,entry);}
  const idx=a[8];
  if(!entry.parts[idx])entry.received++;
  entry.parts[idx]=[a[12],a[13],a[14],a[15]];
  if(entry.received<entry.count)return;
  fdFragments.delete(key);
  const dataLen=entry.length;
  let data;
  if(!dataLen){data=EMPTY_FRAME_DATA;}
  else{
   data=new Array(dataLen);let out=0;
   for(let p=0;p<entry.parts.length&&out<dataLen;p++){const chunk=entry.parts[p];if(!chunk)continue;for(let c=0;c<4&&out<dataLen;c++)data[out++]=chunk[c];}
  }
  const tx=(flags&0x80)!==0,failed=(flags&0x40)!==0;
  const frame={kind:failed?3:tx?2:1,id:entry.id,flags:entry.flags,ext:!!(entry.flags&1),rtr:!!(entry.flags&2),fd:true,brs:!!(entry.flags&8),esi:!!(entry.flags&16),channel:entry.channel,dlc:entry.dlc,data,receivedAt:entry.receivedAt,seq,order:0};
  if(frame.kind===1)bucketRx++;else bucketTx++;
  frameHistory.pushOwned(frame);dirty=true;scheduleFramePaint();return;
 }
 if((kind!==1&&kind!==2&&kind!==3)||a[3]>8)return;
 if(kind===1)bucketRx++;else if(kind===2)bucketTx++;
 // Bit 5 selects CAN2 on classic frames but also encodes stuffing on a TX failure.
 const flags=a[2],dlc=a[3],wireChannel=1+((flags>>5)&1);
 let channel=txChannel??wireChannel;
 if(kind===3&&txChannel===undefined&&wireChannel===2)channel=null;
 const len=(flags&2)?0:dlc,receivedAt=(batchNow||Date.now())-(age>0?age:0),id=u32(a,4),seq=u32(a,16);
 const direct=frameHistory.claimReusable(kind);
 const target=(direct&&!direct.fd)?direct:frameHistory.popPooled();
 if(target){
  target.kind=kind;target.id=id;target.flags=flags;target.ext=!!(flags&1);target.rtr=!!(flags&2);
  target.channel=channel;target.dlc=dlc;target.receivedAt=receivedAt;target.seq=seq;
  if(!len){target.data=EMPTY_FRAME_DATA;}
  else{
   let data=target.data;
   if(!data||data===EMPTY_FRAME_DATA||data.length!==len)data=target.data=new Array(len);
   for(let i=0;i<len;i++)data[i]=a[8+i];
  }
  if(target===direct)frameHistory.commitReused(target);
  else frameHistory.pushOwned(target);
 }else{
  let data;
  if(!len){data=EMPTY_FRAME_DATA;}
  else{data=new Array(len);for(let i=0;i<len;i++)data[i]=a[8+i];}
  frameHistory.pushOwned({kind,id,flags,ext:!!(flags&1),rtr:!!(flags&2),fd:false,channel,dlc,data,receivedAt,seq,order:0});
 }
 dirty=true;scheduleFramePaint();
}
window.onNative=function(type,d){
 if(type==='packets'){
  const now=Date.now(),deliveryAge=d&&Number.isFinite(d.sentAt)?Math.max(0,now-d.sentAt):0;
  updateAppDrops(d.dropped,deliveryAge);
  const items=d.items;
  if(items){
   inPacketBatch=true;
   try{for(let i=0,n=items.length;i<n;i++)nativePacket(items[i],deliveryAge,now);}
   finally{inPacketBatch=false;}
  }
  return;
 }
 const now=Date.now(),deliveryAge=d&&Number.isFinite(d.sentAt)?Math.max(0,now-d.sentAt):0;if(d&&Number.isFinite(d.age))d={...d,age:d.age+deliveryAge};
 if(window.networkEvent)networkEvent(type,d);if(window.uartEvent)uartEvent(type,d);
 if(type==='busLoad'||type==='busRates'){processPacket(d.hex,d.age||0,undefined,now)}else if(type==='busLoadReset'){resetDropWindows();resetChannelLoads();clearDeviceRates()}else if(type==='motorRates'){if(window.motorDetailRates)motorDetailRates(d)}else if(type==='motorSample'){if(window.motorDetailSample)motorDetailSample(d)}else if(type==='detailSupport'){if(window.motorDetailSupport)motorDetailSupport(d)}else if(type==='telemetryMode'){monitorMode=Number(d.mode);resetDropWindows();resetChannelLoads();clearDeviceRates();if(window.motorDetailMode)motorDetailMode(d);if(window.motorTelemetryMode)motorTelemetryMode(d)}else if(type==='onlineSummary'){if(window.motorOnlineSummary)motorOnlineSummary(d)}else if(type==='motorTemperatures'){if(window.motorTemperatures)motorTemperatures(d)}else if(type==='queryState'){if(window.motorQueryState)motorQueryState(d)}else if(type==='state')setConnection(d);else if(type==='deviceInfo'){$('deviceName').textContent=d.name;keepI18n($('deviceName'),rawI18n(d.name))}
 else if(type==='theme'){if(window.applyAppTheme)applyAppTheme(typeof d==='string'?d:d&&d.mode);}
 else if(type==='error'){toast(d.message);if(window.deviceWriteFailed)deviceWriteFailed(d.message);if(window.androidManualError)androidManualError(d)}
 else if(type==='scanStart'){deviceMap.clear();$('deviceList').replaceChildren()}
 else if(type==='device'){deviceMap.set(d.address,d);renderDevices()}
 else if(type==='motorSamples'){updateAppDrops(d.dropped,deliveryAge);const packets=d.packets;if(packets){for(let i=0,n=packets.length;i<n;i++)nativePacket(packets[i],deliveryAge,now);}if(window.motorDetailSamples)motorDetailSamples(d,deliveryAge);else{const items=d.items;if(items&&window.motorDetailSample){for(let i=0,n=items.length;i<n;i++){const item=items[i];motorDetailSample({key:d.key,hex:item.hex,age:(item.age||0)+deliveryAge});}}}}
 else if(type==='writePending'){if(window.androidManualWritePending)androidManualWritePending(d)}
 else if(type==='writeDone'){
  const manualDone=!!(d&&((d.token!==undefined&&d.token!==null&&Number.isFinite(Number(d.token))&&(Number(d.token)>>>0)!==0)||(typeof d.code==='string'&&d.code.startsWith('CAN_'))));
  if(manualDone){if(window.androidManualWriteDone)androidManualWriteDone(d)}
  else if(!d.success&&window.deviceWriteFailed)deviceWriteFailed('设备未接受设置，请重试');
 }
};
function renderDevices(){const root=$('deviceList');root.replaceChildren();for(const d of deviceMap.values()){const button=document.createElement('button');button.className='device';const text=document.createElement('div'),name=document.createElement('strong'),addr=document.createElement('small'),signal=document.createElement('span');name.textContent=d.name;keepI18n(name,rawI18n(d.name));addr.textContent=d.address;text.append(name,addr);signal.className='chip';signal.textContent=d.transport==='usb'?'USB':d.transport==='wifi'?'Wi-Fi':d.rssi+' dBm';button.append(text,signal);button.onclick=()=>{setMarkedText($('scanHint'),'正在连接 '+rawI18n(d.name)+'…');invoke('connect',d.address)};root.append(button)}}
function selectFrameFilter(value){
 if(!['all','rx','tx','fail'].includes(value))return;
 frameFilter=value;renderFrames();
}
const FRAME_VIEW_TITLES={all:'数据流',rx:'接收 RX 数据流',tx:'成功 TX 数据流',fail:'失败原因'};
let frameFilterButtons=null,lastViewFilter=null,lastViewPaused=null,lastViewConnected=null;
function updateFrameViewState(){
 if(frameFilter===lastViewFilter&&paused===lastViewPaused&&connected===lastViewConnected)return;
 if(!frameFilterButtons)frameFilterButtons=Array.from(document.querySelectorAll('[data-frame-filter]'));
 if(frameFilter!==lastViewFilter){
  setFrameText($('frameViewTitle'),FRAME_VIEW_TITLES[frameFilter]);
  $('failureNote').hidden=frameFilter!=='fail';
  for(let i=0;i<frameFilterButtons.length;i++){
   const button=frameFilterButtons[i];
   button.setAttribute('aria-pressed',button.dataset.frameFilter===frameFilter?'true':'false');
  }
 }
 if(paused!==lastViewPaused||connected!==lastViewConnected){
  setFrameText($('streamState'),paused?'列表已暂停 · 统计继续':connected?'实时更新':'等待连接');
 }
 lastViewFilter=frameFilter;lastViewPaused=paused;lastViewConnected=connected;
}
function failureReasons(frame){
 if(frame.kind!==3)return [];
 const bits=frame.flags||0,reasons=[];
 for(const [bit,label] of [[4,'未收到应答（ACK）'],[8,'位错误'],[16,'格式错误'],[32,'位填充错误'],[64,'驱动拒绝发送']]){
  if(!(bits&bit))continue;
  if(bit===32&&!frame.fd&&frame.channel===2){
   if((bits&0x7c)===32)reasons.push('固件未区分 CAN2 通道标志与位填充错误');
  }else if(bit===32&&frame.channel===null)reasons.push('CAN2 通道标志或位填充错误');
  else reasons.push(label);
 }
 return reasons.length?reasons:['设备未提供具体原因'];
}
// Reuse row, text and byte nodes; avoid Blink DOM string reads and Text node
// churn on unchanged fields in long-running Qt WebEngine views.
// User data (device, motor and Wi-Fi names) stays as written in English mode: build the line with
// rawI18n() around each inserted value and register it with keepI18n(); the fixed words still translate.
function rawI18n(value){return window.canI18n?window.canI18n.raw(value):String(value==null?'':value)}
function plainI18n(marked){return String(marked).replace(/[\u2068\u2069]/g,'')}
function keepI18n(node,marked){if(window.canI18n&&node)window.canI18n.keep(node,marked)}
function keepAttrI18n(node,name,marked){if(window.canI18n&&node)window.canI18n.keepAttr(node,name,marked);else if(node)node.setAttribute(name,plainI18n(marked))}
function setMarkedText(node,marked){node.textContent=plainI18n(marked);keepI18n(node,marked)}
// A node's source text with its kept values marked, for building a longer line from it.
function markedText(node){return window.canI18n?window.canI18n.marked(node):node.textContent}
// The node's text as the page wrote it, whatever the interface language.
function sourceText(node){return window.canI18n?window.canI18n.source(node):node.textContent}
function setFrameText(node,text){
 const str=String(text);
 const cached=node._ftNode;
 if(cached&&cached===node.firstChild&&cached.nextSibling===null){
  if(node._ftVal===str)return;
  cached.data=str;node._ftVal=str;return;
 }
 const first=node.firstChild;
 if(first&&first.nodeType===3&&first.nextSibling===null){
  if(first.data!==str)first.data=str;
  node._ftNode=first;node._ftVal=str;return;
 }
 const textNode=document.createTextNode(str);
 if(first)node.replaceChildren(textNode);else node.appendChild(textNode);
 node._ftNode=textNode;node._ftVal=str;
}
function setFrameClass(node,value){
 if(node._fcVal===value)return;
 if(node.className!==value)node.className=value;
 node._fcVal=value;
}
const canIdCache=new Map(),classicInfoCache=new Map(),fdInfoCache=new Map();
function formatCanId(id,ext){
 const key=ext?-1-id:id;
 let text=canIdCache.get(key);
 if(text===undefined){
  text='0x'+id.toString(16).toUpperCase().padStart(ext?8:3,'0');
  if(canIdCache.size>=256)canIdCache.clear();
  canIdCache.set(key,text);
 }
 return text;
}
function formatFrameInfo(frame){
 const ch=frame.channel===null?0:(frame.channel||1);
 if(!frame.fd){
  const dlc=frame.dlc||0,key=(ch<<10)|(frame.ext?512:0)|(frame.rtr?256:0)|(dlc&255);
  let text=classicInfoCache.get(key);
  if(text===undefined){
   text=(ch===0?'通道未知':'CH'+ch)+' · '+(frame.ext?'EXT':'STD')+' · '+(frame.rtr?'RTR · ':'')+dlc+'B';
   classicInfoCache.set(key,text);
  }
  return text;
 }
 const len=frame.data?frame.data.length:0;
 const key=(ch<<11)|(frame.ext?1024:0)|(frame.brs?512:0)|(frame.esi?256:0)|(frame.rtr?128:0)|(len&127);
 let text=fdInfoCache.get(key);
 if(text===undefined){
  text=(ch===0?'通道未知':'CH'+ch)+' · '+(frame.ext?'EXT':'STD')+' · FD'+(frame.brs?' BRS':'')+(frame.esi?' ESI':'')+' · '+(frame.rtr?'RTR · ':'')+len+' B';
  if(fdInfoCache.size>=128)fdInfoCache.clear();
  fdInfoCache.set(key,text);
 }
 return text;
}
function onRowContentVisibilityChange(event){
 if(event&&event.skipped)return;
 invalidateVisibleScopeCache();
 if(!hasDeferredFrameRows||paused||document.hidden)return;
 const live=viewLiveEl||(viewLiveEl=$('view-live'));
 if(!live||live.hidden)return;
 const row=event&&event.currentTarget;
 if(row&&framesEl&&row.parentNode===framesEl){
  const idx=row._rowIndex;
  if(idx>=0&&idx<displayedFrameHistory.length&&frameRows[idx]===row){
   updateFrameRow(row,displayedFrameHistory[idx],frameFilter==='fail');
  }
 }
 scheduleScrollSettle();
}
function createFrameRow(){
 const row=document.createElement('article');
 row.innerHTML='<h4 class="failure-reason" hidden></h4><div class="frame-top"><div class="frame-meta"><span class="direction"></span><span class="can-id"></span><span class="frame-info"></span></div><span class="time"></span></div><div class="bytes"></div><details class="failure-data" hidden><summary>查看原始数据</summary></details>';
 row.parts={reason:row.querySelector('h4'),direction:row.querySelector('.direction'),id:row.querySelector('.can-id'),info:row.querySelector('.frame-info'),time:row.querySelector('.time'),bytes:row.querySelector('.bytes'),raw:row.querySelector('details'),byteNodes:[],inRaw:false,reasonHidden:true,rawHidden:true};
 row._raw=false;row._rowIndex=-1;row._frameOrder=-1;
 row.addEventListener('contentvisibilityautostatechange',onRowContentVisibilityChange);
 return row;
}
function updateFrameRow(row,frame,raw=false){
 if(row.frame===frame&&row._frameOrder===frame.order&&row._raw===raw)return false;
 const p=row.parts,isFail=frame.kind===3;
 const prevReasonHidden=p.reasonHidden,prevRawHidden=p.rawHidden,prevNodesLen=p.byteNodes.length;
 setFrameClass(row,isFail?'frame failure-frame':'frame');
 const reasonHidden=!isFail;
 if(p.reasonHidden!==reasonHidden){p.reason.hidden=reasonHidden;p.reasonHidden=reasonHidden;}
 if(isFail)setFrameText(p.reason,failureReasons(frame).join(' · '));
 setFrameClass(p.direction,frame.kind===2?'direction tx':isFail?'direction fail':'direction');
 setFrameText(p.direction,frame.kind===1?'↙ RX':frame.kind===2?'↗ TX':'! FAIL');
 setFrameText(p.id,formatCanId(frame.id,frame.ext));
 setFrameText(p.info,formatFrameInfo(frame));
 setFrameText(p.time,frame.time||(frame.receivedAt?frameTimeFormatter.format(frame.receivedAt):''));
 const rawHidden=!raw;
 if(p.rawHidden!==rawHidden){p.raw.hidden=rawHidden;p.rawHidden=rawHidden;}
 if(raw!==p.inRaw){
  if(raw)p.raw.append(p.bytes);
  else row.insertBefore(p.bytes,p.raw);
  p.inRaw=raw;
 }
 if(!p.rawHidden&&(row.frame!==frame||row._frameOrder!==frame.order)&&p.raw.open)p.raw.open=false;
 row.frame=frame;row._frameOrder=frame.order;row._raw=raw;
 const data=frame.data||EMPTY_FRAME_DATA,dataLen=data.length,size=dataLen||1;
 const nodes=p.byteNodes;
 if(nodes.length!==p.bytes.childElementCount){
  nodes.length=0;
  for(let c=p.bytes.firstElementChild;c;c=c.nextElementSibling)nodes.push(c);
 }
 while(nodes.length>size)nodes.pop().remove();
 if(dataLen){
  for(let i=0;i<dataLen;i++){
   let byte=nodes[i];
   if(!byte){byte=document.createElement('span');p.bytes.appendChild(byte);nodes.push(byte);}
   setFrameClass(byte,'byte');
   setFrameText(byte,HEX_BYTES[data[i]&255]);
  }
 }else{
  let byte=nodes[0];
  if(!byte){byte=document.createElement('span');p.bytes.appendChild(byte);nodes.push(byte);}
  setFrameClass(byte,'mini');
  setFrameText(byte,frame.rtr?'远程请求 · 无数据字段':'零长度数据帧');
 }
 return prevReasonHidden!==reasonHidden||prevRawHidden!==rawHidden||prevNodesLen!==size;
}
let frameTimeSecond=null,frameTimeText='';
const frameTimeDate=new Date(0);
const frameTimeFormatter={format(ms){const second=Math.floor(ms/1000);if(second!==frameTimeSecond){frameTimeDate.setTime(ms);frameTimeSecond=second;frameTimeText=DEC2[frameTimeDate.getHours()]+':'+DEC2[frameTimeDate.getMinutes()]+':'+DEC2[frameTimeDate.getSeconds()];}return frameTimeText}};
const frameRows=[],filteredVisible=[];
let lastFrameCount=-1,frozenLimitsKey='',hasDeferredFrameRows=false,scrollHydrateTimer=0,scrollSettleTimer=0,scrollSettleState='',lastScrollHydrateAt=-Infinity,lastPaintDeltaFrames=0;
let lastScopeTotal=-1,lastScopeRaw=false,lastScopeStart=0,lastScopeEnd=0,lastScopeWinH=0,lastScopeWinY=0;
function invalidateVisibleScopeCache(){lastScopeTotal=-1;}
let framesEl=null,frameCountEl=null,filterEl=null,frameChannelEl=null,viewLiveEl=null;
function visibleFrameRange(root,total,overscan=1){
 if(!total)return [0,0];
 const rootRect=root.getBoundingClientRect();
 if(!rootRect.height&&!rootRect.width)return [0,total];
 const vh=window.innerHeight||(document.documentElement&&document.documentElement.clientHeight)||0;
 const clipTop=Math.max(rootRect.top,0);
 const clipBottom=Math.min(rootRect.bottom,vh);
 if(clipBottom<=clipTop)return [0,Math.min(total,1)];
 // At scroll top (steady live streaming), scan only visible rows from 0 so
 // offscreen content-visibility:auto rows are not probed via layout queries.
 const firstRow=frameRows[0];
 if(firstRow&&firstRow.getBoundingClientRect().bottom>clipTop){
  let visEnd=1;
  while(visEnd<total){
   const row=frameRows[visEnd];
   if(!row||row.getBoundingClientRect().top>=clipBottom)break;
   visEnd++;
  }
  return [0,Math.min(total,visEnd+overscan)];
 }
 let lo=0,hi=total;
 while(lo<hi){
  const mid=(lo+hi)>>1;
  const row=frameRows[mid];
  if(row&&row.getBoundingClientRect().bottom<=clipTop)lo=mid+1;
  else hi=mid;
 }
 const visStart=lo;
 lo=visStart;hi=total;
 while(lo<hi){
  const mid=(lo+hi)>>1;
  const row=frameRows[mid];
  if(row&&row.getBoundingClientRect().top<clipBottom)lo=mid+1;
  else hi=mid;
 }
 const visEnd=lo;
 if(visEnd<=visStart)return [0,Math.min(total,1)];
 return [Math.max(0,visStart-overscan),Math.min(total,visEnd+overscan)];
}
function hydrateVisibleRange(root,source,total,raw,overscan=1){
 const winH=window.innerHeight||(document.documentElement&&document.documentElement.clientHeight)||0;
 const winY=window.scrollY||0;
 let start,end,usedCache=false;
 if(overscan===0&&!paused&&lastScopeTotal===total&&lastScopeRaw===raw&&root.scrollTop===0&&winH===lastScopeWinH&&winY===lastScopeWinY&&lastScopeEnd>0){
  start=lastScopeStart;end=lastScopeEnd;usedCache=true;
 }else{
  [start,end]=visibleFrameRange(root,total,overscan);
 }
 let heightChanged=false;
 if(start>0&&updateFrameRow(frameRows[0],source[0],raw))heightChanged=true;
 for(let i=start;i<end;i++){
  if(updateFrameRow(frameRows[i],source[i],raw))heightChanged=true;
 }
 if(heightChanged){
  invalidateVisibleScopeCache();
  const [start2,end2]=visibleFrameRange(root,total,overscan);
  for(let i=start2;i<end2;i++){
   if(i<start||i>=end)updateFrameRow(frameRows[i],source[i],raw);
  }
  start=Math.min(start,start2);end=Math.max(end,end2);
 }else if(!usedCache&&overscan===0&&!paused&&root.scrollTop===0){
  lastScopeTotal=total;lastScopeRaw=raw;lastScopeStart=start;lastScopeEnd=end;lastScopeWinH=winH;lastScopeWinY=winY;
 }
 return [start,end];
}
function renderFrames(viewportOnly=false){
 updateFrameViewState();
 if(!framesEl){framesEl=$('frames');frameCountEl=$('frameCount');filterEl=$('filter');frameChannelEl=$('frameChannel');viewLiveEl=$('view-live');}
 let advancedDisplay=false;
 // FrameHistory creates a new snapshot when its rings advance. Keep the last
 // displayed snapshot for Pause without copying the full history each paint.
 if(!paused){
  cancelFramePaint();
  const nextRxV=frameHistory.rx.version,nextTxV=frameHistory.tx.version;
  lastPaintDeltaFrames=Math.max(0,nextRxV-lastPaintedRxVersion)+Math.max(0,nextTxV-lastPaintedTxVersion);
  const prevDisplayed=displayedFrameHistory;
  displayedFrameHistory=frameHistory.displaySnapshot();
  advancedDisplay=displayedFrameHistory!==prevDisplayed;
  dirty=false;lastPaintedRxVersion=nextRxV;lastPaintedTxVersion=nextTxV;lastFramePaintAt=performance.now();
 }
 else if(frozenFrameHistory!==null){const limitsKey=rxSaveLimit+':'+txSaveLimit;if(frozenLimitsKey!==limitsKey){frozenFrameHistory=boundedFrameHistory(frozenFrameHistory);frozenLimitsKey=limitsKey;}}
 const history=paused?(frozenFrameHistory||EMPTY_FRAME_DATA):displayedFrameHistory;
 const rawFilter=filterEl.value;
 const query=rawFilter?rawFilter.trim().replace(/^0x/i,'').toUpperCase():'';
 const kind=frameFilter==='rx'?1:frameFilter==='tx'?2:frameFilter==='fail'?3:0;
 const channel=Number(frameChannelEl.value);
 let count=history.length,visibleSource=history,visibleCount=count<80?count:80;
 if(kind||query||channel){
  count=0;filteredVisible.length=0;
  for(let i=0,n=history.length;i<n;i++){
   const frame=history[i];
   if((!channel||(frame.channel===undefined?1:frame.channel)===channel)&&(!kind||frame.kind===kind)&&(!query||frame.id.toString(16).toUpperCase().includes(query))){
    count++;
    if(filteredVisible.length<80)filteredVisible.push(frame);
   }
  }
  visibleSource=filteredVisible;visibleCount=filteredVisible.length;
 }
 if(count!==lastFrameCount){setFrameText(frameCountEl,count+' 条');lastFrameCount=count;}
 const root=framesEl;
 if(!count){
  hasDeferredFrameRows=false;
  for(let i=0;i<frameRows.length;i++)frameRows[i].frame=null;
  const first=root.firstElementChild;
  const empty=first&&first.classList.contains('empty')?first:document.createElement('div');
  const message=channel?'当前筛选条件下没有 CAN'+channel+' 报文。':query?'没有匹配此 CAN ID 的'+(frameFilter==='fail'?'失败事件。':'报文。'):frameFilter==='fail'?'暂无保留的失败事件。设备累计次数可能与此列表不同。':paused?'暂停快照中暂无'+(frameFilter==='rx'?'RX':frameFilter==='tx'?'成功 TX':'CAN')+'报文。':!connected?'连接 ESP32 后，CAN 帧会显示在这里。':frameFilter==='rx'?'等待接收 RX 报文…':frameFilter==='tx'?'等待成功发送的 TX 报文…':'等待 CAN 数据；请检查对端是否正在发送。';
  setFrameText(empty,message);
  if(empty!==first){empty.className='empty';root.replaceChildren(empty);}
  filteredVisible.length=0;
  if(advancedDisplay)frameHistory.releasePreviousDisplay();
  return;
 }
 const firstChild=root.firstElementChild;
 if(firstChild&&firstChild!==frameRows[0]&&!firstChild.classList.contains('frame'))root.replaceChildren();
 while(root.childElementCount>visibleCount){
  const removed=root.lastElementChild;
  removed.frame=null;
  removed.remove();
 }
 for(let i=visibleCount;i<frameRows.length;i++)frameRows[i].frame=null;
 const raw=frameFilter==='fail';
 const canScope=!!viewportOnly&&!paused&&!kind&&!query&&!channel&&visibleCount>16&&firstChild===frameRows[0]&&root.childElementCount===visibleCount;
 if(canScope){
  const [start,end]=hydrateVisibleRange(root,visibleSource,visibleCount,raw,0);
  hasDeferredFrameRows=start>0||end<visibleCount;
 }else{
  invalidateVisibleScopeCache();
  const domChildren=root.children;
  for(let i=0;i<visibleCount;i++){
   const row=frameRows[i]||(frameRows[i]=createFrameRow());
   row._rowIndex=i;
   updateFrameRow(row,visibleSource[i],raw);
   if(domChildren[i]!==row)root.appendChild(row);
  }
  hasDeferredFrameRows=false;
 }
 filteredVisible.length=0;
 if(advancedDisplay)frameHistory.releasePreviousDisplay();
}
function settleScrollHydration(attempt){
 scrollSettleTimer=0;
 if(!hasDeferredFrameRows||paused||document.hidden)return;
 const live=viewLiveEl||(viewLiveEl=$('view-live'));
 if(!live||live.hidden)return;
 const root=framesEl||(framesEl=$('frames'));
 if(!root||root.firstElementChild!==frameRows[0])return;
 const total=Math.min(80,displayedFrameHistory.length,root.childElementCount);
 if(!total)return;
 const [start,end]=hydrateVisibleRange(root,displayedFrameHistory,total,frameFilter==='fail');
 const state=root.scrollTop+'|'+root.scrollHeight+'|'+start+'|'+end;
 if(state!==scrollSettleState&&attempt<4){
  scrollSettleState=state;
  scrollSettleTimer=setTimeout(()=>settleScrollHydration(attempt+1),45);
 }
}
function scheduleScrollSettle(){
 if(!hasDeferredFrameRows||paused||document.hidden)return;
 if(scrollSettleTimer)clearTimeout(scrollSettleTimer);
 scrollSettleTimer=setTimeout(()=>settleScrollHydration(0),45);
}
function hydrateVisibleFrameRows(){
 scrollHydrateTimer=0;
 if(!hasDeferredFrameRows||paused||document.hidden)return;
 const live=viewLiveEl||(viewLiveEl=$('view-live'));
 if(!live||live.hidden)return;
 const root=framesEl||(framesEl=$('frames'));
 if(!root||root.firstElementChild!==frameRows[0])return;
 const total=Math.min(80,displayedFrameHistory.length,root.childElementCount);
 if(!total)return;
 const [start,end]=hydrateVisibleRange(root,displayedFrameHistory,total,frameFilter==='fail');
 scrollSettleState=root.scrollTop+'|'+root.scrollHeight+'|'+start+'|'+end;
 scheduleScrollSettle();
}
function scheduleScrollHydrate(){
 invalidateVisibleScopeCache();
 if(!hasDeferredFrameRows||paused||scrollHydrateTimer)return;
 const elapsed=performance.now()-lastScrollHydrateAt;
 if(elapsed<0||elapsed>=16){
  lastScrollHydrateAt=performance.now();
  hydrateVisibleFrameRows();
  return;
 }
 scrollHydrateTimer=setTimeout(()=>{scrollHydrateTimer=0;lastScrollHydrateAt=performance.now();hydrateVisibleFrameRows();},16-elapsed);
}
function togglePause(){
 paused=!paused;if(paused){cancelFramePaint();frameHistory.pinAll();}frozenFrameHistory=paused?displayedFrameHistory.slice():null;frozenLimitsKey=paused?rxSaveLimit+':'+txSaveLimit:'';
 $('pauseButton').classList.toggle('active',paused);$('pauseButton').setAttribute('aria-label',paused?'恢复显示':'暂停显示');$('pauseButton').setAttribute('aria-pressed',String(paused));renderFrames();updateChannelLoads(performance.now());renderDeviceRates();
}
function clearFrames(){cancelFramePaint();frames=[];displayedFrameHistory=[];if(paused){frozenFrameHistory=[];frozenLimitsKey=rxSaveLimit+':'+txSaveLimit;}dirty=false;renderFrames();toast('帧记录已清空，设备统计继续')}
// Shared iOS theme & segmented-control helpers used by both Android and Desktop views.
const THEME_STORAGE_KEY='canScopeThemeV1';
const ACCENT_STORAGE_KEY='canScopeAccentV1';
const ACCENT_PRESETS={cyan:'#65E6CB',blue:'#007AFF',purple:'#AF52DE',orange:'#FF9500'};
const themeChannel=typeof BroadcastChannel==='function'?(()=>{try{return new BroadcastChannel(THEME_STORAGE_KEY)}catch(e){return null}})():null;
function normalizeThemeMode(mode){return mode==='light'||mode==='dark'?mode:'auto'}
function resolveThemeMode(mode){
 const next=normalizeThemeMode(mode);
 if(next!=='auto')return next;
 try{return window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}catch(e){return 'light';}
}
function readStoredThemeMode(){
 const qtDesktop=!!(window.qt&&window.qt.webChannelTransport);
 if(!qtDesktop&&native()&&typeof native().getTheme==='function'){
  try{const v=native().getTheme();if(v==='auto'||v==='light'||v==='dark')return v;}catch(e){}
 }
 try{const v=localStorage.getItem(THEME_STORAGE_KEY);if(v==='light'||v==='dark')return v;}catch(e){}
 return 'auto';
}
function persistThemeMode(mode){
 try{if(mode==='auto')localStorage.removeItem(THEME_STORAGE_KEY);else localStorage.setItem(THEME_STORAGE_KEY,mode);}catch(e){}
}
function syncThemeButtons(mode){
 document.querySelectorAll('#themeModeControl button[data-theme-option]').forEach(btn=>{
  const active=btn.dataset.themeOption===mode;
  btn.setAttribute('aria-pressed',String(active));
  btn.classList.toggle('active',active);
 });
}
let currentThemeMode=null;
// Apply a theme locally (also invoked by native broadcasts across WebViews without looping back).
window.applyAppTheme=function(mode,options){
 const next=normalizeThemeMode(mode);
 const force=!!(options&&options.force);
 const persist=!options||options.persist!==false;
 const changed=currentThemeMode!==next;
 currentThemeMode=next;
 if(next==='auto')delete document.documentElement.dataset.theme;
 else document.documentElement.dataset.theme=next;
 if(persist)persistThemeMode(next);
 syncThemeButtons(next);
 if(changed||force){
  window.dispatchEvent(new CustomEvent('can-theme-change',{detail:{mode:next,resolved:resolveThemeMode(next)}}));
 }
 return next;
};
// User-initiated theme selection: apply locally, persist, broadcast to same-origin pages and notify native shell.
window.setAppTheme=function(mode){
 const next=window.applyAppTheme(mode,{force:true,persist:true});
 if(themeChannel){try{themeChannel.postMessage({mode:next});}catch(e){}}
 if(native()&&typeof native().setTheme==='function'){
  try{native().setTheme(next);}catch(e){}
 }
 return next;
};
window.getAppTheme=function(){return currentThemeMode||readStoredThemeMode();};
function normalizeAccent(value){return typeof value==='string'&&/^#[0-9a-fA-F]{6}$/.test(value)?value.toUpperCase():ACCENT_PRESETS.cyan}
// Android keeps one app-wide accent natively so every channel page agrees; desktop pushes it via onNative.
function nativeThemeValue(getter){if(window.qt&&window.qt.webChannelTransport)return null;const n=native();if(n&&typeof n[getter]==='function'){try{return n[getter]()}catch(e){}}return null}
function readStoredAccent(){const v=nativeThemeValue('getThemeAccent');if(v)return normalizeAccent(v);try{return normalizeAccent(localStorage.getItem(ACCENT_STORAGE_KEY)||ACCENT_PRESETS.cyan)}catch(e){return ACCENT_PRESETS.cyan}}
function syncAccentButtons(value){let preset=false;document.querySelectorAll('#accentControl button[data-accent-option]').forEach(btn=>{const active=normalizeAccent(btn.dataset.accentOption)===value;preset=preset||active;btn.setAttribute('aria-pressed',String(active));btn.classList.toggle('active',active);});const input=$('accentColor');if(input&&/^#[0-9a-fA-F]{6}$/.test(value))input.value=value.toLowerCase();const custom=$('accentCustom');if(custom){custom.classList.toggle('active',!preset);custom.style.setProperty('--swatch',value);const label=$('accentCustomLabel');if(label)label.textContent=preset?'自定义':value}}
// Live preview while the colour picker is dragged; the change event persists the final pick.
window.previewCustomAccent=function(value){if(/^#[0-9a-fA-F]{6}$/.test(value))window.applyAppAccent(value,{persist:false})}
// Derive readable roles from one user accent: the raw colour fills buttons, text on it picks dark or white,
// and accent-coloured text is darkened (light) or lightened (dark) until it reaches WCAG AA 4.5:1.
function accentTokens(hex){
 const rgb=[1,3,5].map(i=>parseInt(hex.substr(i,2),16)),out=c=>'#'+c.map(v=>Math.round(Math.max(0,Math.min(255,v))).toString(16).padStart(2,'0')).join('').toUpperCase();
 const lum=c=>{const l=c.map(v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)});return .2126*l[0]+.7152*l[1]+.0722*l[2]};
 const ratio=(a,b)=>{const x=lum(a),y=lum(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05)},mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
 const ink=(bg,target=4.5)=>{const to=lum(bg)>.5?[0,0,0]:[255,255,255];for(let t=0;t<=1;t+=.02){const c=mix(rgb,to,t);if(ratio(c,bg)>=target)return out(c)}return out(to)};
 return{'--can-accent':out(rgb),'--accent-rgb':rgb.join(', '),'--accent-on':ratio(rgb,[255,255,255])>=3?'#FFFFFF':out(mix(rgb,[0,0,0],.82)),'--accent-deep':out(mix(rgb,[0,0,0],.18)),'--accent-ink-light':ink([255,255,255]),'--accent-ink-dark':ink([28,28,30]),'--accent-ink-light-hc':ink([255,255,255],7),'--accent-ink-dark-hc':ink([28,28,30],7),
  // Dark surfaces faintly washed with the accent for the "主题色调" background option.
  '--tinted-bg':out(mix([0,0,0],rgb,.05)),'--tinted-surface':out(mix([28,28,30],rgb,.08)),'--tinted-elevated':out(mix([44,44,46],rgb,.10))};
}
function applyAccentTokens(hex){const tokens=accentTokens(hex),style=document.documentElement.style;for(const name in tokens)style.setProperty(name,tokens[name])}
window.applyAppAccent=function(value,options){const next=normalizeAccent(value),persist=!options||options.persist!==false;applyAccentTokens(next);if(persist)try{localStorage.setItem(ACCENT_STORAGE_KEY,next)}catch(e){}syncAccentButtons(next);window.dispatchEvent(new CustomEvent('can-accent-change',{detail:{accent:next}}));return next}
window.setAppAccent=function(value){const next=window.applyAppAccent(value,{persist:true});if(themeChannel){try{themeChannel.postMessage({accent:next})}catch(e){}}if(native()&&typeof native().setThemeAccent==='function'){try{native().setThemeAccent(next)}catch(e){}}return next}
window.getAppAccent=function(){return readStoredAccent()}
if(themeChannel){
 themeChannel.onmessage=event=>{
  const data=event&&event.data||{},incoming=data.mode;
  if(incoming==='auto'||incoming==='light'||incoming==='dark')window.applyAppTheme(incoming);if(data.accent)window.applyAppAccent(data.accent,{persist:false});if(data.appearance)window.applyAppAppearance(data.appearance,{persist:false});
 };
}
window.addEventListener('storage',event=>{
 if(event.key===THEME_STORAGE_KEY||event.key===null)window.applyAppTheme(event.newValue||'auto',{persist:false});
});
try{
 const darkMedia=window.matchMedia('(prefers-color-scheme: dark)');
 if(darkMedia&&typeof darkMedia.addEventListener==='function'){
  darkMedia.addEventListener('change',()=>{
   if((currentThemeMode||'auto')==='auto')window.applyAppTheme('auto',{force:true,persist:false});
  });
 }
}catch(e){}
window.applyAppTheme(readStoredThemeMode(),{force:true,persist:true});
window.applyAppAccent(readStoredAccent(),{persist:false});
// Extra appearance options beyond mode + accent. Plain values leave no attribute on <html>.
const APPEARANCE_STORAGE_KEY='canScopeAppearanceV1';
const APPEARANCE_OPTIONS={darkSurface:['black','gray','tinted'],radius:['standard','compact','round'],contrast:['standard','high'],glass:['off','light','strong'],fontSize:['standard','small','large'],density:['standard','compact'],motion:['standard','reduced']};
// The system's "reduce transparency" switch turns glass off without changing the saved choice.
function systemReducesTransparency(){try{return !!(window.matchMedia&&window.matchMedia('(prefers-reduced-transparency: reduce)').matches)}catch(e){return false}}
window.prefersReducedMotion=function(){if(document.documentElement.dataset.motion==='reduced')return true;try{return !!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches)}catch(e){return false}};
// The first choice of each option is the plain look (no attribute on <html>); a fresh install starts from these defaults instead.
const APPEARANCE_DEFAULTS={glass:'strong'};
function normalizeAppearance(value){const v=value&&typeof value==='object'?value:{},out={};for(const key in APPEARANCE_OPTIONS){const choices=APPEARANCE_OPTIONS[key];out[key]=choices.includes(v[key])?v[key]:(APPEARANCE_DEFAULTS[key]||choices[0])}return out}
function readStoredAppearance(){const v=nativeThemeValue('getThemeAppearance');if(v){try{return normalizeAppearance(JSON.parse(v))}catch(e){}}try{return normalizeAppearance(JSON.parse(localStorage.getItem(APPEARANCE_STORAGE_KEY)||'{}'))}catch(e){return normalizeAppearance({})}}
let currentAppearance=normalizeAppearance({});
window.applyAppAppearance=function(value,options){
 const next=normalizeAppearance(value),root=document.documentElement;
 for(const key in APPEARANCE_OPTIONS){const shown=key==='glass'&&systemReducesTransparency()?'off':next[key];if(shown===APPEARANCE_OPTIONS[key][0])delete root.dataset[key];else root.dataset[key]=shown}
 currentAppearance=next;
 if(!options||options.persist!==false)try{localStorage.setItem(APPEARANCE_STORAGE_KEY,JSON.stringify(next))}catch(e){}
 document.querySelectorAll('button[data-appearance-key]').forEach(btn=>{const active=next[btn.dataset.appearanceKey]===btn.dataset.appearanceValue;btn.setAttribute('aria-pressed',String(active));btn.classList.toggle('active',active)});
 window.dispatchEvent(new CustomEvent('can-appearance-change',{detail:next}));
 return next;
};
// 深色背景 only shows in a dark interface, so picking one while the interface is light also switches it to 深色.
// The desktop shell (desktop.js) replaces setAppAppearance and calls this too.
window.followDarkSurfacePick=function(partial){if(partial&&Object.keys(partial).length===1&&APPEARANCE_OPTIONS.darkSurface.includes(partial.darkSurface)&&resolveThemeMode(currentThemeMode||'auto')!=='dark')window.setAppTheme('dark')};
window.setAppAppearance=function(partial){
 window.followDarkSurfacePick(partial);
 const next=window.applyAppAppearance(Object.assign({},currentAppearance,partial),{persist:true});if(themeChannel){try{themeChannel.postMessage({appearance:next})}catch(e){}}if(native()&&typeof native().setThemeAppearance==='function'){try{native().setThemeAppearance(JSON.stringify(next))}catch(e){}}return next};
window.getAppAppearance=function(){return Object.assign({},currentAppearance)};
window.resetAppAppearance=function(){window.setAppTheme('auto');window.setAppAccent(ACCENT_PRESETS.cyan);window.setAppAppearance(normalizeAppearance({}));toast('已恢复默认外观')};
window.addEventListener('storage',event=>{if(event.key===APPEARANCE_STORAGE_KEY)window.applyAppAppearance(readStoredAppearance(),{persist:false})});
window.applyAppAppearance(readStoredAppearance(),{persist:false});
// In a light interface 深色背景 has no effect: dim it and say so, rather than look like a choice that contradicts 浅色.
function syncDarkSurfaceAvailability(){const light=resolveThemeMode(currentThemeMode||'auto')!=='dark',group=document.getElementById('darkSurfaceControl'),hint=document.getElementById('darkSurfaceHint');if(group)group.classList.toggle('theme-inactive',light);if(hint)hint.hidden=!light}
window.addEventListener('can-theme-change',syncDarkSurfaceAvailability);
syncDarkSurfaceAvailability();
// The native top bars follow the same switch: the visible page reports it (home.js does the same), read live,
// at load, when shown again and on change, so a device page open while it changes updates them at once.
function reportReducedTransparency(){if(document.visibilityState==='hidden')return;const n=native();if(n&&typeof n.reducedTransparency==='function'){try{n.reducedTransparency(systemReducesTransparency())}catch(e){}}}
try{const m=window.matchMedia&&window.matchMedia('(prefers-reduced-transparency: reduce)');if(m&&typeof m.addEventListener==='function')m.addEventListener('change',()=>{window.applyAppAppearance(currentAppearance,{persist:false});reportReducedTransparency()})}catch(e){}
document.addEventListener('visibilitychange',reportReducedTransparency);reportReducedTransparency();
window.createIosSegmented=function(selectEl,ariaLabel){
 if(!selectEl||selectEl._iosSegmented)return selectEl&&selectEl._syncSegmented||(()=>{});
 selectEl.classList.add('ios-segmented-native');
 selectEl.tabIndex=-1;selectEl.setAttribute('aria-hidden','true');
 const bar=document.createElement('div');
 bar.className='ios-segmented';bar.setAttribute('role','group');
 if(ariaLabel)bar.setAttribute('aria-label',ariaLabel);
 const buttons=[];
 for(const opt of selectEl.options){
  const btn=document.createElement('button');
  btn.type='button';btn.dataset.value=opt.value;btn.textContent=opt.dataset.short||opt.textContent;
  btn.onclick=()=>{
   // The select may have been disabled by a script since the last sync: check it live.
   if(btn.disabled||selectEl.disabled||opt.disabled||selectEl.value===opt.value){sync();return}
   selectEl.value=opt.value;sync();
   selectEl.dispatchEvent(new Event('change',{bubbles:true}));
  };
  buttons.push({btn,opt});bar.append(btn);
 }
 function sync(){
  const cur=selectEl.value;
  for(const {btn,opt} of buttons){
   const active=opt.value===cur;
   btn.disabled=!!(selectEl.disabled||opt.disabled);
   btn.setAttribute('aria-pressed',String(active));
   btn.classList.toggle('active',active);
  }
 }
 selectEl.addEventListener('change',sync);
 selectEl.after(bar);
 selectEl._iosSegmented=bar;selectEl._syncSegmented=sync;
 sync();
 return sync;
};
// Android shares the fixed 20-byte transport with Desktop. FD commands are
// emitted as 4-byte fragments; the firmware reassembles them before TX.
(function addFdSender(){
 const root=$('view-live');
 if(!root||(window.qt&&window.qt.webChannelTransport)||document.body.classList.contains('desktop-app'))return;
 const panel=document.createElement('section');
 panel.id='androidSendPanel';panel.className='panel android-send';
 panel.innerHTML='<h3>发送 CAN / CAN FD</h3><div class="form-grid"><div class="field"><label for="androidSendChannel">通道</label><select id="androidSendChannel"><option value="1">CAN1</option><option value="2">CAN2</option></select></div><div class="field"><label for="androidSendId">CAN ID（HEX）</label><input class="mono" id="androidSendId" value="123" maxlength="8" autocomplete="off" spellcheck="false"></div><div class="field"><label for="androidSendFormat">帧格式</label><select id="androidSendFormat"><option value="std" data-short="标准帧">标准帧（STD）</option><option value="ext" data-short="扩展帧">扩展帧（EXT）</option></select></div><div class="field"><label for="androidSendKind">帧类型</label><select id="androidSendKind"><option value="data" data-short="数据帧">数据帧（DATA）</option><option value="rtr" data-short="远程帧">远程帧（RTR）</option></select></div><div class="field"><label for="androidSendProtocol">协议</label><select id="androidSendProtocol"><option value="classic">经典 CAN</option><option value="fd" disabled>CAN FD</option></select></div><div class="field"><label for="androidSendDlc">DLC</label><input id="androidSendDlc" type="number" min="0" max="8" value="8"></div></div><div class="checkbox-row"><label class="checkbox-option"><input type="checkbox" class="ios-switch" id="androidSendBrs" disabled> BRS（FD 加速）</label><label class="checkbox-option"><input type="checkbox" class="ios-switch" id="androidSendEsi" disabled> ESI（FD 错误状态）</label></div><div class="field"><label for="androidSendData">数据（HEX 字节，空格分隔）</label><input class="mono" id="androidSendData" value="00 00 00 00 00 00 00 00" maxlength="191" autocomplete="off" spellcheck="false"></div><button class="primary wide" id="androidSendOnce">发送一次</button><p class="hint" id="androidSendCapabilityHint"></p><p class="hint send-status" id="androidSendResult" role="status" data-state="idle">选择参数后点击发送；仅收到匹配的设备完成事件后才显示发送成功。</p><div class="desktop-result" id="androidSendHistory" role="status"></div>';
 root.insertBefore(panel,root.querySelector('.section-row.frame-heading'));
 const syncSegCh=createIosSegmented($('androidSendChannel'),'通道');
 const syncSegFmt=createIosSegmented($('androidSendFormat'),'帧格式');
 const syncSegKind=createIosSegmented($('androidSendKind'),'帧类型');
 const syncSegProto=createIosSegmented($('androidSendProtocol'),'协议');
 const lens=[0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64];
 const txCodeLabels={
  CAN_TX_OK:'设备完成事件已确认',
  CAN_TX_FAILED:'设备报告 CAN 发送失败',
  CAN_TX_CANCELLED:'设备在电机停机或切换 UART 时清空了发送队列，此帧未发送到总线',
  CAN_WRITE_FAILED:'蓝牙分片写入失败',
  CAN_WRITE_REJECTED:'蓝牙忙，无法提交 CAN 分片',
  CAN_WRITE_TIMEOUT:'蓝牙分片写入超时',
  CAN_WRITE_CANCELLED:'连接已断开，发送结果未知',
  CAN_FD_UNSUPPORTED:'设备不支持 CAN FD',
  CAN_FD_INCOMPLETE:'CAN FD 分片未收齐',
  CAN_FD_FRAGMENT_INVALID:'CAN FD 分片无效或帧头不一致',
  CAN_RESULT_UNKNOWN:'等待设备完成事件超时，结果未知（未自动重发）',
  CAN_COMMAND_INVALID:'CAN 命令字段无效',
  CAN_MANUAL_UNSUPPORTED:'当前版本不支持通用手动 CAN 发送',
  CAN_NOT_READY:'设备未就绪，请先连接 BLE CAN 设备',
  CAN_TOKEN_BUSY:'命令序号正在使用',
  CAN_QUEUE_FULL:'CAN 发送队列已满'
 };
 let token=0x50000000;
 const pendingTx=new Map(),historyRows=new Map(),settledTokens=new Map(),companionErrors=[];
 function expectCompanionError(message){
  if(!message)return;
  const now=Date.now();
  while(companionErrors.length&&now-companionErrors[0].at>=1000)companionErrors.shift();
  companionErrors.push({message,at:now});
  if(companionErrors.length>16)companionErrors.shift();
 }
 function consumeCompanionError(message){
  const now=Date.now();
  while(companionErrors.length&&now-companionErrors[0].at>=1000)companionErrors.shift();
  const idx=companionErrors.findIndex(item=>item.message===message);
  if(idx<0)return false;
  companionErrors.splice(idx,1);
  return true;
 }
 function formatReason(code,message){
  const text=(message||'').trim()||(code&&txCodeLabels[code])||'发送失败';
  return code&&!text.includes(code)?text+'（'+code+'）':text;
 }
 function rememberSettled(tok,state){
  if(!tok)return;
  settledTokens.set(tok,state);
  if(settledTokens.size>64)settledTokens.delete(settledTokens.keys().next().value);
 }
 function setStatus(state,text,tok,ch){
  const el=$('androidSendResult');if(!el)return;
  el.textContent=text;el.dataset.state=state;
  el.dataset.token=tok?String(tok):'';
  el.dataset.channel=ch?String(ch):'';
 }
 function upsertHistory(tok,ch,state,text){
  const box=$('androidSendHistory');if(!box||!tok)return;
  const key=String(tok);
  let row=historyRows.get(key);
  if(row&&state==='pending'){row.remove();historyRows.delete(key);row=null;}
  if(!row){row=document.createElement('div');row.className='manual-result';row.dataset.token=key;historyRows.set(key,row);}
  row.dataset.state=state;row.dataset.channel=ch?String(ch):'';
  row.textContent=new Date().toLocaleTimeString()+' '+text;
  box.prepend(row);
  while(box.children.length>20){const old=box.lastChild;historyRows.delete(old.dataset.token);old.remove();}
 }
 function fdSupportedForChannel(ch){
  return !!(connected&&window.deviceFdSupported&&(!window.deviceFdChannels||(window.deviceFdChannels&(1<<(ch-1)))));
 }
 function syncAndroidSenderState(){
  const chEl=$('androidSendChannel'),protoEl=$('androidSendProtocol'),kindEl=$('androidSendKind'),dlcEl=$('androidSendDlc'),brsEl=$('androidSendBrs'),esiEl=$('androidSendEsi'),dataEl=$('androidSendData'),hintEl=$('androidSendCapabilityHint');
  if(!chEl||!protoEl)return;
  const ch=Number(chEl.value)||1;
  const fdCapable=fdSupportedForChannel(ch);
  const fdOpt=protoEl.querySelector('option[value="fd"]');
  if(fdOpt)fdOpt.disabled=!fdCapable;
  if(!fdCapable&&protoEl.value==='fd')protoEl.value='classic';
  const fd=protoEl.value==='fd'&&fdCapable;
  if(!fd){
   brsEl.checked=false;brsEl.disabled=true;
   esiEl.checked=false;esiEl.disabled=true;
   dlcEl.max='8';
   if(Number(dlcEl.value)>8)dlcEl.value='8';
  }else{
   brsEl.disabled=false;esiEl.disabled=false;
   dlcEl.max='15';
  }
  const rtrOpt=kindEl.querySelector('option[value="rtr"]');
  if(rtrOpt)rtrOpt.disabled=fd;
  if(fd&&kindEl.value==='rtr')kindEl.value='data';
  const remote=kindEl.value==='rtr';
  dataEl.disabled=remote;
  dataEl.placeholder=remote?'远程帧无数据字段（DLC 独立保留）':'例如 00 00 00 00 00 00 00 00（DLC=0 可留空）';
  if(hintEl){
   hintEl.textContent=!connected?'连接设备并收到 type28 身份报告（fd_supported=1）后可选 CAN FD；经典 CAN 自动清除并禁用 BRS/ESI。':fdCapable?'CAN'+ch+' 已报告支持 CAN FD（0–8、12、16、20、24、32、48、64 字节）；经典模式自动清除并禁用 BRS/ESI。':'CAN'+ch+' 未报告 CAN FD 能力（fd_supported=0 或尚未收到身份报告），仅可选经典 CAN；BRS/ESI 已禁用。';
  }
  syncSegCh();syncSegFmt();syncSegKind();syncSegProto();
 }
 $('androidSendChannel').onchange=syncAndroidSenderState;
 $('androidSendFormat').onchange=syncAndroidSenderState;
 $('androidSendProtocol').onchange=syncAndroidSenderState;
 $('androidSendKind').onchange=syncAndroidSenderState;
 syncAndroidSenderState();
 $('androidSendOnce').onclick=()=>{
  try{
   if(!connected)throw Error('请先连接设备');
   if(window.uartMode)throw Error('当前为 UART 模式，请先在设备设置切回 CAN');
   if(!native()||typeof native().send!=='function')throw Error('当前环境不支持发送 CAN 帧');
   const channel=Number($('androidSendChannel').value);
   if(channel!==1&&channel!==2)throw Error('CAN 通道必须为 CAN1 或 CAN2');
   const extended=$('androidSendFormat').value==='ext';
   const remote=$('androidSendKind').value==='rtr';
   const fd=$('androidSendProtocol').value==='fd';
   if(fd&&!fdSupportedForChannel(channel))throw Error('设备未报告 CAN'+channel+' 的 CAN FD 能力（fd_supported=1）');
   const idText=$('androidSendId').value.trim().replace(/^0x/i,'');
   if(!/^[0-9a-f]{1,8}$/i.test(idText))throw Error('请输入有效的十六进制 CAN ID');
   const idVal=parseInt(idText,16);
   if(!Number.isInteger(idVal)||idVal<0||idVal>(extended?0x1fffffff:0x7ff))throw Error(extended?'扩展帧 CAN ID 范围为 0x00000000–0x1FFFFFFF':'标准帧 CAN ID 范围为 0x000–0x7FF（发送扩展 ID 请先切换为扩展帧）');
   const dlcText=$('androidSendDlc').value.trim(),dlc=dlcText===''?NaN:Number(dlcText);
   const lengths=fd?lens:lens.slice(0,9);
   if(!Number.isInteger(dlc)||dlc<0||dlc>=lengths.length)throw Error(fd?'CAN FD DLC 必须为 0–15 的整数':'经典 CAN DLC 必须为 0–8 的整数');
   if(fd&&remote&&dlc!==0)throw Error('CAN FD 远程帧 DLC 必须为 0');
   const raw=$('androidSendData').value.trim();
   let data=[];
   if(!remote&&raw){
    const parts=raw.split(/\s+/);
    if(parts.some(p=>!/^[0-9a-f]{1,2}$/i.test(p)))throw Error('数据须为十六进制字节（如 01 AA），以空格分隔');
    data=parts.map(x=>parseInt(x,16));
   }
   if(!remote&&data.length!==lengths[dlc])throw Error('DLC '+dlc+' 需要 '+lengths[dlc]+' 字节数据，当前为 '+data.length+' 字节');
   token=(token+1)>>>0;if(!token)token=0x50000001;
   const brs=fd?$('androidSendBrs').checked:false;
   const esi=fd?$('androidSendEsi').checked:false;
   const flags=(extended?1:0)|(remote?2:0)|(fd?4:0)|(brs?8:0)|(esi?16:0)|((channel-1)<<5);
   const packets=[];
   if(!fd){
    const a=new Uint8Array(20);a.set([1,0x10,flags,dlc]);put32(a,4,idVal);if(!remote&&data.length)a.set(data,8);put32(a,16,token);packets.push(a);
   }else{
    const count=Math.max(1,Math.ceil(data.length/4));
    for(let i=0;i<count;i++){
     const a=new Uint8Array(20);a.set([1,0x1e,flags,dlc]);put32(a,4,idVal);a.set([i,count,data.length,channel],8);a.set(data.slice(i*4,i*4+4),12);put32(a,16,token);packets.push(a);
    }
   }
   const proto=fd?'CAN FD':'经典 CAN';
   const desc='CH'+channel+' · '+proto+' · '+(extended?'EXT':'STD')+' '+(remote?'RTR':'DATA')+' 0x'+idVal.toString(16).toUpperCase().padStart(extended?8:3,'0')+' DLC '+dlc;
   if(!pendingTx.size)companionErrors.length=0;
   pendingTx.set(token,{token,channel,fd,proto,desc,state:'submitting'});
   const text=desc+' · #'+token+'：正在提交…';
   setStatus('pending',text,token,channel);upsertHistory(token,channel,'pending',text);
   for(const pkt of packets)invoke('send',hexOf(pkt));
  }catch(e){setStatus('failed',e.message,0,0)}
 };
 window.androidManualWritePending=function(d){
  if(!d)return;
  const tok=Number(d.token)>>>0;
  const entry=pendingTx.get(tok);if(!entry)return;
  const rawCh=(d.channel!==undefined&&d.channel!==null&&d.channel!=='')?Number(d.channel):NaN;
  if(!Number.isNaN(rawCh)&&rawCh!==entry.channel)return;
  const ch=(rawCh===1||rawCh===2)?rawCh:entry.channel;
  entry.channel=ch;entry.state='waiting';
  const text='CH'+ch+' · '+entry.proto+' · #'+tok+'：分片已提交，等待设备完成事件…';
  setStatus('pending',text,tok,ch);upsertHistory(tok,ch,'pending',text);
 };
 window.androidManualWriteDone=function(d){
  if(!d)return;
  const hasToken=d.token!==undefined&&d.token!==null&&d.token!==''&&Number.isFinite(Number(d.token))&&(Number(d.token)>>>0)!==0;
  const tok=hasToken?(Number(d.token)>>>0):0;
  const rawCh=(d.channel!==undefined&&d.channel!==null&&d.channel!=='')?Number(d.channel):NaN;
  const validChannel=(rawCh===1||rawCh===2)?rawCh:0;
  const code=typeof d.code==='string'?d.code:'';
  const message=typeof d.message==='string'?d.message:'';
  if(d.success===true){
   if(!tok||!validChannel)return;
   const entry=pendingTx.get(tok);if(!entry||validChannel!==entry.channel)return;
   // Use Java-restored channel and require exact token+channel match before showing success.
   pendingTx.delete(tok);rememberSettled(tok,'success');
   const text='CH'+validChannel+' · '+entry.proto+' · #'+tok+'：发送成功（'+(message||txCodeLabels[code]||'设备完成事件已确认')+'）';
   setStatus('success',text,tok,validChannel);upsertHistory(tok,validChannel,'success',text);
   return;
  }
  // MainActivity.rejectTx emits writeDone(false) immediately followed by error(message).
  // Record the companion message even when this writeDone is filtered out so its paired
  // generic error does not terminate an unrelated pending request.
  expectCompanionError(message);
  // A cancelled frame never reached the bus: neither sent nor a bus failure.
  const state=code==='CAN_TX_CANCELLED'?'cancelled':(code==='CAN_RESULT_UNKNOWN'||code==='CAN_WRITE_CANCELLED')?'unknown':'failed';
  const verdict=state==='cancelled'?'已取消':state==='unknown'?'结果未知':'发送失败';
  const reason=formatReason(code,message);
  if(tok){
   const entry=pendingTx.get(tok);
   if(entry){
    // Failures carrying an explicit valid channel must match the request channel;
    // only CAN_COMMAND_INVALID with an invalid/missing channel may settle by unique token.
    if(validChannel){
     if(validChannel!==entry.channel)return;
    }else if(code!=='CAN_COMMAND_INVALID'){
     return;
    }
    pendingTx.delete(tok);rememberSettled(tok,state);
    const ch=validChannel||entry.channel;
    const text='CH'+ch+' · '+entry.proto+' · #'+tok+'：'+verdict+' — '+reason;
    setStatus(state,text,tok,ch);upsertHistory(tok,ch,state,text);
    return;
   }
   return;
  }
  if(pendingTx.size){
   const targets=Array.from(pendingTx.values()).filter(entry=>!validChannel||entry.channel===validChannel);
   if(!targets.length)return;
   for(const entry of targets){
    pendingTx.delete(entry.token);rememberSettled(entry.token,state);
    const text='CH'+entry.channel+' · '+entry.proto+' · #'+entry.token+'：'+verdict+' — '+reason;
    setStatus(state,text,entry.token,entry.channel);upsertHistory(entry.token,entry.channel,state,text);
   }
  }else if(!validChannel){
   setStatus(state,verdict+' — '+reason,0,0);
  }
 };
 window.androidManualError=function(d){
  const message=d&&typeof d.message==='string'?d.message:'发送失败';
  const code=d&&typeof d.code==='string'?d.code:'';
  if(consumeCompanionError(message))return;
  if(!pendingTx.size)return;
  const reason=formatReason(code,message);
  for(const entry of Array.from(pendingTx.values())){
   pendingTx.delete(entry.token);rememberSettled(entry.token,'failed');
   const text='CH'+entry.channel+' · '+entry.proto+' · #'+entry.token+'：发送失败 — '+reason;
   setStatus('failed',text,entry.token,entry.channel);upsertHistory(entry.token,entry.channel,'failed',text);
  }
 };
 window.androidManualConnectionChanged=function(){
  if(!connected){
   companionErrors.length=0;
   if(pendingTx.size){
    for(const entry of Array.from(pendingTx.values())){
     pendingTx.delete(entry.token);rememberSettled(entry.token,'unknown');
     const text='CH'+entry.channel+' · '+entry.proto+' · #'+entry.token+'：连接已断开，发送结果未知（未自动重发）';
     setStatus('unknown',text,entry.token,entry.channel);upsertHistory(entry.token,entry.channel,'unknown',text);
    }
   }
  }
  syncAndroidSenderState();
 };
 window.manualSenderIdentityChanged=syncAndroidSenderState;
 window.removeAndroidSender=function(){
  pendingTx.clear();historyRows.clear();settledTokens.clear();companionErrors.length=0;
  panel.remove();
  window.androidManualWritePending=null;
  window.androidManualWriteDone=null;
  window.androidManualError=null;
  window.androidManualConnectionChanged=null;
  if(window.manualSenderIdentityChanged===syncAndroidSenderState)window.manualSenderIdentityChanged=null;
 };
})();
let rxSaveLimit=300,txSaveLimit=300,rateSample=null,rxRate=null,txRate=null;
let monitorMode=0;
let lastNoteRx=-1,lastNoteTx=-1,lastNoteFw=-1,lastNoteApp=-1,lastFailureVal=undefined,lastFailureSup=-1;
function updateHistoryNote(){
 if(rxSaveLimit===lastNoteRx&&txSaveLimit===lastNoteTx&&firmwareDrops===lastNoteFw&&appDrops===lastNoteApp)return;
 lastNoteRx=rxSaveLimit;lastNoteTx=txSaveLimit;lastNoteFw=firmwareDrops;lastNoteApp=appDrops;
 setFrameText($('lossNote'),'内存记录上限 RX '+rxSaveLimit+' / TX '+txSaveLimit+' · 单次显示最新 80 条匹配记录 · 设备监控丢弃 '+firmwareDrops+' · App 丢弃 '+appDrops+' · 暂停仅冻结列表，筛选作用于暂停快照；设备统计继续更新。');
}
function boundedFrameHistory(history){let rx=0,tx=0;return history.filter(f=>f.kind===1?++rx<=rxSaveLimit:++tx<=txSaveLimit)}
function trimHistory(){frameHistory.resize(rxSaveLimit,txSaveLimit)}
function applyHistoryLimits(){const read=id=>{const text=$(id).value.trim(),n=Number(text);if(!text||!Number.isInteger(n)||n<0||n>10000)throw Error('上限必须是 0–10000 的整数');return n};try{const rx=read('rxLimit'),tx=read('txLimit');rxSaveLimit=rx;txSaveLimit=tx;try{ConfigIO.writeField('historyLimits',{rx,tx})}catch(e){}trimHistory();if(frozenFrameHistory!==null){frozenFrameHistory=boundedFrameHistory(frozenFrameHistory);frozenLimitsKey=rxSaveLimit+':'+txSaveLimit;}displayedFrameHistory=boundedFrameHistory(displayedFrameHistory);renderFrames();updateHistoryNote();$('historyResult').textContent='已应用：RX '+rx+'，TX '+tx}catch(e){$('historyResult').textContent=e.message}}
(function(){try{const v=ConfigIO.readField('historyLimits');if(v&&Number.isInteger(v.rx)&&Number.isInteger(v.tx)&&v.rx>=0&&v.rx<=10000&&v.tx>=0&&v.tx<=10000){rxSaveLimit=v.rx;txSaveLimit=v.tx}}catch(e){}trimHistory();lastPaintedRxVersion=frameHistory.rx.version;lastPaintedTxVersion=frameHistory.tx.version;$('rxLimit').value=rxSaveLimit;$('txLimit').value=txSaveLimit;updateHistoryNote()})();
function renderFailureCount(){
 const supported=window.cleanTxCounters?1:0;
 if(cleanFailureCount===lastFailureVal&&supported===lastFailureSup)return;
 lastFailureVal=cleanFailureCount;lastFailureSup=supported;
 const el=$('errorCount');
 setFrameText(el,cleanFailureCount===null?'—':supported?cleanFailureCount.toLocaleString():'需更新');
 el.classList.toggle('red',!!(supported&&cleanFailureCount>0));
 el.title=supported?'累计通信失败次数':'更新 ESP32 固件后显示准确的通信失败次数';
}
let rxCountEl=null,txCountEl=null,rateEl=null,rateHintEl=null,rxGraphEl=null,txGraphEl=null,busStatusEl=null;
let lastRatesState=-1,lastRatesWin=-1,lastRxText='',lastTxText='',lastSumText='';
function resetMonitorMetrics(){cleanFailureCount=null;window.cleanTxCounters=false;renderFailureCount();monitorMode=0;resetDropWindows();clearDeviceRates();resetChannelLoads()}
function clearDeviceRates(){rateSample=null;rxRate=txRate=null;renderDeviceRates()}
function receiveDeviceRates(a,age=0){
 const windowUs=u32(a,12),bitrate=u32(a,16);
 if(!connected||monitorMode!==0||a[2]!==0||a[3]!==0||windowUs<1000000||!isValidBitrate(bitrate))return;
 const rx=u32(a,4)*1000000/windowUs,tx=u32(a,8)*1000000/windowUs;
 if(rx>50000||tx>50000)return;
 // Arrival time is only a freshness check. The rate denominator is the
 // actual ESP32 sampling window, even when BLE delivers windows in a burst.
 const time=performance.now()-Math.max(0,age);
 if(rateSample){rateSample.time=time;rateSample.windowUs=windowUs;rateSample.bitrate=bitrate;}
 else rateSample={time,windowUs,bitrate};
 rxRate=rx;txRate=tx;
 if(!deferHeavyMetricPaint())renderDeviceRates();
}
function renderDeviceRates(){
 const fresh=!!(connected&&monitorMode===0&&rateSample&&performance.now()-rateSample.time<=4000);
 if(!fresh){
  const state=!connected?0:monitorMode!==0?1:rateSample?2:3;
  if(state===lastRatesState)return;
  lastRatesState=state;lastRatesWin=-1;lastRxText='';lastTxText='';lastSumText='';
  if(!rxCountEl){rxCountEl=$('rxCount');txCountEl=$('txCount');rateEl=$('rate');rateHintEl=$('rateHint');}
  setFrameText(rxCountEl,'—');
  setFrameText(txCountEl,'—');
  setFrameText(rateEl,'等待速率数据');
  setFrameText(rateHintEl,state===0?'连接后读取 ESP32 实际收发速率。':state===1?'进入设备页后读取收发速率。':state===2?'设备速率统计超时，等待新数据。':'等待设备时间统计；需配套 1.16.3 或更新固件，不再按蓝牙到达间隔估算。');
  return;
 }
 if(!rxCountEl){rxCountEl=$('rxCount');txCountEl=$('txCount');rateEl=$('rate');rateHintEl=$('rateHint');}
 const rxText=rxRate===0?'0':formatRate(rxRate);
 const txText=txRate===0?'0':formatRate(txRate);
 const sumText=txRate===0?rxText:rxRate===0?txText:formatRate(rxRate+txRate);
 const winHundredths=Math.round(rateSample.windowUs/10000);
 if(lastRatesState!==4||rxText!==lastRxText){setFrameText(rxCountEl,rxText);lastRxText=rxText;}
 if(lastRatesState!==4||txText!==lastTxText){setFrameText(txCountEl,txText);lastTxText=txText;}
 if(lastRatesState!==4||sumText!==lastSumText){setFrameText(rateEl,sumText+' 帧/秒');lastSumText=sumText;}
 if(lastRatesState!==4||winHundredths!==lastRatesWin){
  setFrameText(rateHintEl,'ESP32 实际统计窗口 '+(rateSample.windowUs/1000000).toFixed(2)+' 秒 · 全部 CAN ID；列表筛选不影响速率。');
  lastRatesWin=winHundredths;
 }
 lastRatesState=4;
}
const rateFormatter=new Intl.NumberFormat('zh-CN',{maximumFractionDigits:1});
function formatRate(n){return rateFormatter.format(n)}
// Event 0x22 is measured at the CAN controller. UI arrival time only
// determines freshness; each port owns its bitrate and hardware sample window.
const channelLoads=[null,null];
let channelLoadEls=null,channelLoadBarEls=null,channelLoadRateEls=null;
const lastLoadWidths=['',''],lastLoadStates=[-1,-1],lastLoadPercents=[-1,-1],lastLoadBitrates=[-1,-1];
function resetChannelLoads(){
 channelLoads.fill(null);updateChannelLoads(performance.now());
}
function receiveChannelLoad(a,age){
 const port=a[2],fd=a[3],rxBits=u32(a,4),hundredths=u32(a,8),windowUs=u32(a,12),bitrate=u32(a,16);
 if(!connected||monitorMode!==0||window.uartMode||port<1||port>2||fd>1||hundredths>10000||
    (fd&&hundredths!==0)||windowUs<1000000||!isValidBitrate(bitrate))return;
 const now=performance.now(),time=now-Math.max(0,age),percent=hundredths/100;
 const existing=channelLoads[port-1];
 if(existing){existing.fd=fd;existing.percent=percent;existing.rxBits=rxBits;existing.windowUs=windowUs;existing.bitrate=bitrate;existing.time=time;}
 else channelLoads[port-1]={fd,percent,rxBits,windowUs,bitrate,time};
 if(!deferHeavyMetricPaint())updateChannelLoads(now);
}
function updateChannelLoads(now){
 if(!channelLoadEls){
  channelLoadEls=[$('channelLoad1'),$('channelLoad2')];
  channelLoadBarEls=[$('channelLoadBar1'),$('channelLoadBar2')];
  channelLoadRateEls=[$('channelLoadRate1'),$('channelLoadRate2')];
 }
 for(let i=0;i<channelLoads.length;i++){
  const sample=channelLoads[i];
  const fresh=!!(connected&&monitorMode===0&&!window.uartMode&&sample&&now-sample.time<=4000);
  const state=fresh?(sample.fd?2:1):0;
  const percent=state===1?sample.percent:-1;
  const bitrate=fresh?sample.bitrate:0;
  if(state===lastLoadStates[i]&&percent===lastLoadPercents[i]&&bitrate===lastLoadBitrates[i])continue;
  const bitrateChanged=bitrate!==lastLoadBitrates[i];
  lastLoadStates[i]=state;lastLoadPercents[i]=percent;lastLoadBitrates[i]=bitrate;
  setFrameText(channelLoadEls[i],state===1?'≈ '+percent.toFixed(2)+'%':state===2?'含 FD 帧':'—');
  const width=(state===1?percent:0)+'%';
  if(lastLoadWidths[i]!==width){channelLoadBarEls[i].style.width=width;lastLoadWidths[i]=width;}
  if(bitrateChanged)setFrameText(channelLoadRateEls[i],fresh?(bitrate===1000000?'1 Mbit/s':bitrate/1000+' kbit/s'):'—');
 }
}
const GRAPH_X=Array.from({length:30},(_,i)=>(i?' L':'M')+(i*600/29).toFixed(1)+' ');
const GRAPH_Y=Array.from({length:67},(_,i)=>String(i));
const FLAT_GRAPH_CACHE=new Array(67);
function flatGraphPath(y){
 let d=FLAT_GRAPH_CACHE[y];
 if(d===undefined){
  const ys=GRAPH_Y[y];
  d='';
  for(let i=0;i<30;i++)d+=GRAPH_X[i]+ys;
  FLAT_GRAPH_CACHE[y]=d;
 }
 return d;
}
let lastRxGraphD='',lastTxGraphD='';
function buildGraphPath(arr,head,max){
 let out='';
 const inv=55/max;
 for(let i=0;i<30;i++){
  const idx=(head+i)%30;
  let y=Math.round(62-arr[idx]*inv);
  if(y<0)y=0;else if(y>66)y=66;
  out+=GRAPH_X[i]+GRAPH_Y[y];
 }
 return out;
}
function clampGraphY(v){return v<0?0:v>66?66:v;}
let lastMonitorTickAt=0;
function updateMonitor(){
 const now=performance.now();
 lastMonitorTickAt=now;
 // Under heavy flood, unify frame-list and metric/SVG DOM writes onto this
 // single 1 Hz tick, painting rows first so viewport checks read clean layout.
 if(!paused&&!document.hidden&&lastPaintDeltaFrames>=250&&hasPendingFramePaint()&&now-lastFramePaintAt>=500){
  flushFramePaint(true);
 }
 renderDropRates(now);updateChannelLoads(now);
 const fresh=connected&&rateSample&&now-rateSample.time<=4000;
 rxHistory[graphHead]=fresh&&rxRate!==null?rxRate:0;
 txHistory[graphHead]=fresh&&txRate!==null?txRate:0;
 graphHead=(graphHead+1)%30;
 bucketRx=bucketTx=0;
 let max=4,rxMin=Infinity,rxMax=0,txMin=Infinity,txMax=0;
 for(let i=0;i<30;i++){
  const r=rxHistory[i],t=txHistory[i];
  if(r<rxMin)rxMin=r;if(r>rxMax)rxMax=r;
  if(t<txMin)txMin=t;if(t>txMax)txMax=t;
 }
 if(rxMax>max)max=rxMax;if(txMax>max)max=txMax;
 if(max>graphScaleMax||max<graphScaleMax*0.6){
  const target=max<=4?4:max*1.1;
  const step=target<=20?2:target<=100?10:target<=500?25:50;
  graphScaleMax=Math.max(4,Math.ceil(target/step)*step);
 }
 const inv=55/graphScaleMax;
 const rxYTop=clampGraphY(Math.round(62-rxMax*inv)),rxYBot=clampGraphY(Math.round(62-rxMin*inv));
 const txYTop=clampGraphY(Math.round(62-txMax*inv)),txYBot=clampGraphY(Math.round(62-txMin*inv));
 const rxD=rxYTop===rxYBot?flatGraphPath(rxYTop):buildGraphPath(rxHistory,graphHead,graphScaleMax);
 const txD=txYTop===txYBot?flatGraphPath(txYTop):buildGraphPath(txHistory,graphHead,graphScaleMax);
 if(!rxGraphEl){rxGraphEl=$('rxGraph');txGraphEl=$('txGraph');busStatusEl=$('busStatus');}
 if(rxD!==lastRxGraphD){rxGraphEl.setAttribute('d',rxD);lastRxGraphD=rxD;}
 if(txD!==lastTxGraphD){txGraphEl.setAttribute('d',txD);lastTxGraphD=txD;}
 renderDeviceRates();
 if(connected&&Date.now()-lastStatus>4000){
  setFrameText(busStatusEl,'设备状态更新超时，请检查连接');
 }
}
const FRAME_PAINT_NORMAL_MS=200,FRAME_PAINT_FLOOD_MS=500,FRAME_PAINT_HEAVY_MS=1000;
function hasPendingFramePaint(){
 return dirty||frameHistory.rx.version!==lastPaintedRxVersion||frameHistory.tx.version!==lastPaintedTxVersion;
}
function cancelFramePaint(){
 if(framePaintTimer){clearTimeout(framePaintTimer);framePaintTimer=0;}
 if(scrollHydrateTimer){clearTimeout(scrollHydrateTimer);scrollHydrateTimer=0;}
 if(scrollSettleTimer){clearTimeout(scrollSettleTimer);scrollSettleTimer=0;}
}
function flushFramePaint(viewportOnly=false){
 cancelFramePaint();
 if(paused||document.hidden||!hasPendingFramePaint())return;
 const live=viewLiveEl||(viewLiveEl=$('view-live'));
 if(!live||live.hidden)return;
 dirty=false;lastFramePaintAt=performance.now();renderFrames(viewportOnly);
}
function onScheduledFramePaint(){
 framePaintTimer=0;
 if(lastPaintDeltaFrames>=250&&lastMonitorTickAt>0&&!paused&&!document.hidden){
  const sinceTick=performance.now()-lastMonitorTickAt;
  if(sinceTick>=900&&sinceTick<1050){
   framePaintTimer=setTimeout(onScheduledFramePaint,80);
   return;
  }
 }
 flushFramePaint(true);
}
function scheduleFramePaint(){
 if(framePaintTimer||paused||document.hidden)return;
 const live=viewLiveEl||(viewLiveEl=$('view-live'));
 if(!live||live.hidden)return;
 const interval=lastPaintDeltaFrames>=250?FRAME_PAINT_HEAVY_MS:lastPaintDeltaFrames>=100?FRAME_PAINT_FLOOD_MS:FRAME_PAINT_NORMAL_MS;
 const elapsed=performance.now()-lastFramePaintAt;
 const delay=elapsed>=0&&elapsed<interval?interval-elapsed:0;
 framePaintTimer=setTimeout(onScheduledFramePaint,delay);
}
const liveFramesScrollEl=$('frames');
if(liveFramesScrollEl)liveFramesScrollEl.addEventListener('scroll',scheduleScrollHydrate,{passive:true});
window.addEventListener('scroll',scheduleScrollHydrate,{passive:true});
window.addEventListener('resize',scheduleScrollHydrate,{passive:true});
document.addEventListener('visibilitychange',()=>{invalidateVisibleScopeCache();if(document.hidden)cancelFramePaint();else if(!paused&&!$('view-live').hidden&&hasPendingFramePaint())flushFramePaint(false)});
setInterval(updateMonitor,1000);
