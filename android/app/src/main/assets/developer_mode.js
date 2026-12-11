// Android developer mode: motor control behind a native risk dialog. The same
// page also runs in the desktop app, which injects its own motor_control.js, so
// this script stays out of the way there. Native code validates every frame
// again, and the device guard (0x24) stops the motor once heartbeats stop.
(() => {
 if(window.qt&&window.qt.webChannelTransport)return;
 let developer=false,armed=false,armedKey='',pendingKey='',keepalive=0,removed=false;
 const KEEPALIVE_MS=250;
 const DJI_CONTROL={c620:16384,c610:10000,gm6020:25000}; // GM6020: voltage mode, manual v1.4 range
 const DM_CONTROL_MODES={mit:'MIT',posvel:'位置速度',velocity:'速度'};
 const send=request=>invoke('motorControl',JSON.stringify(request));

 const settings=document.createElement('section');settings.className='panel';settings.id='androidDeveloperPanel';
 settings.innerHTML='<h3>开发者模式</h3><label class="checkbox-option" style="display:flex;margin:10px 0"><input type="checkbox" class="ios-switch" id="androidDeveloperSwitch">允许通过分析仪向电机发送控制指令</label><p class="hint">开启前会弹出风险提示并需要确认。开启后在「电机」页可接管已添加的达妙（MIT / 位置速度 / 速度模式）或大疆（C620 / C610 / GM6020）电机。断开连接、App 进入后台或页面无响应时会发送停止 / 失能指令；设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。App 每次启动都默认关闭。</p>';
 const protocol=$('view-app-settings').querySelector('.protocol');protocol.before(settings);
 $('androidDeveloperSwitch').onchange=event=>{
  const wanted=event.target.checked;event.target.checked=developer; // the native dialog decides
  invoke('setDeveloperMode',wanted);
 };

 const panel=document.createElement('section');panel.className='panel';panel.id='androidMotorPanel';panel.hidden=true;panel.style.marginBottom='16px';
 panel.innerHTML='<h3>电机控制 · 开发者模式</h3><p class="hint" style="color:var(--red)">电机可能突然转动：请固定电机与负载、远离人员，并确保可随时断电。点「停止 / 失能」立即发送停止 / 失能指令。</p>'+
  '<div class="form-grid"><div class="field"><label for="androidMotorTarget">控制对象</label><select id="androidMotorTarget"></select></div><div class="field"><label for="androidMotorRate">发送方式</label><select id="androidMotorRate"><option value="0">单次发送</option><option value="20">持续 20 Hz</option><option value="50" selected>持续 50 Hz</option><option value="100">持续 100 Hz</option></select></div></div>'+
  '<div class="form-grid" id="androidMotorFields"></div>'+
  '<div class="quick-grid"><button type="button" class="primary" id="androidMotorArm">接管并使能</button><button type="button" class="secondary" id="androidMotorSend" disabled>发送给定</button><button type="button" class="secondary" id="androidMotorClear" disabled>清除错误</button><button type="button" class="secondary" id="androidMotorZero" disabled>设当前位置为零点</button></div>'+
  '<button type="button" class="danger wide" id="androidMotorStop" style="margin-top:10px;width:100%;min-height:48px;border:0;border-radius:var(--ios-radius-sm);font-weight:700" disabled>停止 / 失能</button>'+
  '<p class="hint" id="androidMotorNote"></p><div class="desktop-result" id="androidMotorStatus" role="status" style="max-height:150px;overflow:auto;font-size:12px"></div>';
 $('view-motor').prepend(panel);

 function controllable(config){
  const p=Motors.profiles[config.profile];if(!p)return false;
  return p.family==='dm'?!!DM_CONTROL_MODES[config.mode]:!!DJI_CONTROL[config.profile];
 }
 function selectedMotor(){const key=$('androidMotorTarget').value;return watchedMotors.find(m=>JSON.stringify(m.config)===key)||null}
 function field(id,label,value,step){return '<div class="field"><label for="'+id+'">'+label+'</label><input id="'+id+'" type="number" inputmode="decimal" step="'+step+'" value="'+value+'"></div>'}
 function renderFields(){
  const m=selectedMotor(),c=m&&m.config,box=$('androidMotorFields');
  if(!c){box.innerHTML='';$('androidMotorNote').textContent='请先在下方添加达妙或大疆电机；IMU、GM3510 和力位混合模式不支持控制。';return}
  const p=Motors.profiles[c.profile];
  if(p.family==='dji'){
   const limit=DJI_CONTROL[c.profile];
   box.innerHTML=field('amRaw',(p.unit||'给定 raw').replace(/[&<>"]/g,'')+'（±'+limit+'）',0,1);
   $('androidMotorNote').textContent='CAN'+c.canPort+' · 组 ID 0x'+(c.id<=4?p.groups[0]:p.groups[1]).toString(16).toUpperCase()+'，同组其他电机给定为 0；停止 = 整组发送 0（零给定，不代表转子已停转）。'+(c.profile==='gm6020'?' 仅支持电压模式（±25000，手册 v1.4），电流模式未提供。':'');
  }else{
   const l=c.limits,mode=c.mode;
   let html='';
   if(mode==='mit')html=field('amP','位置 rad（±'+l.p+'）',0,0.01)+field('amV','速度 rad/s（±'+l.v+'）',0,0.01)+field('amKp','Kp（0–500）',0,0.1)+field('amKd','Kd（0–5）',0,0.01)+field('amT','扭矩 N·m（±'+l.t+'）',0,0.01);
   else if(mode==='posvel')html=field('amP','位置 rad（±'+l.p+'）',0,0.01)+field('amV','速度上限 rad/s（0–'+l.v+'）',1,0.01);
   else html=field('amV','速度 rad/s（±'+l.v+'）',0,0.01);
   box.innerHTML=html;
   $('androidMotorNote').textContent='CAN'+c.canPort+' · '+DM_CONTROL_MODES[mode]+'模式 · 控制 ID 0x'+(c.id+Motors.modes[mode].offset).toString(16).toUpperCase().padStart(3,'0')+'；接管时发送使能，停止 = 失能（FF×7 FD）。特殊指令按达妙官方 STM32 例程发往模式偏移 ID；驱动器内的控制模式需与此一致，只认基础 ID 的旧驱动固件请勿使用。';
  }
 }
 function refreshTargets(){
  const select=$('androidMotorTarget'),previous=select.value;
  const rows=watchedMotors.filter(m=>controllable(m.config));
  const options=rows.map(m=>{const c=m.config,p=Motors.profiles[c.profile];return [JSON.stringify(c),(c.name||p.name)+' · ID '+c.id+' · CAN'+c.canPort+(p.family==='dm'?' · '+DM_CONTROL_MODES[c.mode]:'')]});
  const signature=JSON.stringify(options);
  if(select.dataset.signature!==signature){
   select.dataset.signature=signature;
   select.replaceChildren(...options.map(([value,label])=>new Option(label,value)));
   if(options.some(([value])=>value===previous))select.value=previous;
   renderFields();
  }
  // A changed or removed motor configuration ends control of the old one.
  if((armed&&!options.some(([value])=>value===armedKey))||(pendingKey&&!options.some(([value])=>value===pendingKey)))stop();
 }
 function values(){
  const v={};
  for(const [key,id] of [['raw','amRaw'],['p','amP'],['v','amV'],['kp','amKp'],['kd','amKd'],['t','amT']]){
   const el=$(id);if(!el)continue;
   if(String(el.value).trim()==='')throw Error('请输入有效数字');
   v[key]=Number(el.value);if(!Number.isFinite(v[key]))throw Error('请输入有效数字');
  }
  return v;
 }
 function syncControls(){
  const m=selectedMotor(),dm=m&&Motors.profiles[m.config.profile].family==='dm';
  // Setpoints carry only values: the native session sends them to the motor it
  // armed, so they are enabled only while that motor is the one shown here.
  const controlling=armed&&!!m&&JSON.stringify(m.config)===armedKey;
  panel.hidden=!developer;
  $('androidMotorArm').disabled=!developer||!connected||!m||armed||!!pendingKey;
  $('androidMotorSend').disabled=!controlling;
  $('androidMotorClear').disabled=!controlling||!dm;$('androidMotorZero').disabled=!controlling||!dm;
  $('androidMotorStop').disabled=!armed&&!pendingKey;
  $('androidMotorTarget').disabled=armed||!!pendingKey;
  $('androidMotorArm').textContent=m&&!dm?'接管':'接管并使能';
 }
 function status(text,state){
  const line=document.createElement('div');line.className='manual-result';line.dataset.state=state||'pending';
  line.textContent=new Date().toLocaleTimeString()+' '+text;$('androidMotorStatus').prepend(line);
  while($('androidMotorStatus').children.length>20)$('androidMotorStatus').lastChild.remove();
 }
 function setArmed(value){
  armed=value;clearInterval(keepalive);keepalive=0;
  if(armed)keepalive=setInterval(()=>send({op:'keepalive'}),KEEPALIVE_MS);
  else armedKey='';
  if(armed)pendingKey='';
  syncControls();
 }
 function stop(){if(armed||keepalive||pendingKey)send({op:'stop'})}
 // Show the motor the native session actually controls.
 function showTarget(key){const select=$('androidMotorTarget');if(key&&select.value!==key&&[...select.options].some(o=>o.value===key)){select.value=key;renderFields()}}
 window.androidMotorStop=stop;
 // Shared visual control (motor_visual_control.js) talks to the same native session.
 window.motorControlSend=send;
 const share=(type,detail)=>window.dispatchEvent(new CustomEvent(type,{detail}));
 // The desktop app's own panel owns developer mode there; remove this copy.
 function desktopOwns(){
  if(removed||!$('motorControlPanel'))return removed;
  removed=true;setArmed(false);settings.remove();panel.remove();return true;
 }

 $('androidMotorTarget').onchange=()=>{renderFields();syncControls()};
 $('androidMotorArm').onclick=()=>{
  const m=selectedMotor();if(!m)return toast('请选择要控制的电机');
  pendingKey=JSON.stringify(m.config);
  syncControls(); // the target stays locked until the device answers
  send({op:'arm',key:pendingKey,target:m.config});
 };
 $('androidMotorSend').onclick=()=>{try{send({op:'setpoint',values:values(),hz:Number($('androidMotorRate').value)})}catch(e){toast(e.message)}};
 $('androidMotorClear').onclick=()=>send({op:'action',action:'clearError'});
 $('androidMotorZero').onclick=()=>{if(confirm('将电机当前位置设为零点？部分驱动器会把零点写入存储。'))send({op:'action',action:'setZero'})};
 $('androidMotorStop').onclick=stop;
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&armed&&!removed){event.preventDefault();stop()}},true);
 window.addEventListener('pagehide',()=>{if(!removed)stop()});

 const previousNative=window.onNative;
 window.onNative=function(type,d){
  if(!desktopOwns()){
   if(type==='developerMode'){
    developer=!!(d&&d.enabled);$('androidDeveloperSwitch').checked=developer;
    if(!developer){pendingKey='';setArmed(false)}
    refreshTargets();syncControls();share('developermode',{enabled:developer});return;
   }
   if(type==='motorControl'){
    d=d||{};
    if(d.pending){status(d.message||'','pending');syncControls();share('motorcontrol',d);return}
    // A report about an earlier stop must not unlock an arm still in progress.
    if(d.idle||(d.attempt&&d.attempt===pendingKey))pendingKey='';
    setArmed(!!d.armed);if(d.armed&&d.key){armedKey=d.key;showTarget(d.key);syncControls()}
    status(d.message||'',d.info?(d.stopFailed?'failed':'unknown'):d.armed?'success':d.tripped||d.stopSent===false?'failed':'unknown');
    if(d.toast)toast(d.message);
    share('motorcontrol',d);
    return;
   }
  }
  const result=previousNative.apply(this,arguments);
  if(type==='state'&&!removed){if(!connected){pendingKey='';if(armed)setArmed(false)}syncControls()}
  return result;
 };
 const previousRender=window.renderWatchedMotors;
 if(typeof previousRender==='function')window.renderWatchedMotors=function(){const r=previousRender.apply(this,arguments);if(!removed){refreshTargets();syncControls()}return r};
 setInterval(()=>{if(!desktopOwns()&&developer){refreshTargets();syncControls()}},1000);
 refreshTargets();syncControls();
})();
