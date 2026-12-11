// Desktop-only developer mode: motor control behind a native risk warning.
// Python validates every frame again; the device guard stops the motor when
// heartbeats stop. Shared Android assets remain unchanged.
(() => {
 let developer=false,armed=false,armedKey='',keepalive=0;
 const MOTOR_CONTROL_KEEPALIVE_MS=250;
 const DJI_CONTROL={c620:16384,c610:10000,gm6020:25000}; // GM6020: voltage mode, manual v1.4 range
 const DM_CONTROL_MODES={mit:'MIT',posvel:'位置速度',velocity:'速度'};
 const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

 const settings=document.createElement('section');settings.className='panel';settings.id='developerModePanel';
 settings.innerHTML='<h3>开发者模式</h3><label class="checkbox-option" style="display:flex;margin:10px 0"><input type="checkbox" class="ios-switch" id="developerModeSwitch">允许通过分析仪向电机发送控制指令</label><p class="hint">开启前会弹出风险提示并需要确认。开启后在「电机」页可接管已添加的达妙（MIT / 位置速度 / 速度模式）或大疆（C620 / C610 / GM6020）电机。断开连接、关闭程序或界面无响应时上位机会发送停止 / 失能指令；设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。程序每次启动都默认关闭。</p>';
 const protocol=$('view-app-settings').querySelector('.protocol');protocol.before(settings);
 $('developerModeSwitch').onchange=event=>{
  const wanted=event.target.checked;event.target.checked=developer; // the native dialog decides
  invoke('setDeveloperMode',wanted);
 };

 const panel=document.createElement('section');panel.className='panel';panel.id='motorControlPanel';panel.hidden=true;
 panel.innerHTML='<h3>电机控制 · 开发者模式</h3><p class="hint" style="color:var(--red)">电机可能突然转动：请固定电机与负载、远离人员，并确保可随时断电。按 Esc 或「停止」立即发送停止 / 失能指令。</p>'+
  '<div class="form-grid"><div class="field"><label for="motorControlTarget">控制对象</label><select id="motorControlTarget"></select></div><div class="field"><label for="motorControlRate">发送方式</label><select id="motorControlRate"><option value="0">单次发送</option><option value="20">持续 20 Hz</option><option value="50" selected>持续 50 Hz</option><option value="100">持续 100 Hz</option></select></div></div>'+
  '<div class="form-grid" id="motorControlFields"></div>'+
  '<div class="config-actions" style="display:flex;flex-wrap:wrap;gap:8px;margin-top:16px"><button type="button" class="primary" id="motorControlArm">接管并使能</button><button type="button" class="secondary" id="motorControlSend" disabled>发送给定</button><button type="button" class="secondary" id="motorControlClear" disabled>清除错误</button><button type="button" class="secondary" id="motorControlZero" disabled>设当前位置为零点</button><button type="button" class="danger" id="motorControlStop" style="padding:11px 20px;font-weight:700">停止 / 失能</button></div>'+
  '<p class="hint" id="motorControlNote"></p><div class="desktop-result" id="motorControlStatus" role="status"></div>';
 $('view-motor').prepend(panel);

 function controllable(config){
  const p=Motors.profiles[config.profile];if(!p)return false;
  return p.family==='dm'?!!DM_CONTROL_MODES[config.mode]:!!DJI_CONTROL[config.profile];
 }
 function selectedMotor(){const key=$('motorControlTarget').value;return watchedMotors.find(m=>JSON.stringify(m.config)===key)||null}
 function field(id,label,value,step){return '<div class="field"><label for="'+id+'">'+label+'</label><input id="'+id+'" type="number" step="'+step+'" value="'+value+'"></div>'}
 function renderFields(){
  const m=selectedMotor(),c=m&&m.config,box=$('motorControlFields');
  if(!c){box.innerHTML='';setFrameText($('motorControlNote'),'请先在下方添加达妙或大疆电机；IMU、GM3510 和力位混合模式不支持控制。');return}
  const p=Motors.profiles[c.profile];
  if(p.family==='dji'){
   const limit=DJI_CONTROL[c.profile];
   box.innerHTML=field('mcRaw',esc(p.unit||'给定 raw')+'（±'+limit+'）',0,1);
   setFrameText($('motorControlNote'),'CAN'+c.canPort+' · 组 ID 0x'+(c.id<=4?p.groups[0]:p.groups[1]).toString(16).toUpperCase()+'，同组其他电机给定为 0；停止 = 整组发送 0（零给定，不代表转子已停转）。'+(c.profile==='gm6020'?' 仅支持电压模式（±25000，手册 v1.4），电流模式未提供。':''));
  }else{
   const l=c.limits,mode=c.mode;
   let html='';
   if(mode==='mit')html=field('mcP','位置 rad（±'+l.p+'）',0,0.01)+field('mcV','速度 rad/s（±'+l.v+'）',0,0.01)+field('mcKp','Kp（0–500）',0,0.1)+field('mcKd','Kd（0–5）',0,0.01)+field('mcT','扭矩 N·m（±'+l.t+'）',0,0.01);
   else if(mode==='posvel')html=field('mcP','位置 rad（±'+l.p+'）',0,0.01)+field('mcV','速度上限 rad/s（0–'+l.v+'）',1,0.01);
   else html=field('mcV','速度 rad/s（±'+l.v+'）',0,0.01);
   box.innerHTML=html;
   setFrameText($('motorControlNote'),'CAN'+c.canPort+' · '+DM_CONTROL_MODES[mode]+'模式 · 控制 ID 0x'+(c.id+Motors.modes[mode].offset).toString(16).toUpperCase().padStart(3,'0')+'；接管时发送使能，停止 = 失能（FF×7 FD）。特殊指令按达妙官方 STM32 例程发往模式偏移 ID；驱动器内的控制模式需与此一致，只认基础 ID 的旧驱动固件请勿使用。');
  }
 }
 function refreshTargets(){
  const select=$('motorControlTarget'),previous=select.value;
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
  if(armed&&!options.some(([value])=>value===armedKey))stop();
 }
 function values(){
  const read=id=>{const el=$(id);return el?Number(el.value):undefined};
  const v={};for(const [key,id] of [['raw','mcRaw'],['p','mcP'],['v','mcV'],['kp','mcKp'],['kd','mcKd'],['t','mcT']]){const x=read(id);if(x!==undefined)v[key]=x}
  for(const k in v)if(!Number.isFinite(v[k]))throw Error('请输入有效数字');
  return v;
 }
 function syncControls(){
  const m=selectedMotor(),dm=m&&Motors.profiles[m.config.profile].family==='dm';
  panel.hidden=!developer;
  $('motorControlArm').disabled=!developer||!connected||!m||armed;
  $('motorControlSend').disabled=!armed;
  $('motorControlClear').disabled=!armed||!dm;$('motorControlZero').disabled=!armed||!dm;
  $('motorControlStop').disabled=!armed;
  $('motorControlTarget').disabled=armed;
  $('motorControlArm').textContent=m&&!dm?'接管':'接管并使能';
 }
 function status(text,state){
  const line=document.createElement('div');line.className='manual-result';line.dataset.state=state||'pending';
  line.textContent=new Date().toLocaleTimeString()+' '+text;$('motorControlStatus').prepend(line);
  while($('motorControlStatus').children.length>20)$('motorControlStatus').lastChild.remove();
 }
 function setArmed(value){
  armed=value;clearInterval(keepalive);keepalive=0;
  if(armed)keepalive=setInterval(()=>invoke('motorControl',{op:'keepalive'}),MOTOR_CONTROL_KEEPALIVE_MS);
  else armedKey='';
  syncControls();
 }
 function stop(){if(armed||keepalive)invoke('motorControl',{op:'stop'});}
 window.motorControlStop=stop;
 // Shared visual control (motor_visual_control.js) talks to the same native session.
 window.motorControlSend=request=>invoke('motorControl',request);
 const share=(type,detail)=>window.dispatchEvent(new CustomEvent(type,{detail}));

 $('motorControlTarget').onchange=()=>{renderFields();syncControls()};
 $('motorControlArm').onclick=()=>{
  const m=selectedMotor();if(!m)return toast('请选择要控制的电机');
  armedKey=JSON.stringify(m.config);
  $('motorControlArm').disabled=true;status('正在启用设备端看门狗…');
  invoke('motorControl',{op:'arm',key:armedKey,target:m.config});
 };
 $('motorControlSend').onclick=()=>{try{invoke('motorControl',{op:'setpoint',values:values(),hz:Number($('motorControlRate').value)})}catch(e){toast(e.message)}};
 $('motorControlClear').onclick=()=>invoke('motorControl',{op:'action',action:'clearError'});
 $('motorControlZero').onclick=()=>{if(confirm('将电机当前位置设为零点？部分驱动器会把零点写入存储。'))invoke('motorControl',{op:'action',action:'setZero'})};
 $('motorControlStop').onclick=stop;
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&armed){event.preventDefault();stop()}},true);
 window.addEventListener('pagehide',stop);

 const previousNative=window.onNative;
 window.onNative=function(type,d){
  if(type==='developerMode'){
   developer=!!d.enabled;$('developerModeSwitch').checked=developer;
   if(!developer)setArmed(false);
   refreshTargets();syncControls();share('developermode',{enabled:developer});return;
  }
  if(type==='motorControl'){
   setArmed(!!d.armed);if(d.armed&&d.key)armedKey=d.key;
   status(d.message||'',d.info?(d.stopFailed?'failed':'unknown'):d.armed?'success':d.tripped||d.stopSent===false?'failed':'unknown');
   if(d.info&&d.stopFailed)toast(d.message);
   if(d.tripped)toast(d.message);
   share('motorcontrol',d);
   return;
  }
  const result=previousNative.apply(this,arguments);
  if(type==='state'){if(!connected&&armed)setArmed(false);syncControls()}
  return result;
 };
 const previousRender=window.renderWatchedMotors;
 if(typeof previousRender==='function')window.renderWatchedMotors=function(){const r=previousRender.apply(this,arguments);refreshTargets();syncControls();return r};
 setInterval(()=>{if(developer){refreshTargets();syncControls()}},1000);
 refreshTargets();syncControls();
})();
