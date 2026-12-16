// Versioned CSV wire rows; the WebChannel encodes the outer argument array once.
function desktopCsvPayload(frames){
 const flag=(v,fallback)=>{if(v===undefined)v=fallback;if(typeof v!=='boolean')throw Error('CAN 导出标志无效');return v?1:0;};
 return {format:'can-scope-csv',version:1,rows:Array.from(frames,f=>[
  f.kind,f.channel===undefined?1:f.channel,f.id,flag(f.ext),flag(f.rtr),
  flag(f.fd,false),flag(f.brs,false),flag(f.esi,false),
  f.dlc,Array.from(f.data,b=>b.toString(16).padStart(2,'0')).join(''),f.receivedAt,f.seq
 ])};
}
// Desktop-only additions. Shared Android assets remain unchanged.
(() => {
 document.body.classList.add('desktop-app');
 if(window.removeAndroidSender)window.removeAndroidSender();else{const old=$('androidSendPanel');if(old)old.remove();}
 const version=String(window.CAN_SCOPE_VERSION||'development');
 const app=document.querySelector('.app');
 const sidebar=document.createElement('aside');sidebar.className='channel-sidebar';sidebar.setAttribute('aria-label','当前设备');
 app.prepend(sidebar);
 sidebar.append(app.querySelector('header'),app.querySelector('.hero'),app.querySelector('.tabs'));
 const renameButton=document.createElement('button');
 renameButton.type='button';
 renameButton.className='secondary';
 renameButton.id='desktopRenameBluetooth';
 renameButton.textContent='修改蓝牙名称';
 renameButton.onclick=()=>{
  showTab('settings');
  const input=$('bleNameInput');
  input.closest('.setting').scrollIntoView({block:'center'});
  if(connected&&!$('saveBleName').disabled)input.focus({preventScroll:true});
 };
 $('connectionMessage').after(renameButton);

 window.deviceNameReported=name=>{
  if(connected){setFrameText($('deviceName'),name);keepI18n($('deviceName'),rawI18n(name))}
 };

 const workspace=document.createElement('main');workspace.className='channel-workspace';
 app.append(workspace);
 for(const view of app.querySelectorAll('.view'))workspace.append(view);
 // The shared page can contain one parser-created empty strong node after
 // WebView startup. Remove only that empty node so it cannot create a blank
 // implicit grid row or push the workspace below the sidebar.
 for(const child of Array.from(app.children)){
  if(child.tagName==='STRONG'&&!child.textContent.trim())child.remove();
 }
 const samplePanel=$('detailSampleHz').closest('.panel');samplePanel.classList.add('desktop-sample-panel');
 $('detailCanRate').parentElement.classList.add('desktop-can-rate');$('detailAppRate').parentElement.classList.add('desktop-app-rate');
 const detailLayout=document.createElement('style');
 detailLayout.textContent=`@media(min-width:900px){.desktop-sample-panel{display:grid;grid-template-columns:minmax(0,1.2fr) auto minmax(0,1fr) minmax(0,1fr);grid-template-areas:'controls apply can app' 'result result note note';gap:8px 20px;align-items:center}.desktop-sample-panel .query-frequency{grid-area:controls;margin:0;gap:10px}.desktop-sample-panel .query-hz{width:80px}.desktop-sample-panel #detailSampleSave{grid-area:apply;width:auto;margin:0;white-space:nowrap}.desktop-sample-panel .desktop-can-rate{grid-area:can}.desktop-sample-panel .desktop-app-rate{grid-area:app}.desktop-sample-panel .section-row{margin:0;gap:8px;flex-wrap:wrap}.desktop-sample-panel #detailSampleResult{grid-area:result;margin:0}.desktop-sample-panel #detailRateNote{grid-area:note;margin:0}.desktop-sample-panel #detailSampleResult:empty{display:none}}`;
 document.head.append(detailLayout);
 $('connectionMode').add(new Option('USB直连','usb'));
 $('connectionMode').parentElement.classList.add('desktop-connection-field');
 const serialOptions=document.createElement('label');serialOptions.className='checkbox-option';serialOptions.style.cssText='display:flex;margin:10px 0';serialOptions.hidden=true;
 serialOptions.innerHTML='<input type="checkbox" class="ios-switch" id="desktopAllSerial">显示系统串口 / 缺少 USB 描述的端口';
 serialOptions.title='默认只列出 USB 串口；开启可查看系统串口和缺少 USB 信息的设备。';$('deviceList').before(serialOptions);
 function refreshUsbChooser(){const usb=transportMode==='usb';serialOptions.hidden=!usb;const title=usb?'选择 USB 串口':transportMode==='wifi'?'局域网设备':'附近的设备';setFrameText($('deviceModal').querySelector('h2'),title);}
 const originalScan=scan;
 window.scan=function(){if(transportMode!=='usb')return originalScan();deviceMap.clear();$('deviceList').replaceChildren();$('scanHint').textContent='正在列出 USB 串口…';invoke('scan',$('desktopAllSerial').checked)};
 $('desktopAllSerial').onchange=()=>scan();refreshUsbChooser();
 const bar=document.createElement('section');bar.className='panel desktop-bar';
 bar.innerHTML='<h3>当前设备配置</h3><div class="config-actions"><button class="secondary" id="desktopImport">导入配置</button><button class="secondary" id="desktopExport">导出配置</button></div>';
 $('view-app-settings').querySelector('.protocol').before(bar);
 const frameActions=document.createElement('div');frameActions.className='frame-actions';
 frameActions.innerHTML='<button type="button" class="secondary" id="desktopCompose">手动发帧</button><button type="button" class="secondary" id="desktopCsv">导出 CSV</button>';
 $('view-live').querySelector('.toolbar').after(frameActions);
 $('desktopCompose').onclick=()=>{panel.scrollIntoView({block:'start'});$('sendId').focus({preventScroll:true})};
 $('desktopExport').onclick=()=>{try{invoke('exportConfig',JSON.stringify({format:'can-scope-config',version:1,channels:[ConfigIO.exportChannel(1,sourceText($('deviceName')),'')]}))}catch(e){toast(e.message)}};
 $('desktopImport').onclick=()=>invoke('importConfig');
 $('desktopCsv').onclick=()=>{try{invoke('exportCsv',desktopCsvPayload(frames))}catch(e){toast(e.message)}};
 window.desktopImport=text=>{try{if(connected)throw Error('请先断开当前设备，再导入配置');const backup=ConfigIO.parse(text);let c=backup.channels[0];if(backup.channels.length>1){const slot=Number(prompt('配置含多个设备，请输入要导入当前标签页的设备编号：',String(c.slot)));c=backup.channels.find(x=>x.slot===slot);if(!c)throw Error('已取消或编号无效')}const result=ConfigIO.install(c,String(Date.now()));if(!result.ok)throw Error(result.error);location.reload()}catch(e){toast(e.message)}};
 $('uartSend').title='发送串口内容（Ctrl+Enter）';
 $('uartInput').addEventListener('keydown',event=>{
  if(event.ctrlKey && event.key==='Enter' && !event.repeat && !event.isComposing){
   event.preventDefault();
   if(!$('uartSend').disabled)$('uartSend').click();
  }
 });
 const cards=document.createElement('section');cards.className='panel';cards.innerHTML='<h3>设备状态与曲线</h3><p class="hint">点击设备卡片查看实时曲线和反馈；按住卡片拖动可调整顺序（或选中后按 Alt+方向键），顺序自动保存。在下方添加或编辑设备。</p><div id="desktopMotors" style="position:relative;display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px"></div>';$('view-motor').prepend(cards);
 const cardMap=new Map();
 // Display order only: the roster (and the device's index-based summaries) keep their own order.
 const MOTOR_ORDER_KEY='canScopeDesktopMotorOrderV1';
 let motorOrder=[],motorDrag=null,motorPress=null,motorOrderSignature='';
 try{const saved=JSON.parse(localStorage.getItem(MOTOR_ORDER_KEY)||'[]');if(Array.isArray(saved))motorOrder=[...new Set(saved.filter(x=>typeof x==='string'))].slice(0,512)}catch(e){}
 // Renaming or retuning a motor keeps its place; only its CAN identity defines the slot.
 function motorOrderKey(key){try{const c=JSON.parse(key);return JSON.stringify([c.profile,c.id,c.feedbackId??c.master??null,c.canPort===2?2:1])}catch(e){return String(key)}}
 function saveMotorOrder(){
  const visible=[...$('desktopMotors').children].map(b=>b.dataset.orderKey),shown=new Set(visible);let i=0;
  // Keys of motors not shown right now keep their slots; shown ones take the new sequence.
  motorOrder=motorOrder.map(k=>shown.has(k)?visible[i++]:k);
  for(;i<visible.length;i++)motorOrder.push(visible[i]);
  motorOrder=[...new Set(motorOrder)].slice(-512);
  try{localStorage.setItem(MOTOR_ORDER_KEY,JSON.stringify(motorOrder));toast('电机卡片排列已保存')}catch(e){toast('排列保存失败，请重试')}
 }
 function applyMotorOrder(force){
  if(motorDrag)return;
  const box=$('desktopMotors'),buttons=[...cardMap.values()],rank=new Map(motorOrder.map((k,i)=>[k,i])),roster=new Map(buttons.map((b,i)=>[b,i]));
  buttons.sort((a,b)=>(rank.get(a.dataset.orderKey)??1e6+roster.get(a))-(rank.get(b.dataset.orderKey)??1e6+roster.get(b)));
  const signature=JSON.stringify(buttons.map(b=>b.dataset.orderKey));
  if(!force&&signature===motorOrderSignature&&[...box.children].every((b,i)=>b===buttons[i]))return;
  motorOrderSignature=signature;let cursor=box.firstChild;for(const b of buttons){if(b!==cursor)box.insertBefore(b,cursor);cursor=b.nextSibling}
 }
 function animateMotorReflow(change){
  const box=$('desktopMotors'),nodes=[...box.children];
  // Measure from rest: a still-running slide would otherwise stack and jump when it ends.
  for(const b of nodes){b.layoutMotion?.cancel();b.layoutMotion=null}
  const before=new Map(nodes.map(b=>[b,b.getBoundingClientRect()]));change();
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
  for(const b of nodes){if(b===motorDrag?.button)continue;const old=before.get(b),now=b.getBoundingClientRect(),dx=old.left-now.left,dy=old.top-now.top;if(Math.abs(dx)+Math.abs(dy)<1)continue;b.layoutMotion=b.animate([{transform:`translate(${dx}px,${dy}px)`},{transform:'none'}],{duration:160,easing:'ease-out'})}
 }
 function startMotorDrag(press){
  const button=press.button,rect=button.getBoundingClientRect(),ghost=button.cloneNode(true);
  ghost.className='secondary desktop-motor-card desktop-motor-ghost';ghost.removeAttribute('title');ghost.setAttribute('aria-hidden','true');ghost.tabIndex=-1;
  ghost.style.width=rect.width+'px';ghost.style.height=rect.height+'px';document.body.append(ghost);
  motorDrag={button,ghost,pointerId:press.pointerId,offsetX:press.x-rect.left,offsetY:press.y-rect.top,original:[...$('desktopMotors').children]};
  button.classList.add('dragging');moveMotorDrag(press.x,press.y);
 }
 function moveMotorDrag(x,y){
  const d=motorDrag;if(!$('desktopMotors').offsetParent){cancelMotorPress();return} // view hidden, e.g. auto-switched to UART
  d.ghost.style.transform=`translate(${x-d.offsetX}px,${y-d.offsetY}px)`;
  // Hit-test layout boxes, not painted ones: a card still sliding into place must not bounce back.
  const box=$('desktopMotors'),origin=box.getBoundingClientRect(),px=x-origin.left+box.scrollLeft-box.clientLeft,py=y-origin.top+box.scrollTop-box.clientTop;
  const target=[...box.children].find(b=>px>=b.offsetLeft&&px<b.offsetLeft+b.offsetWidth&&py>=b.offsetTop&&py<b.offsetTop+b.offsetHeight);
  if(!target||target===d.button)return;
  const list=[...box.children];animateMotorReflow(()=>box.insertBefore(d.button,list.indexOf(d.button)<list.indexOf(target)?target.nextSibling:target));
 }
 function finishMotorDrag(commit){
  const d=motorDrag;if(!d)return;motorDrag=null;d.ghost.remove();d.button.classList.remove('dragging');
  const box=$('desktopMotors'),changed=[...box.children].some((b,i)=>b!==d.original[i]);
  if(commit&&d.button.isConnected){if(changed)saveMotorOrder()}
  else if(changed){let cursor=box.firstChild;for(const b of d.original){if(!b.isConnected)continue;if(b!==cursor)box.insertBefore(b,cursor);cursor=b.nextSibling}}
  motorOrderSignature='';applyMotorOrder(true);
 }
 function bindMotorCard(button){
  // Track the press on window, not via pointer capture: moving the card in the DOM drops capture.
  button.addEventListener('pointerdown',e=>{if(e.button!==0||motorDrag||(motorPress&&!motorPress.cancelled))return;motorPress={button,pointerId:e.pointerId,x:e.clientX,y:e.clientY,dragged:false}});
  button.addEventListener('click',e=>{if(button.blockClick){e.preventDefault();e.stopImmediatePropagation();button.blockClick=false}},true);
  button.addEventListener('keydown',e=>{
   if(!e.altKey||!/^Arrow(Left|Right|Up|Down)$/.test(e.key)||motorDrag)return;e.preventDefault();
   const box=$('desktopMotors'),list=[...box.children],i=list.indexOf(button),j=i+(e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:1);
   if(j<0||j>=list.length)return;animateMotorReflow(()=>box.insertBefore(button,j<i?list[j]:list[j].nextSibling));button.focus({preventScroll:true});saveMotorOrder();motorOrderSignature='';
  });
 }
 window.addEventListener('pointermove',e=>{
  const p=motorPress;if(!p||p.pointerId!==e.pointerId||p.cancelled)return;
  if(!p.button.isConnected){cancelMotorPress();return}
  if(!motorDrag){if(Math.hypot(e.clientX-p.x,e.clientY-p.y)<6)return;p.dragged=true;startMotorDrag(p)}
  e.preventDefault();moveMotorDrag(e.clientX,e.clientY);
 });
 // A cancelled press stays recorded until release so the release cannot become a click on the card.
 const endMotorPress=commit=>e=>{const p=motorPress;if(!p||p.pointerId!==e.pointerId)return;motorPress=null;if(p.dragged){p.button.blockClick=true;setTimeout(()=>{p.button.blockClick=false},0);if(!p.cancelled)finishMotorDrag(commit)}};
 function cancelMotorPress(){if(motorPress)motorPress.cancelled=true;finishMotorDrag(false)}
 window.addEventListener('pointerup',endMotorPress(true));window.addEventListener('pointercancel',endMotorPress(false));
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&motorDrag)cancelMotorPress()},true); // Esc keeps propagating: it is also the motor-control stop key.
 window.addEventListener('blur',cancelMotorPress);
 document.addEventListener('visibilitychange',()=>{if(document.hidden)cancelMotorPress()});
 const oldDashboard=window.publishDashboard;
 let lastDesktopEmptyDashboard=false;
 window.publishDashboard=function(){
  if(!watchedMotors.length&&!cardMap.size){
   if(!lastDesktopEmptyDashboard){lastDesktopEmptyDashboard=true;oldDashboard();}
   return;
  }
  lastDesktopEmptyDashboard=false;
  oldDashboard();
  const rows=dashboardSnapshot(),keys=new Set(rows.map(m=>m.key));for(const [key,button] of cardMap)if(!keys.has(key)){if(motorPress?.button===button)motorPress=null;if(motorDrag?.button===button)finishMotorDrag(false);button.remove();cardMap.delete(key)}for(const m of rows){let button=cardMap.get(m.key);if(!button){button=document.createElement('button');button.className='secondary desktop-motor-card';button.onclick=()=>dashboardOpen(m.key);button.dataset.orderKey=motorOrderKey(m.key);bindMotorCard(button);cardMap.set(m.key,button);$('desktopMotors').append(button)}const temperature=Number.isFinite(m.temperature)&&m.temperatureAge<2000?m.temperature+' °C':'—',online=m.connectionStatus==='online'&&m.statusAge<3000;const cardText=rawI18n(m.name)+' · '+m.id+'\nRX '+m.feedbackId+' · '+(connected?(online?'反馈在线':m.connectionStatus==='offline'||m.statusAge>=3000?'反馈超时':'等待反馈'):'未连接')+' · 温度 '+temperature;setFrameText(button,plainI18n(cardText));keepI18n(button,cardText);button.title=m.model+'；点击查看参数与曲线，拖动调整顺序';}applyMotorOrder(false);
 };
 publishDashboard();
 const panel=document.createElement('section');panel.className='panel desktop-send';
 panel.innerHTML='<h3>手动发送 CAN 帧</h3><p class="hint">按通道发送 · 经典 CAN / CAN FD · 标准帧 / 扩展帧 · 数据帧 / 远程帧</p><div class="form-grid"><div class="field"><label for="sendChannel">通道</label><select id="sendChannel"><option value="1">CAN1</option><option value="2">CAN2</option></select></div><div class="field"><label for="sendId">CAN ID（十六进制）</label><input class="mono" id="sendId" value="123" maxlength="8" autocomplete="off" spellcheck="false"></div><div class="field"><label for="sendFormat">帧格式</label><select id="sendFormat"><option value="std">标准帧</option><option value="ext">扩展帧</option></select></div><div class="field"><label for="sendKind">帧类型</label><select id="sendKind"><option value="data">数据帧</option><option value="rtr">远程帧</option></select></div><div class="field"><label for="sendProtocol">协议</label><select id="sendProtocol"><option value="classic">经典 CAN</option><option value="fd" disabled>CAN FD</option></select></div><div class="field"><label for="sendDlc">DLC（FD 映射长度）</label><input id="sendDlc" type="number" min="0" max="8" value="8"></div></div><div class="checkbox-row"><label class="checkbox-option"><input type="checkbox" class="ios-switch" id="sendBrs" disabled> BRS（FD 加速）</label><label class="checkbox-option"><input type="checkbox" class="ios-switch" id="sendEsi" disabled> ESI（FD 错误状态）</label></div><div class="field"><label for="sendData">数据（空格分隔的十六进制字节）</label><input class="mono" id="sendData" value="00 00 00 00 00 00 00 00" maxlength="191" autocomplete="off" spellcheck="false"></div><button class="primary" id="sendOnce">发送一次</button><p class="hint" id="sendCapabilityHint"></p><p class="hint">FD 支持 0–8、12、16、20、24、32、48、64 字节；提交成功后继续等待 CAN 结果，超时显示结果未知且不自动重发。</p><div class="desktop-result" id="sendResult" role="status"></div>';
 $('view-live').append(panel);
 const syncDesktopSegCh=typeof createIosSegmented==='function'?createIosSegmented($('sendChannel'),'通道'):(()=>{});
 const syncDesktopSegProto=typeof createIosSegmented==='function'?createIosSegmented($('sendProtocol'),'协议'):(()=>{});
 function desktopFdSupportedForChannel(ch){
  return !!(connected&&window.deviceFdSupported&&(!window.deviceFdChannels||(window.deviceFdChannels&(1<<(ch-1)))));
 }
 function syncDesktopSenderState(){
  const ch=Number($('sendChannel').value)||1;
  const fdCapable=desktopFdSupportedForChannel(ch);
  const fdOpt=$('sendProtocol').querySelector('option[value="fd"]');
  if(fdOpt)fdOpt.disabled=!fdCapable;
  if(!fdCapable&&$('sendProtocol').value==='fd')$('sendProtocol').value='classic';
  const fd=$('sendProtocol').value==='fd'&&fdCapable;
  if(!fd){
   $('sendBrs').checked=false;$('sendBrs').disabled=true;
   $('sendEsi').checked=false;$('sendEsi').disabled=true;
   $('sendDlc').max='8';
   if(Number($('sendDlc').value)>8)$('sendDlc').value='8';
  }else{
   $('sendBrs').disabled=false;$('sendEsi').disabled=false;
   $('sendDlc').max='15';
  }
  const rtrOpt=$('sendKind').querySelector('option[value="rtr"]');
  if(rtrOpt)rtrOpt.disabled=fd;
  if(fd&&$('sendKind').value==='rtr')$('sendKind').value='data';
  const remote=$('sendKind').value==='rtr';
  $('sendData').disabled=remote;
  const placeholder=remote?'远程帧无数据字段（DLC 独立保留）':'例如 00 00 00 00 00 00 00 00（DLC=0 可留空）';
  if($('sendData').placeholder!==placeholder)$('sendData').placeholder=placeholder;
  setFrameText($('sendCapabilityHint'),!connected?'连接设备并收到 type28 身份报告（fd_supported=1）后可选 CAN FD；经典 CAN 自动清除并禁用 BRS/ESI。':fdCapable?'CAN'+ch+' 已报告支持 CAN FD；经典模式自动清除并禁用 BRS/ESI。':'CAN'+ch+' 未报告 CAN FD 能力（fd_supported=0 或尚未收到身份报告），仅可选经典 CAN；BRS/ESI 已禁用。');
  syncDesktopSegCh();syncDesktopSegProto();
 }
 $('sendChannel').onchange=syncDesktopSenderState;
 $('sendKind').onchange=syncDesktopSenderState;
 $('sendProtocol').onchange=syncDesktopSenderState;
 window.manualSenderIdentityChanged=syncDesktopSenderState;
 syncDesktopSenderState();
 $('sendOnce').onclick=()=>{try{if(!connected)throw Error('请先连接设备');if(window.uartMode)throw Error('请先在设备设置切回 CAN');const channel=Number($('sendChannel').value);const id=$('sendId').value.trim().replace(/^0x/i,''),raw=$('sendData').value.trim(),extended=$('sendFormat').value==='ext',remote=$('sendKind').value==='rtr',fd=$('sendProtocol').value==='fd',dlcText=$('sendDlc').value.trim(),dlc=dlcText===''?NaN:Number(dlcText);if(fd&&!desktopFdSupportedForChannel(channel))throw Error('设备未报告 CAN'+channel+' 的 CAN FD 能力（fd_supported=1）');if(!/^[0-9a-f]{1,8}$/i.test(id))throw Error('请输入十六进制 CAN ID');const idVal=parseInt(id,16);if(!Number.isInteger(idVal)||idVal<0||idVal>(extended?0x1fffffff:0x7ff))throw Error(extended?'扩展帧 CAN ID 范围为 0x00000000–0x1FFFFFFF':'标准帧 CAN ID 范围为 0x000–0x7FF（发送扩展 ID 请先切换为扩展帧）');if(!remote&&raw&&!/^[0-9a-f]{2}(\s+[0-9a-f]{2})*$/i.test(raw))throw Error('数据须为两位十六进制字节，以空格分隔');const data=remote?[]:raw?raw.split(/\s+/).map(x=>parseInt(x,16)):[];const lengths=fd?[0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64]:[0,1,2,3,4,5,6,7,8];if(!Number.isInteger(dlc)||dlc<0||dlc>=lengths.length||(fd&&remote&&dlc!==0)||(!remote&&data.length!==lengths[dlc]))throw Error('DLC 与数据长度不一致');invoke('manual',{identifier:idVal,data,extended,remote,dlc,channel,fd,brs:fd?$('sendBrs').checked:false,esi:fd?$('sendEsi').checked:false})}catch(e){toast(e.message)}};
 // Keep one current result per request rather than leaving its old waiting line.
 const manualResultRows=new Map();
 function showManualResult(result){
  const key=String(result.token),pending=result.status==='等待 CAN 发送结果';
  let line=manualResultRows.get(key);
  // A fresh submission may reuse a token after its earlier request completed.
  if(line&&pending){line.remove();manualResultRows.delete(key);line=null;}
  if(!line){line=document.createElement('div');line.className='manual-result';line.dataset.token=key;manualResultRows.set(key,line);}
  // A frame the device flushed on a motor stop never reached the bus: neutral, not a failure.
  line.dataset.state=pending?'pending':result.status.startsWith('CAN 发送成功')?'success':result.status.startsWith('已取消')?'cancelled':result.status.includes('未知')?'unknown':'failed';
  line.textContent=new Date().toLocaleTimeString()+' #'+result.token+' '+result.status;
  $('sendResult').prepend(line);
  while($('sendResult').children.length>40){const old=$('sendResult').lastChild;manualResultRows.delete(old.dataset.token);old.remove();}
 }
 // Desktop UART owns the complete transfer in Python, one physical ACK at a time.
 let uartRequest=0,uartActive=null;
 function uartControls(){if(uartActive){$('uartSend').disabled=true;$('uartCancel').hidden=false;}}
 $('uartSend').onclick=()=>{
  if($('uartSend').disabled||uartActive)return;
  try{
   const value=$('uartInput').value,hex=value.replace(/\s/g,'');let data;
   if($('uartFormat').value==='hex'){
    if(!hex||hex.length%2||!/^[0-9a-f]+$/i.test(hex))throw Error('请输入完整的十六进制字节，例如 01 02 FF');
    data=Uint8Array.from(hex.match(/../g),v=>parseInt(v,16));
   }else data=new TextEncoder().encode(value);
   const ending=$('uartEnding').value,tail=ending==='lf'?[10]:ending==='crlf'?[13,10]:[];
   data=Uint8Array.from([...data,...tail]);
   if(!data.length||data.length>4096)throw Error('发送长度须为 1–4096 字节');
   uartRequest=uartRequest%0x7fffffff+1;uartActive=uartRequest;
   $('uartResult').textContent='正在发送…';uartControls();invoke('uartSend',uartActive,hexOf(data));
  }catch(e){$('uartResult').textContent=e.message;}
 };
 $('uartCancel').onclick=()=>{if(uartActive){invoke('uartCancel',uartActive);$('uartResult').textContent='正在停止后续发送，等待已提交分段的结果…';}};
 const original=window.onNative;
 // Desktop theme changes forward once via the existing bridge; incoming native
 // broadcasts apply locally via applyAppTheme without calling setTheme back.
 if(typeof window.applyAppTheme==='function'){
  window.setAppTheme=function(mode){
   const next=window.applyAppTheme(mode,{force:true,persist:true});
   if(native()&&typeof native().setTheme==='function'){
    try{invoke('setTheme',next);}catch(e){}
   }
   return next;
  };
 }
 if(typeof window.applyAppAccent==='function'){
  window.setAppAccent=function(value){
   const next=window.applyAppAccent(value,{persist:true});
   try{invoke('setThemeAccent',next);}catch(e){}
   return next;
  };
 }
 if(typeof window.applyAppAppearance==='function'){
  // Appearance is stored by the desktop shell and pushed to every channel tab.
  window.setAppAppearance=function(partial){
   // Same as the shared page: a 深色背景 picked in a light interface switches the interface to 深色 first.
   if(typeof window.followDarkSurfacePick==='function')window.followDarkSurfacePick(partial);
   const next=window.applyAppAppearance(Object.assign({},window.getAppAppearance(),partial),{persist:true});
   try{invoke('setThemeAppearance',JSON.stringify(next));}catch(e){}
   return next;
  };
 }
 const desktopCsvButton=$('desktopCsv');
 let lastDesktopCsvUart=null;
 function syncDesktopCsvButton(){
  const isUart=!!window.uartMode;
  if(isUart===lastDesktopCsvUart)return;
  lastDesktopCsvUart=isUart;
  desktopCsvButton.disabled=isUart;
  desktopCsvButton.title=isUart?'CSV 导出适用于 CAN 帧记录':'';
 }
 syncDesktopCsvButton();
 window.onNative=(type,d)=>{
  if(type==='packets'){
   original(type,d);
   if(d&&d.uartTx&&d.uartTx.id===uartActive){
    const t=d.uartTx;
    $('uartResult').textContent=t.message?`已确认 ${t.confirmed} 字节；${t.message}。外部单片机是否处理成功需由其协议确认。`:`已确认输出 ${t.confirmed} / ${t.total} 字节`;
    if(t.done){uartActive=null;uartRefreshControls();}
   }
   if(uartActive)uartControls();
   syncDesktopCsvButton();
   return;
  }
  if(type==='theme'){
   if(typeof window.applyAppTheme==='function')window.applyAppTheme(typeof d==='string'?d:d&&d.mode);
   return;
  }
  if(type==='themeAccent'){
   if(typeof window.applyAppAccent==='function')window.applyAppAccent(typeof d==='string'?d:d&&d.accent,{persist:false});
   return;
  }
  if(type==='themeAppearance'){
   if(typeof window.applyAppAppearance==='function')window.applyAppAppearance(d,{persist:false});
   return;
  }
  if(type==='language'){
   if(typeof window.applyAppLanguage==='function'&&d)window.applyAppLanguage(d.pref,d.system);
   return;
  }
  if(type==='queryMetrics'){
   const m=watchedMotors.find(m=>JSON.stringify(m.config)===d.key);
   if(connected&&m&&m.polling&&!m.queryPending&&m.config.pollHz===d.requested){m.queryMessage=d.message;refreshWatchedMotors()}
   return;
  }
  if(type==='state'){lastDesktopEmptyDashboard=false;if(uartActive)$('uartResult').textContent='连接状态改变；已提交分段结果未知，未自动重发';uartActive=null;}
  if(type==='manualResult')showManualResult(d);else original(type,d);
  if(d&&d.uartTx&&d.uartTx.id===uartActive){const t=d.uartTx;
   $('uartResult').textContent=t.message?`已确认 ${t.confirmed} 字节；${t.message}。外部单片机是否处理成功需由其协议确认。`:`已确认输出 ${t.confirmed} / ${t.total} 字节`;
   if(t.done){uartActive=null;uartRefreshControls();}
  }
  if(type==='networkMode'||type==='state')refreshUsbChooser();
  if(type==='state')syncDesktopSenderState();
  if(uartActive)uartControls();
  syncDesktopCsvButton();
 };
 // App lifecycle copy differs on desktop: minimizing does not disconnect.
 document.querySelectorAll('.protocol').forEach(p=>{const head=document.createElement('b');head.textContent='Wireless CAN Analyzer v2';p.replaceChildren(head,' · ESP32-C5 · ESP-IDF 6.0.2',document.createElement('br'),'CAN Scope Desktop '+version+' · 本地运行 · 关闭窗口断开连接；最小化继续监控。')});
})();
