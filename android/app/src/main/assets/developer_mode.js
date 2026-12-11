// Android developer mode: the switch (behind a native risk dialog) and the
// native motor-control session. Control itself lives in the motor detail
// page's 开发者模式 tab (motor_visual_control.js), which owns arm, setpoints
// and keepalive. The same page also runs in the desktop app, which injects its
// own motor_control.js, so this script stays out of the way there. Native code
// validates every frame again, and the device guard (0x24) stops the motor once
// heartbeats stop.
(() => {
 if(window.qt&&window.qt.webChannelTransport)return;
 let developer=false,armed=false,armedKey='',removed=false;
 const send=request=>invoke('motorControl',JSON.stringify(request));

 const settings=document.createElement('section');settings.className='panel';settings.id='androidDeveloperPanel';
 settings.innerHTML='<h3>开发者模式</h3><label class="checkbox-option" style="display:flex;margin:10px 0"><input type="checkbox" class="ios-switch" id="androidDeveloperSwitch">允许通过分析仪向电机发送控制指令</label><p class="hint">开启前会弹出风险提示并需要确认。开启后，从首页点进已添加的达妙或大疆（C620 / C610 / GM6020）电机，在详情页「开发者模式」标签里控制。断开连接、App 进入后台或页面无响应时会发送停止 / 失能指令；设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。App 每次启动都默认关闭。</p>';
 const protocol=$('view-app-settings').querySelector('.protocol');protocol.before(settings);
 $('androidDeveloperSwitch').onchange=event=>{
  const wanted=event.target.checked;event.target.checked=developer; // the native dialog decides
  invoke('setDeveloperMode',wanted);
 };

 // Backstop for the native session, whoever armed it.
 function stop(){if(armed)send({op:'stop'})}
 window.androidMotorStop=stop;
 // Visual control (motor_visual_control.js) talks to the native session through this.
 window.motorControlSend=send;
 const share=(type,detail)=>window.dispatchEvent(new CustomEvent(type,{detail}));
 // The desktop app's motor_control.js owns developer mode there; remove this copy.
 function desktopOwns(){
  if(removed||!window.desktopDeveloperMode)return removed;
  removed=true;armed=false;settings.remove();return true;
 }

 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&armed&&!removed){event.preventDefault();stop()}},true);
 window.addEventListener('pagehide',()=>{if(!removed)stop()});

 const previousNative=window.onNative;
 window.onNative=function(type,d){
  if(!desktopOwns()){
   if(type==='developerMode'){
    developer=!!(d&&d.enabled);$('androidDeveloperSwitch').checked=developer;
    if(!developer){stop();armed=false;armedKey=''}
    share('developermode',{enabled:developer});return;
   }
   if(type==='motorControl'){
    d=d||{};
    if(!d.pending&&!d.info){armed=!!d.armed;armedKey=armed&&d.key?d.key:armed?armedKey:''}
    if(d.toast)toast(d.message);
    share('motorcontrol',d);
    return;
   }
  }
  const result=previousNative.apply(this,arguments);
  if(type==='state'&&!removed&&!connected)armed=false;
  return result;
 };
 // A changed or removed motor configuration ends control of the old one.
 const previousRender=window.renderWatchedMotors;
 if(typeof previousRender==='function')window.renderWatchedMotors=function(){
  const r=previousRender.apply(this,arguments);
  if(!removed&&armed&&armedKey&&!watchedMotors.some(m=>JSON.stringify(m.config)===armedKey))stop();
  return r;
 };
})();
