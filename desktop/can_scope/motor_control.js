// Desktop-only developer mode: the switch (behind a native risk warning) and
// the native motor-control session. Control itself lives in the motor detail
// page's 开发者模式 tab (motor_visual_control.js), which owns arm, setpoints and
// keepalive. Python validates every frame again; the device guard stops the
// motor when heartbeats stop.
(() => {
 let developer=false,armed=false,armedKey='';
 window.desktopDeveloperMode=true; // the shared Android copy steps aside

 const settings=document.createElement('section');settings.className='panel';settings.id='developerModePanel';
 settings.innerHTML='<h3>开发者模式</h3><label class="checkbox-option" style="display:flex;margin:10px 0"><input type="checkbox" class="ios-switch" id="developerModeSwitch">允许通过分析仪向电机发送控制指令</label><p class="hint">开启前会弹出风险提示并需要确认。开启后，从首页点进已添加的达妙或大疆（C620 / C610 / GM6020）电机，在详情页「开发者模式」标签里控制。断开连接、关闭程序或界面无响应时上位机会发送停止 / 失能指令；设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。程序每次启动都默认关闭。</p>';
 const protocol=$('view-app-settings').querySelector('.protocol');protocol.before(settings);
 $('developerModeSwitch').onchange=event=>{
  const wanted=event.target.checked;event.target.checked=developer; // the native dialog decides
  invoke('setDeveloperMode',wanted);
 };

 // Backstop for the native session, whoever armed it.
 function stop(){if(armed)invoke('motorControl',{op:'stop'})}
 window.motorControlStop=stop;
 // Visual control (motor_visual_control.js) talks to the native session through this.
 window.motorControlSend=request=>invoke('motorControl',request);
 const share=(type,detail)=>window.dispatchEvent(new CustomEvent(type,{detail}));
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&armed){event.preventDefault();stop()}},true);
 window.addEventListener('pagehide',stop);

 const previousNative=window.onNative;
 window.onNative=function(type,d){
  if(type==='developerMode'){
   developer=!!d.enabled;$('developerModeSwitch').checked=developer;
   if(!developer){stop();armed=false;armedKey=''}
   share('developermode',{enabled:developer});return;
  }
  if(type==='motorControl'){
   d=d||{};
   if(!d.pending&&!d.info){armed=!!d.armed;armedKey=armed&&d.key?d.key:armed?armedKey:''}
   if((d.info&&d.stopFailed)||d.tripped)toast(d.message);
   share('motorcontrol',d);
   return;
  }
  const result=previousNative.apply(this,arguments);
  if(type==='state'&&!connected)armed=false;
  return result;
 };
 // A changed or removed motor configuration ends control of the old one.
 const previousRender=window.renderWatchedMotors;
 if(typeof previousRender==='function')window.renderWatchedMotors=function(){
  const r=previousRender.apply(this,arguments);
  if(armed&&armedKey&&!watchedMotors.some(m=>JSON.stringify(m.config)===armedKey))stop();
  return r;
 };
})();
