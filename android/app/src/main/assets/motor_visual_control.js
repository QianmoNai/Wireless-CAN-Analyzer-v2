// Developer mode: visual control of the motor shown on the detail page (opened
// from its home card). Shared by the desktop app and Android: the platform
// developer-mode scripts own the native session (arm / stop / keepalive) and
// expose window.motorControlSend plus "motorcontrol" / "developermode" events.
//
// Which controls appear depends on the model and, for Damiao, on the drive's
// current control mode read from CTRL_MODE (RID 0x0A): MIT gets torque, speed
// and position (speed and position through the host PID, output as MIT torque),
// velocity mode only speed, position-speed and force-position modes only
// position (force-position also sends a current limit with every frame). DJI C620 / C610
// (current) and GM6020 (voltage) get open-loop output, speed and position
// through the host PID.
//
// Safety: output, speed and travel limits; a large stop button fixed on screen
// (and Esc); every setpoint carries a TTL so the native session stops the motor
// when this loop stops updating; stale feedback, overspeed, travel overrun,
// disconnect, leaving the page or hiding the app all stop the motor. The
// device guard (0x24) still stops it when the host goes silent.
(function(root){
'use strict';
const KIND_NAMES={torque:'力矩',speed:'转速',position:'位置'};
const DM_MODES={1:'mit',2:'posvel',3:'velocity',4:'forcepos'};
const DM_MODE_NAMES={mit:'MIT',posvel:'位置速度',velocity:'速度',forcepos:'力位混合'};
const ABSOLUTE_POSITION_MODES=['posvel','forcepos'];
const DJI_MAX={c620:16384,c610:10000,gm6020:25000};
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));

// What can be controlled, units, hard maxima and conservative defaults.
// driveMode: Damiao control mode name, or null when not known yet.
function spec(config,driveMode){
 const p=root.Motors&&Motors.profiles[config.profile];
 if(!p)return{error:'未知型号'};
 if(p.family==='dji'){
  const max=DJI_MAX[config.profile];
  if(!max)return{error:p.rawAngle?'GM3510 不支持开发者控制':'该型号不支持开发者控制'};
  const gm=config.profile==='gm6020';
  return{family:'dji',kinds:['torque','speed','position'],host:true,outMax:max,outUnit:'raw',
   outLabel:gm?'电压给定':'电流给定',torqueLabel:gm?'电压控制':'电流控制',posUnit:'°',speedUnit:'rpm',period:360,
   speedMax:gm?400:10000,travelMax:gm?3600:360000,degPerUnit:6, // rpm → °/s
   defaults:gm?{outLimit:6000,speedLimit:120,travel:2880,speed:{kp:30,ki:300,kd:0},position:{kp:2,ki:0,kd:0}}
    :{outLimit:config.profile==='c610'?2000:3000,speedLimit:1500,travel:36000,speed:{kp:4,ki:40,kd:0},position:{kp:3,ki:0,kd:0}},
   note:(gm?'GM6020 仅电压模式（±25000）。':'')+'位置为转子多圈角度（相对接管时，减速箱输出轴需按减速比换算）；停止 = 整组发送 0，同组其他电机也会收到 0。'};
 }
 if(p.family!=='dm')return{error:'该设备不支持开发者控制'};
 const l=config.limits;
 if(!l||!(l.p>0&&l.v>0&&l.t>0))return{error:'请先在电机配置中填写 P/V/T 量程'};
 if(!driveMode)return{family:'dm',needMode:true};
 const base={family:'dm',driveMode,outMax:l.t,outUnit:'N·m',outLabel:'扭矩给定',torqueLabel:'力矩控制',posUnit:'rad',speedUnit:'rad/s',
  period:2*l.p,speedMax:l.v,travelMax:2*l.p,degPerUnit:1,pMax:l.p};
 const speedLimit=Math.min(l.v*.2,5),travel=+Math.min(2*l.p,speedLimit*4).toFixed(3),pid={speed:{kp:+(l.t*.02).toFixed(3),ki:+(l.t*.1).toFixed(3),kd:0},position:{kp:4,ki:0,kd:0}};
 if(driveMode==='mit')return{...base,kinds:['torque','speed','position'],host:true,
  defaults:{outLimit:+(l.t*.2).toFixed(3),speedLimit,travel,...pid},
  note:'MIT 模式：转速、位置由上位机 PID 计算，以纯扭矩（Kp = Kd = 0）发送。'};
 if(driveMode==='velocity')return{...base,kinds:['speed'],host:false,
  defaults:{outLimit:l.t,speedLimit,travel,...pid},note:'速度模式：转速由驱动器闭环，上位机只发送限幅、斜坡后的目标转速。'};
 if(driveMode==='posvel')return{...base,kinds:['position'],host:false,
  defaults:{outLimit:l.t,speedLimit:Math.min(l.v*.2,3),travel:3.14,...pid},note:'位置速度模式：位置由驱动器闭环，速度限幅作为帧内速度上限发送。'};
 // Force-position frames carry the speed limit ×100 and the current limit (per
 // unit of the drive's maximum current) ×10000 as u16 0–10000: ≤ 100 rad/s, ≤ 1.
 if(driveMode==='forcepos'){const vMax=Math.min(l.v,100);return{...base,kinds:['position'],host:false,speedMax:vMax,currentLimit:true,
  outMax:1,outUnit:'标幺值',outLabel:'电流',
  defaults:{outLimit:.2,speedLimit:+Math.min(vMax*.2,3).toFixed(3),travel:+Math.min(2*l.p,3.14).toFixed(3),...pid},
  note:'力位混合模式：位置由驱动器闭环；速度限幅作为帧内速度上限（≤ 100 rad/s）发送，电流上限按驱动器最大电流的标幺值（0–1）发送，限制输出力。'}}
 return{error:'驱动器处于'+(DM_MODE_NAMES[driveMode]||'未知')+'模式，暂不支持可视化控制'};
}

// PID with derivative on measurement and conditional integration (anti-windup).
function pidStep(state,gains,error,measurement,dt,limit){
 const p=gains.kp*error;
 let d=0;
 if(gains.kd&&dt>0&&Number.isFinite(state.meas))d=-gains.kd*(measurement-state.meas)/dt;
 state.meas=measurement;
 let i=clamp((state.i||0)+gains.ki*error*(dt>0?dt:0),-limit,limit);
 const raw=p+i+d;
 if((raw>limit&&error>0)||(raw<-limit&&error<0))i=state.i||0;
 state.i=i;
 return clamp(p+i+d,-limit,limit);
}
// Moves value toward target by at most rate*dt.
function ramp(value,target,rate,dt){const step=rate*Math.max(0,dt);return value+clamp(target-value,-step,step)}
// Continuous position from a wrapping reading: pick the wrap that best matches
// the displacement predicted from the measured speed (speed in units/s).
function unwrap(state,reading,speed,dt,period){
 if(!Number.isFinite(state.last)){state.last=reading;state.turns=0;return reading}
 const predicted=Number.isFinite(speed)?speed*Math.max(0,dt):0;
 const k=Math.round((predicted-(reading-state.last))/period);
 state.turns+=k*period;state.last=reading;
 return reading+state.turns;
}

// One control step. s: spec, c: user settings {kind,target,outLimit,speedLimit,
// travel,speed:{kp,ki,kd},position:{kp,ki,kd}}, st: loop state, m: measurement
// {pos (relative to the start), speed}. Returns the native setpoint values.
function step(s,c,st,m,dt){
 const outLimit=clamp(c.outLimit,0,s.outMax),speedLimit=clamp(c.speedLimit,0,s.speedMax);
 st.trip='';
 if(Math.abs(m.speed)>speedLimit*1.5+(s.family==='dji'?50:.5))st.trip='超速保护：实际转速 '+m.speed.toFixed(1)+' '+s.speedUnit+'，超过限幅 '+speedLimit+' 的 1.5 倍';
 else if(Math.abs(m.pos)>c.travel*1.1+(s.family==='dji'?10:.05))st.trip='行程保护：偏离接管位置 '+m.pos.toFixed(2)+' '+s.posUnit+'，超过 ±'+c.travel;
 let output=0;
 // The reference itself (not only the target) is clamped into the present
 // limits before it ramps: narrowing a limit while running takes effect from
 // the next frame instead of ramping back from outside it.
 if(c.kind==='torque'){
  st.ref=ramp(clamp(st.ref||0,-outLimit,outLimit),clamp(c.target,-outLimit,outLimit),outLimit*4,dt);output=st.ref;
 }else if(c.kind==='speed'){
  st.ref=ramp(clamp(Number.isFinite(st.ref)?st.ref:m.speed,-speedLimit,speedLimit),clamp(c.target,-speedLimit,speedLimit),Math.max(speedLimit,1e-6)*2,dt);
  if(s.host)output=pidStep(st.speedPid||(st.speedPid={}),c.speed,st.ref-m.speed,m.speed,dt,outLimit);
 }else{
  const [lo,hi]=positionWindow(s,c,st);
  if(!(lo<=hi)){st.trip='行程保护：接管位置 ±行程与 ±P_MAX 没有交集';return null}
  st.ref=ramp(clamp(Number.isFinite(st.ref)?st.ref:m.pos,lo,hi),clamp(c.target,lo,hi),speedLimit*s.degPerUnit,dt);
  if(s.host){
   st.speedRef=pidStep(st.posPid||(st.posPid={}),c.position,st.ref-m.pos,m.pos,dt,speedLimit);
   output=pidStep(st.speedPid||(st.speedPid={}),c.speed,st.speedRef-m.speed,m.speed,dt,outLimit);
  }
 }
 st.output=output;
 if(s.family==='dji')return{raw:Math.round(clamp(output,-outLimit,outLimit))};
 if(s.driveMode==='velocity')return{v:clamp(st.ref,-s.speedMax,s.speedMax)};
 if(s.driveMode==='posvel')return{p:clamp(st.start+st.ref,-s.pMax,s.pMax),v:clamp(speedLimit,0,s.speedMax)};
 if(s.driveMode==='forcepos')return{p:clamp(st.start+st.ref,-s.pMax,s.pMax),v:clamp(speedLimit,0,s.speedMax),i:outLimit};
 return{p:0,v:0,kp:0,kd:0,t:clamp(output,-outLimit,outLimit)};
}
// Position reference window relative to the takeover position: ±travel, and
// for modes whose frames carry an absolute position also inside ±P_MAX.
function positionWindow(s,c,st){
 let lo=-c.travel,hi=c.travel;
 if(ABSOLUTE_POSITION_MODES.includes(s.driveMode)&&Number.isFinite(st.start)){lo=Math.max(lo,-s.pMax-st.start);hi=Math.min(hi,s.pMax-st.start)}
 return[lo,hi];
}
// +/- step: a power of ten near 1 % of the target span (fine / medium / coarse
// = ×0.1 / ×1 / ×10), so each press moves the target by a round, small amount.
const NUDGE_SCALES=[.1,1,10];
function nudgeStep(lo,hi,scale){
 const span=hi-lo;if(!(span>0))return 0;
 return Number((10**Math.floor(Math.log10(span/100))*(scale||1)).toPrecision(1));
}
// Exactly one step from the current value, without float noise (0.3 − 0.1 = 0.2).
function nudgeTarget(value,step,dir){return Number((value+dir*step).toPrecision(12))}
const api={spec,pidStep,ramp,unwrap,step,nudgeStep,nudgeTarget,NUDGE_SCALES,DM_MODES,KIND_NAMES};
root.MotorVisual=api;
if(typeof module!=='undefined')module.exports=api;
if(typeof document==='undefined'||!document.getElementById('view-detail'))return;

// ---------------------------------------------------------------- page part
// Position unwrapping and the stale-feedback check need dense feedback.
const PID_MAX=1e6,MIN_SAMPLE_HZ=50,STALE_MS=300,FIRST_FEEDBACK_MS=800,KEEPALIVE_MS=250,TTL_MS=300,MODE_READ_MS=1200,HISTORY_MS=10000;
let developer=false,motor=null,key='',driveMode=null,modeSource='',modeTimer=0,modeTries=0,modeWaitSince=0;
// modeAsked: a CTRL_MODE read went out on this link; modeReply: the drive's answer
// since then. Kept apart from motor.mode, which telemetry mode changes and
// connection notices clear for the roster, so an answer that lands just before
// such a reset is not lost (that used to trigger a second read and 未读到).
let modeAsked=false,modeReply=null;
let nudgeScale=1,nudgeRepeat=0,nudgePress=null;
let pendingKind=null,faultSamples=0,faultStamp=0,phase='idle',settings=null,sp=null,loop=0,keepalive=0,housekeeping=0,st=null,armedAt=0,lastTick=0,lastSample=0,history=[];
const send=request=>{if(typeof root.motorControlSend==='function')root.motorControlSend(request)};
const el=id=>document.getElementById(id);

const panel=document.createElement('section');panel.className='panel mvc-panel';panel.id='mvcPanel';panel.hidden=true;
panel.innerHTML='<div class="section-row"><h3>可视化控制 · 开发者模式</h3><span class="chip" id="mvcPhase">未接管</span></div>'+
 '<p class="hint mvc-warning">电机可能突然转动：请固定电机与负载、远离人员，并确保可随时断电。真实电机上的停转尚未验证，请先用小限幅试运行。</p>'+
 '<div class="mvc-mode"><span>驱动器模式</span><b id="mvcDriveMode">—</b><button type="button" class="secondary" id="mvcReadMode">重新读取</button></div>'+
 '<div class="field" id="mvcManualMode" hidden><label for="mvcManualSelect">未读到模式，手动指定驱动器当前模式</label><select id="mvcManualSelect"><option value="">请选择</option><option value="mit">MIT</option><option value="posvel">位置速度</option><option value="velocity">速度</option><option value="forcepos">力位混合</option></select><p class="hint">指定的模式必须与驱动器内一致；不一致时驱动器会忽略给定帧。</p></div>'+
 '<p class="hint" id="mvcNote"></p><p class="hint mvc-warning" id="mvcBlock" role="status"></p>'+
 '<div class="ios-segmented mvc-kinds" id="mvcKinds" role="group" aria-label="控制方式"></div>'+
 '<div class="mvc-readouts"><div><span>目标</span><b id="mvcTargetValue">—</b></div><div><span>实际</span><b id="mvcActualValue">—</b></div><div><span id="mvcOutputLabel">输出</span><b id="mvcOutputValue">—</b></div></div>'+
 '<svg class="mvc-trend" id="mvcTrend" viewBox="0 0 400 90" preserveAspectRatio="none" aria-label="目标与实际曲线（10 秒）"><path class="mvc-zero" id="mvcTrendZero"/><path class="mvc-target" id="mvcTrendTarget"/><path class="mvc-actual" id="mvcTrendActual"/></svg>'+
 '<div class="mvc-legend"><span class="mvc-target-key">目标</span><span class="mvc-actual-key">实际</span><span id="mvcTrendScale"></span></div>'+
 '<label class="mvc-target-row" for="mvcTarget"><span id="mvcTargetLabel">目标</span><input id="mvcTarget" type="range" step="any"><input id="mvcTargetNumber" class="query-hz" type="number" step="any" inputmode="decimal" aria-label="目标数值"></label>'+
 '<div class="quick-grid mvc-nudges"><button type="button" class="secondary" data-nudge="-1" id="mvcMinus">−</button><button type="button" class="secondary" id="mvcZero">归零</button><button type="button" class="secondary" data-nudge="1" id="mvcPlus">＋</button></div>'+
 '<div class="mvc-step-row"><span>步进</span><div class="ios-segmented mvc-steps" id="mvcSteps" role="group" aria-label="加减步进">'+NUDGE_SCALES.map(s=>'<button type="button" data-scale="'+s+'"></button>').join('')+'</div></div>'+
 '<details class="motor-limits mvc-settings"><summary>限幅与安全</summary><div class="form-grid" id="mvcLimits"></div><div class="field"><label for="mvcRate">控制频率</label><select id="mvcRate"><option value="50" selected>50 Hz</option><option value="100">100 Hz</option></select></div><p class="hint">超出转速限幅 1.5 倍、偏离接管位置超过行程 1.1 倍、反馈超过 '+STALE_MS+' ms 未更新、控制循环停止 '+TTL_MS+' ms，都会立即停机。</p></details>'+
 '<details class="motor-limits mvc-settings" id="mvcPidBox"><summary>PID 参数（上位机）</summary><div class="form-grid" id="mvcPid"></div><p class="hint">位置环输出目标转速，转速环输出电流 / 电压 / 扭矩；积分带抗饱和，微分作用于测量值。修改即时生效，并按电机和驱动器模式自动保存（连同限幅、控制方式、控制频率），随「导出配置」一起备份、导入后恢复。</p></details>'+
 '<div class="quick-grid mvc-actions"><button type="button" class="primary" id="mvcArm">接管并开始控制</button><button type="button" class="secondary" id="mvcClear" hidden>清除错误</button></div>'+
 '<div class="desktop-result mvc-status" id="mvcStatus" role="status"></div>';
const estop=document.createElement('button');estop.type='button';estop.className='mvc-estop';estop.id='mvcEstop';estop.hidden=true;
estop.innerHTML='<b>急停</b><span>停止 / 失能（Esc）</span>';
// Lives in the detail page's 开发者模式 tab, next to 参数曲线 and CAN 数据流.
const devTab=el('detailDevPanel');if(devTab)devTab.prepend(panel);else el('detailNotice').after(panel);document.body.appendChild(estop);

function status(text,state){
 const line=document.createElement('div');line.className='manual-result';line.dataset.state=state||'pending';
 line.textContent=new Date().toLocaleTimeString()+' '+text;el('mvcStatus').prepend(line);
 while(el('mvcStatus').children.length>12)el('mvcStatus').lastChild.remove();
}
function number(v,d=3){return Number.isFinite(v)?Number(v.toFixed(d)).toString():'—'}
function controllableProfile(c){const p=Motors.profiles[c.profile];return !!p&&((p.family==='dm'&&c.profile!=='dm_imu_l1')||!!DJI_MAX[c.profile])}
function isDm(){return !!motor&&isDmConfig(motor.config)}
root.motorVisualControllable=c=>!!c&&controllableProfile(c);
function active(){return phase==='arming'||phase==='waiting'||phase==='running'}

// The DM mode read needs the raw feed (the detail subscription drops parameter
// replies), so the page switches this motor's detail to local raw sampling.
function setRawFeed(on){
 on=!!on;if(!!root.motorControlRawFeed===on)return;
 root.motorControlRawFeed=on;
 if(typeof publishDashboard==='function')publishDashboard();
}
function isDmConfig(c){const p=Motors.profiles[c.profile];return !!p&&p.family==='dm'}
function attach(m){
 detach(true);
 motor=m;key=JSON.stringify(m.config);driveMode=null;modeSource='';modeTries=0;modeAsked=false;modeReply=null;history=[];
 el('mvcManualSelect').value='';el('mvcManualMode').hidden=true;
 settings=null;sp=null;phase='idle';
 setRawFeed(isDm());
 if(isDm()){m.mode=null;scheduleModeRead(250)}
 rebuild();
}
// keepRaw: another motor is attached right after, which decides the feed.
function detach(keepRaw){
 if(active())stopMotor('已离开电机详情页');
 clearTimeout(modeTimer);modeTimer=0;modeWaitSince=0;modeAsked=false;modeReply=null;
 motor=null;key='';if(!keepRaw)setRawFeed(false);sync();
}
function scheduleModeRead(delay){clearTimeout(modeTimer);modeTimer=setTimeout(readMode,delay)}
// Forgets the mode in force (read or picked) and any read in flight: nothing can
// be armed, and the manual field is hidden and locked, until a new read answers
// or times out.
function forgetMode(text){
 clearTimeout(modeTimer);modeTimer=0;modeWaitSince=0;modeTries=0;modeAsked=false;modeReply=null;
 if(motor)motor.mode=null;
 el('mvcManualSelect').value='';el('mvcManualMode').hidden=true;
 if(driveMode||modeSource){driveMode=null;modeSource='';rebuild()}else sync();
 el('mvcDriveMode').textContent=text;
}
// The link went down or came back: the drive may have been reconfigured
// meanwhile, so the earlier mode is withdrawn at once and only the read waits
// (250 ms on reconnect, for the raw feed to settle). Called synchronously for
// every connection state notification (setConnection in monitor.js), so a drop
// and its recovery delivered back to back are both seen; the housekeeping tick
// and takeover check again as a backstop. True when a mode was withdrawn.
let wasConnected=false;
function linkChanged(){
 if(connected===wasConnected)return false;
 wasConnected=connected;
 if(!connected&&active())stopMotor('设备已断开','failed');
 if(!motor||!isDm()||!developer||active())return false;
 forgetMode(connected?'读取中…':'等待连接');
 if(connected)scheduleModeRead(250);
 return true;
}
function readMode(){
 // Also called by 重新读取: cancel a read already scheduled (the 250 ms one after a
 // reconnect), or it would go out as a second request after this one is answered.
 clearTimeout(modeTimer);modeTimer=0;
 if(!motor||!isDm()||!developer||active())return;
 // A read forgets the earlier mode at once, also while it still waits for the
 // link or the raw feed: nothing may be armed with the mode it is replacing, and
 // the manual field must not keep showing it (re-picking it must fire change).
 modeAsked=false;modeReply=null;
 el('mvcManualSelect').value='';el('mvcManualMode').hidden=true;
 // sync() also locks the hidden field, so a menu left open on it is refused.
 if(driveMode||modeSource){driveMode=null;modeSource='';rebuild()}else sync();
 el('mvcDriveMode').textContent='读取中…';
 if(!connected){el('mvcDriveMode').textContent='等待连接';return}
 if(root.uartMode){el('mvcDriveMode').textContent='设备为 UART 数据，切回 CAN 后读取';return}
 // Wait for the raw feed (local detail sampling) before asking.
 if(!(typeof portDetail==='function'&&portDetail())||!detailReady||(typeof monitorMode!=='undefined'&&monitorMode!==0)){scheduleModeRead(200);return}
 modeTries++;motor.mode=null;modeAsked=true;modeReply=null;modeWaitSince=Date.now();
 send({op:'readMode',target:motor.config});
 rebuild();
}
function pollMode(){
 if(!motor)return;
 // An answer to a read on this link counts also when it lands after the read
 // timed out or while a retry waits, until it is answered or a mode is picked by hand.
 if(modeReply!==null&&modeAsked&&!active()&&modeSource!=='manual'){
  const raw=modeReply;modeAsked=false;modeReply=null; // this read is over: later answers are not taken
  clearTimeout(modeTimer);modeTimer=0;modeWaitSince=0;
  el('mvcManualSelect').value='';el('mvcManualMode').hidden=true;
  driveMode=DM_MODES[raw]||null;modeSource='device';
  status('已读取驱动器模式：'+(DM_MODE_NAMES[driveMode]||raw),'success');rebuild();return;
 }
 if(!modeWaitSince)return;
 if(Date.now()-modeWaitSince<MODE_READ_MS)return;
 modeWaitSince=0;
 if(modeTries<2){scheduleModeRead(0);return}
 el('mvcDriveMode').textContent='未读到';el('mvcManualMode').hidden=false;sync();
 status('未收到 CTRL_MODE 应答（驱动固件可能不支持读取，或电机未上电）；可重新读取或手动指定模式','failed');
}

// Tuning (limits, PID, kind, loop rate) persists per motor and drive mode in
// the channel config, so it travels with the config export / import. The
// target is never stored: restoring settings does not move anything.
function tuningMode(){return sp&&sp.family==='dji'?'dji':driveMode}
function savedTuning(){
 try{const all=root.ConfigIO&&ConfigIO.readField('controlTuning'),t=all&&all[ConfigIO.motorRateKey(motor.config)];return t&&t[tuningMode()]||null}catch(e){return null}
}
// Without a saved entry the motor / mode starts from the defaults, including 50 Hz.
function applyTuning(t){
 if(!active())el('mvcRate').value=String(t&&t.rate||50);
 if(!t)return;
 if(t.kind&&sp.kinds.includes(t.kind))settings.kind=t.kind;
 if(Number.isFinite(t.outLimit))settings.outLimit=clamp(t.outLimit,0,sp.outMax);
 if(Number.isFinite(t.speedLimit))settings.speedLimit=clamp(t.speedLimit,0,sp.speedMax);
 if(Number.isFinite(t.travel))settings.travel=clamp(t.travel,0,sp.travelMax);
 if(sp.host){if(t.speed)settings.speed={...t.speed};if(t.position)settings.position={...t.position}}
}
function saveTuning(){
 if(!root.ConfigIO||!motor||!settings||!sp||sp.error||sp.needMode)return;
 try{
  const keys=new Set(watchedMotors.map(m=>ConfigIO.motorRateKey(m.config))),previous=ConfigIO.readField('controlTuning')||{},all={};
  for(const k in previous)if(keys.has(k))all[k]=previous[k];
  const key=ConfigIO.motorRateKey(motor.config);
  const entry={kind:settings.kind,outLimit:settings.outLimit,speedLimit:settings.speedLimit,travel:settings.travel,rate:Number(el('mvcRate').value)};
  if(sp.host){entry.speed={...settings.speed};entry.position={...settings.position}}
  all[key]={...(all[key]||{}),[tuningMode()]:ConfigIO.tuningEntry(entry)};
  ConfigIO.writeField('controlTuning',all);
 }catch(e){status('控制参数保存失败：'+e.message,'failed')}
}
function defaultsFor(s){return{kind:s.kinds[0],target:0,outLimit:s.defaults.outLimit,speedLimit:s.defaults.speedLimit,travel:s.defaults.travel,
 speed:{...s.defaults.speed},position:{...s.defaults.position}}}
function limitField(id,label,value,max){return '<div class="field"><label for="'+id+'">'+label+'（上限 '+number(max)+'）</label><input id="'+id+'" type="number" step="any" min="0" max="'+max+'" value="'+value+'" inputmode="decimal"></div>'}
function pidField(id,label,value){return '<div class="field"><label for="'+id+'">'+label+'</label><input id="'+id+'" type="number" step="any" min="0" value="'+value+'" inputmode="decimal"></div>'}
function rebuild(){
 if(!motor){sync();return}
 const c=motor.config;
 sp=spec(c,driveMode);
 const dm=isDm();
 el('mvcReadMode').hidden=!dm;el('mvcClear').hidden=!dm;
 if(dm&&!modeWaitSince&&modeSource)el('mvcDriveMode').textContent=(DM_MODE_NAMES[driveMode]||'未知')+(modeSource==='device'?'（已读取）':'（手动指定）');
 if(!dm)el('mvcDriveMode').textContent=c.profile==='gm6020'?'电压模式':'电流模式';
 if(sp.error||sp.needMode){
  el('mvcNote').textContent=sp.error||'读取驱动器模式后显示对应的控制方式。';
  el('mvcKinds').replaceChildren();el('mvcLimits').replaceChildren();el('mvcPid').replaceChildren();
  sync();return;
 }
 if(!settings||settings.signature!==key+'|'+(driveMode||'')){settings={...defaultsFor(sp),signature:key+'|'+(driveMode||'')};applyTuning(savedTuning())}
 if(!sp.kinds.includes(settings.kind))settings.kind=sp.kinds[0];
 el('mvcNote').textContent=sp.note;
 el('mvcKinds').replaceChildren(...sp.kinds.map(kind=>{const b=document.createElement('button');b.type='button';b.dataset.kind=kind;b.textContent=kind==='torque'?sp.torqueLabel:KIND_NAMES[kind]+'控制';b.onclick=()=>selectKind(kind);return b}));
 el('mvcLimits').innerHTML=
  (sp.host||sp.currentLimit||settings.kind==='torque'?limitField('mvcOutLimit',sp.outLabel+'限幅 · '+sp.outUnit,settings.outLimit,sp.outMax):'')+
  limitField('mvcSpeedLimit','转速限幅 · '+sp.speedUnit,settings.speedLimit,sp.speedMax)+
  limitField('mvcTravel','行程 ± · '+sp.posUnit+'（相对接管位置）',settings.travel,sp.travelMax);
 el('mvcPidBox').hidden=!sp.host;
 el('mvcPid').innerHTML=sp.host?pidField('mvcSpKp','转速环 Kp',settings.speed.kp)+pidField('mvcSpKi','转速环 Ki',settings.speed.ki)+pidField('mvcSpKd','转速环 Kd',settings.speed.kd)+
  pidField('mvcPosKp','位置环 Kp',settings.position.kp)+pidField('mvcPosKi','位置环 Ki',settings.position.ki)+pidField('mvcPosKd','位置环 Kd',settings.position.kd):'';
 for(const input of panel.querySelectorAll('#mvcLimits input,#mvcPid input'))input.onchange=readSettings;
 configureTarget();sync();
}
function readSettings(){
 const read=(id,max)=>{const e=el(id);if(!e)return undefined;const v=Number(e.value);if(String(e.value).trim()===''||!Number.isFinite(v)||v<0||(max!==undefined&&v>max))throw Error(e.previousElementSibling.textContent.replace(/（.*$/,'')+' 无效或超出上限');return v};
 try{
  const next={outLimit:read('mvcOutLimit',sp.outMax),speedLimit:read('mvcSpeedLimit',sp.speedMax),travel:read('mvcTravel',sp.travelMax)};
  const pid=sp.host?{speed:{kp:read('mvcSpKp',PID_MAX),ki:read('mvcSpKi',PID_MAX),kd:read('mvcSpKd',PID_MAX)},position:{kp:read('mvcPosKp',PID_MAX),ki:read('mvcPosKi',PID_MAX),kd:read('mvcPosKd',PID_MAX)}}:{};
  for(const k in next)if(next[k]!==undefined)settings[k]=next[k];
  if(sp.host){settings.speed=pid.speed;settings.position=pid.position}
  configureTarget();saveTuning();
 }catch(e){toast(e.message);rebuild()}
}
// k: control kind to evaluate (default: the current one).
function targetRange(k=settings.kind){
 if(!sp||sp.error||sp.needMode)return[0,1,'',''];
 if(k==='torque')return[-settings.outLimit,settings.outLimit,sp.outUnit,sp.torqueLabel];
 if(k==='speed')return[-settings.speedLimit,settings.speedLimit,sp.speedUnit,'目标转速'];
 // Position targets are in the motor's own coordinate (its feedback position),
 // within ±travel of the takeover position; before takeover, of the present one.
 const o=posOrigin();
 if(!Number.isFinite(o))return[0,0,sp.posUnit,'目标位置（等待电机位置反馈）'];
 // Position-speed and force-position frames carry an absolute position: stay inside ±P_MAX.
 if(ABSOLUTE_POSITION_MODES.includes(sp.driveMode)){
  const lo=Math.max(o-settings.travel,-sp.pMax),hi=Math.min(o+settings.travel,sp.pMax);
  if(lo>o-settings.travel||hi<o+settings.travel)return[lo,hi,sp.posUnit,'目标位置（接管位置 ±行程，受 ±P_MAX '+sp.pMax+' 限制）'];
 }
 return[o-settings.travel,o+settings.travel,sp.posUnit,'目标位置（接管位置 ±行程）'];
}
// Where position control starts from: the takeover position while running,
// otherwise the motor's present feedback position. NaN without a valid,
// recent position: position control then has no target and sends nothing.
const ORIGIN_MAX_AGE_MS=1000;
function posOrigin(){
 if(st&&Number.isFinite(st.start))return st.start;
 const v=motor&&motor.feedback&&motor.feedback.values;
 if(!v||!Number.isFinite(v.position)||!motor.time||Date.now()-motor.time>ORIGIN_MAX_AGE_MS)return NaN;
 return v.position;
}
function positionWaiting(){return !!settings&&settings.kind==='position'&&!Number.isFinite(posOrigin())}
// Until takeover the position target follows the motor (takeover starts there).
function followPosition(){
 if(!settings||settings.kind!=='position'||active())return;
 const o=posOrigin();
 if(!Object.is(o,settings.target)){settings.target=o;configureTarget()}
}
// Feedback rate the loop can count on: the detail sampling limit, and for
// Damiao also the loop itself (the drive answers each control frame).
function feedbackHz(){
 const sample=typeof detailAppliedHz==='number'?detailAppliedHz:0,loopHz=Number(el('mvcRate').value);
 return isDm()?Math.min(sample,loopHz):sample;
}
function blocker(){
 if(root.uartMode)return '设备当前为 UART 数据，请在设备设置切回 CAN';
 const hz=feedbackHz();
 if(hz<MIN_SAMPLE_HZ)return '反馈采样上限为 '+hz+' Hz，低于 '+MIN_SAMPLE_HZ+' Hz 时位置展开和反馈超时判断不可靠；请在上方把上报 / 采样上限设为至少 '+MIN_SAMPLE_HZ+' Hz';
 return '';
}
function configureTarget(){
 // Before takeover a position target is the present position (NaN without one).
 if(settings.kind==='position'&&!active())settings.target=posOrigin();
 el('mvcZero').textContent=settings.kind==='position'?'回接管位置':'归零';
 const [lo,hi,unit,label]=targetRange(),t=el('mvcTarget'),n=el('mvcTargetNumber');
 settings.target=clamp(settings.target,lo,hi);
 t.min=n.min=lo;t.max=n.max=hi;t.step=n.step='any';t.value=n.value=targetText(settings.target);
 configureNudges();
 el('mvcTargetLabel').textContent=label+' · '+unit;
 for(const b of el('mvcKinds').children)b.setAttribute('aria-pressed',String(b.dataset.kind===settings.kind));
 el('mvcOutputLabel').textContent=sp&&sp.host?'输出 · '+sp.outUnit:'发送';
}
// Target shown with enough decimals for the finest step (at least 4), so every
// press stays visible even with tiny limits.
function targetDecimals(){const s=currentNudge(NUDGE_SCALES[0]);return s>0?Math.min(15,Math.max(4,stepDecimals(s))):4}
function targetText(v){return fixedText(v,targetDecimals())}
// Plain decimal text (never 1e-7), trailing zeros dropped.
function fixedText(v,d){if(!Number.isFinite(v))return '—';let t=v.toFixed(d);if(d>0)t=t.replace(/0+$/,'').replace(/\.$/,'');return t==='-0'?'0':t}
// A zero span (e.g. output limit 0) gives a zero step, shown as 0.
function stepDecimals(s){return s>0?Math.min(20,Math.max(0,-Math.floor(Math.log10(s)+1e-9))):0}
function stepText(s){return fixedText(s,stepDecimals(s))}
function currentNudge(scale){const [lo,hi]=targetRange();return nudgeStep(lo,hi,scale===undefined?nudgeScale:scale)}
function configureNudges(){
 const unit=targetRange()[2],stepNow=currentNudge();
 el('mvcMinus').textContent='− '+stepText(stepNow);el('mvcPlus').textContent='＋ '+stepText(stepNow);
 el('mvcMinus').setAttribute('aria-label','减少 '+stepText(stepNow)+' '+unit);el('mvcPlus').setAttribute('aria-label','增加 '+stepText(stepNow)+' '+unit);
 for(const b of el('mvcSteps').children){const s=Number(b.dataset.scale);b.textContent=stepText(currentNudge(s))+' '+unit;b.setAttribute('aria-pressed',String(s===nudgeScale))}
}
function nudge(dir){const s=currentNudge();if(s>0)setTarget(nudgeTarget(settings.target,s,dir))}
function stopNudgeRepeat(){clearTimeout(nudgeRepeat);clearInterval(nudgeRepeat);nudgeRepeat=0}
function setTarget(value){
 if(positionWaiting())return;
 const [lo,hi]=targetRange();if(!Number.isFinite(value))return;
 settings.target=clamp(value,lo,hi);el('mvcTarget').value=el('mvcTargetNumber').value=targetText(settings.target);
}
// While running, a switch is applied by the next control step, after it has
// taken the latest feedback: the range check, the new target and the next
// output all use the same sample (a sample landing between two steps cannot
// slip past the check).
function selectKind(kind){
 if(!sp||!sp.kinds.includes(kind))return;
 // The latest choice wins: picking the running kind again cancels a pending
 // switch, another kind replaces it.
 if(st){pendingKind=settings.kind===kind?null:kind;return}
 if(settings.kind===kind)return;
 applyKind(kind);
}
function applyKind(kind){
 if(!sp||!sp.kinds.includes(kind)||settings.kind===kind)return;
 // The present position must be a valid target as it is: clamping it into the
 // travel window would command a move the moment the mode changes.
 if(kind==='position'&&st){
  const [lo,hi]=targetRange(kind);
  if(!(st.pos>=lo&&st.pos<=hi)){
   const msg='当前位置 '+number(st.pos)+' '+sp.posUnit+' 超出位置目标范围 '+number(lo)+' ～ '+number(hi)+'，不能切换到位置控制（请先回到范围内或停止后重新接管）';
   status(msg,'failed');toast(msg);return;
  }
 }
 settings.kind=kind;
 // Bumpless switch: hold the present state instead of jumping to an old target.
 // Position starts at the motor's present position (before takeover: follows it).
 if(st){const pos=st.pos-st.start;settings.target=kind==='position'?st.pos:0;st.ref=kind==='torque'?0:kind==='speed'?st.speed:pos;st.speedPid={};st.posPid={}}
 else settings.target=kind==='position'?posOrigin():0;
 history=[];configureTarget();sync();saveTuning();
}

function sync(){
 const visible=developer&&!!motor;
 panel.hidden=!visible;
 const ready=visible&&!!sp&&!sp.error&&!sp.needMode;
 const blocked=visible&&connected?blocker():'';
 el('mvcBlock').textContent=blocked;el('mvcBlock').hidden=!blocked;
 el('mvcArm').disabled=!ready||!connected||active()||!!modeWaitSince||!!blocked;
 el('mvcArm').textContent=active()?'控制中…':isDm()?'接管、使能并开始控制':'接管并开始控制';
 el('mvcClear').disabled=phase!=='running';
 el('mvcReadMode').disabled=!connected||active()||!!modeWaitSince;
 // Hidden while a read runs or after the mode was read: a menu opened earlier must not override it.
 el('mvcManualSelect').disabled=active()||el('mvcManualMode').hidden;
 for(const b of el('mvcKinds').children)b.disabled=!ready;
 el('mvcTarget').disabled=el('mvcTargetNumber').disabled=!ready;
 for(const b of panel.querySelectorAll('.mvc-nudges button,#mvcSteps button'))b.disabled=!ready;
 if(!ready)stopNudgeRepeat();
 el('mvcRate').disabled=active();
 // No valid position yet: no position target to show or adjust.
 if(ready&&positionWaiting())for(const e of [el('mvcTarget'),el('mvcTargetNumber'),...panel.querySelectorAll('.mvc-nudges button')])e.disabled=true;
 // The stop button stays on screen while anything could move.
 estop.hidden=!(visible&&active());
 document.body.classList.toggle('mvc-armed',!estop.hidden);
 el('mvcPhase').textContent=phase==='arming'?'接管中':phase==='waiting'?'等待反馈':phase==='running'?'控制中':'未接管';
 el('mvcPhase').dataset.state=phase;
}

function arm(){
 if(!motor||!sp||sp.error||sp.needMode||active())return;
 if(!connected)return toast('请先连接设备');
 if(linkChanged())return toast('连接已恢复，正在重新读取驱动器模式');
 if(blocker())return toast(blocker());
 readSettings();
 phase='arming';sync();status('正在接管：启用设备端看门狗…');
 // Damiao: the mode actually running on the drive selects the frame type.
 const target=isDm()?{...motor.config,mode:driveMode}:motor.config;
 send({op:'arm',key,target});
}
function begin(){
 phase='waiting';armedAt=Date.now();st=null;pendingKind=null;lastTick=0;lastSample=0;faultSamples=0;faultStamp=0;history=[];
 clearInterval(keepalive);keepalive=setInterval(()=>send({op:'keepalive'}),KEEPALIVE_MS);
 clearInterval(loop);loop=setInterval(tick,1000/Number(el('mvcRate').value));
 sync();
}
function halt(){
 clearInterval(loop);clearInterval(keepalive);loop=keepalive=0;pendingKind=null;
 if(active()){phase='idle';st=null;sync()}
}
function stopMotor(reason,state){
 const was=active();
 send({op:'stop'});
 halt();
 if(was||reason)status(reason||'已停止',state||'unknown');
}
root.motorVisualStop=stopMotor;

function measure(now){
 const f=motor.feedback,v=f&&f.values;
 if(!v||!motor.time)return null;
 if(!Number.isFinite(v.position)||!Number.isFinite(v.speed))return{bad:true};
 if(motor.time===lastSample&&st)return{pos:st.pos,speed:st.speed,fresh:now-motor.time};
 const dt=st&&lastSample?(motor.time-lastSample)/1000:0;
 lastSample=motor.time;
 const unwrapState=st?st.unwrap:{};
 const pos=unwrap(unwrapState,v.position,v.speed*sp.degPerUnit,dt,sp.period);
 return{pos,speed:v.speed,fresh:now-motor.time,unwrap:unwrapState};
}
function tick(){
 if(!motor||!active())return halt();
 const now=Date.now();
 if(!connected)return stopMotor('设备已断开','failed');
 if(document.hidden)return stopMotor('页面已隐藏，已停机','failed');
 const m=measure(now);
 if(phase==='waiting'){
  // Damiao drives answer the enable frame; DJI controllers report continuously.
  if(m&&!m.bad&&motor.time>=armedAt-50&&m.fresh<STALE_MS){
   st={unwrap:m.unwrap,pos:m.pos,speed:m.speed,start:m.pos,ref:NaN,output:0};
   // Torque / speed start at zero, position at the takeover position (holds).
   settings.target=settings.kind==='position'?st.start:0;
   configureTarget();
   phase='running';lastTick=now;sync();status('已收到反馈，开始控制','success');
  }else if(now-armedAt>FIRST_FEEDBACK_MS)return stopMotor('接管后 '+FIRST_FEEDBACK_MS+' ms 内未收到电机反馈，已停机','failed');
  return;
 }
 if(!m||m.bad)return stopMotor(m&&m.bad?'电机反馈异常（角度或速度无效），已停机':'没有电机反馈，已停机','failed');
 if(m.fresh>STALE_MS)return stopMotor('电机反馈超过 '+STALE_MS+' ms 未更新，已停机','failed');
 if(feedbackHz()<MIN_SAMPLE_HZ)return stopMotor('反馈采样上限已低于 '+MIN_SAMPLE_HZ+' Hz，已停机','failed');
 // Damiao status nibble: anything but "enabled" (disabled, over-voltage,
 // over-current, over-temperature, lost comms …) ends control; three
 // consecutive samples so one corrupted frame does not stop the motor.
 if(isDm()&&motor.time!==faultStamp){
  faultStamp=motor.time;
  const state=motor.feedback.state;
  faultSamples=state==='使能'?0:faultSamples+1;
  if(faultSamples>=3)return stopMotor('驱动器报告「'+state+'」，已停机','failed');
 }
 if(m.unwrap)st.unwrap=m.unwrap;
 st.pos=m.pos;st.speed=m.speed;
 if(pendingKind){const k=pendingKind;pendingKind=null;applyKind(k)}
 const dt=lastTick?Math.min(.2,(now-lastTick)/1000):0;lastTick=now;
 // step() works relative to the takeover position.
 const values=step(sp,settings.kind==='position'?{...settings,target:settings.target-st.start}:settings,st,{pos:st.pos-st.start,speed:st.speed},dt);
 if(st.trip)return stopMotor(st.trip+'，已停机','failed');
 send({op:'setpoint',values,hz:Number(el('mvcRate').value),quiet:true,ttl:TTL_MS});
 record(now);
}
function record(now){
 const k=settings.kind,actual=k==='torque'?(motor.feedback.values.effort):k==='speed'?st.speed:st.pos;
 const target=k==='torque'&&sp.family==='dji'?st.output:k==='position'?st.start+st.ref:st.ref;
 history.push({t:now,target,actual});
 while(history.length&&now-history[0].t>HISTORY_MS)history.shift();
}
function paint(){
 if(panel.hidden||!motor)return;
 const k=settings&&settings.kind,unit=!sp||sp.error||sp.needMode?'':k==='torque'?(sp.family==='dji'?'raw':sp.outUnit):k==='speed'?sp.speedUnit:sp.posUnit;
 const running=phase==='running'&&st;
 el('mvcTargetValue').textContent=running?(k==='torque'&&sp.family==='dji'?number(st.output):targetText(k==='position'?st.start+st.ref:st.ref))+' '+unit:settings?targetText(settings.target)+' '+unit:'—';
 const v=motor.feedback&&motor.feedback.values;
 const actual=k==='torque'?v&&v.effort:k==='speed'?v&&v.speed:running?st.pos:k==='position'?posOrigin():null;
 el('mvcActualValue').textContent=(Number.isFinite(actual)?number(actual)+' '+(k==='torque'&&sp.family==='dji'?'raw':unit):'—')+(k==='torque'&&sp&&sp.family==='dji'?' · 反馈电流':'');
 el('mvcOutputValue').textContent=running&&sp.host?number(st.output,sp.family==='dji'?0:3):running?(sp.driveMode==='posvel'?'位置 + 速度上限':sp.driveMode==='forcepos'?'位置 + 速度 / 电流上限':'目标转速'):'—';
 // Trend: target and actual over the last 10 s, one shared scale.
 const now=Date.now(),W=400,H=90;let lo=Infinity,hi=-Infinity;
 for(const p of history){for(const x of [p.target,p.actual])if(Number.isFinite(x)){lo=Math.min(lo,x);hi=Math.max(hi,x)}}
 if(!(hi>lo)){lo=(Number.isFinite(lo)?lo:0)-1;hi=lo+2}
 const pad=(hi-lo)*.1;lo-=pad;hi+=pad;
 const y=x=>(H-(x-lo)/(hi-lo)*H).toFixed(1),path=key=>{let d='';for(const p of history){const x=p[key];if(!Number.isFinite(x))continue;d+=(d?'L':'M')+((p.t-now+HISTORY_MS)/HISTORY_MS*W).toFixed(1)+','+y(x)}return d};
 el('mvcTrendTarget').setAttribute('d',path('target'));el('mvcTrendActual').setAttribute('d',path('actual'));
 el('mvcTrendZero').setAttribute('d',lo<0&&hi>0?'M0,'+y(0)+'H'+W:'');
 el('mvcTrendScale').textContent=history.length?number(lo,2)+' ～ '+number(hi,2)+' '+unit+' · 10 秒':'接管后显示 10 秒曲线';
}

el('mvcTarget').oninput=e=>setTarget(Number(e.target.value));
el('mvcTargetNumber').onchange=e=>setTarget(Number(e.target.value));
// Tap = one step; hold = repeat (after 400 ms, every 80 ms) until released or
// the finger leaves the button. Touch captures the pointer implicitly, so
// pointerleave only comes on lift: pointermove checks the button bounds itself.
// A press that repeated or left the button gives no step on its own click,
// however long it is held afterwards and wherever it is released. The mark
// lives until the next press; keyboard clicks (detail 0) always step.
function cancelNudgePress(){stopNudgeRepeat();if(nudgePress)nudgePress.swallow=true}
for(const b of panel.querySelectorAll('[data-nudge]')){
 const dir=Number(b.dataset.nudge);
 b.onclick=e=>{if(e.detail>0&&nudgePress&&nudgePress.button===b&&nudgePress.swallow)return;nudge(dir)};
 b.onpointerdown=e=>{
  stopNudgeRepeat();nudgePress=null;
  if(e.button!==0||b.disabled)return;
  const press=nudgePress={id:e.pointerId,button:b,swallow:false,live:true};
  nudgeRepeat=setTimeout(()=>{press.swallow=true;nudge(dir);nudgeRepeat=setInterval(()=>{if(b.disabled)return stopNudgeRepeat();nudge(dir)},80)},400);
 };
 const mine=e=>nudgePress&&nudgePress.button===b&&nudgePress.live&&e.pointerId===nudgePress.id;
 b.addEventListener('pointermove',e=>{
  if(!mine(e))return;
  const r=b.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom){cancelNudgePress();nudgePress.live=false}
 });
 b.addEventListener('pointerleave',e=>{if(mine(e)){cancelNudgePress();nudgePress.live=false}});
 b.addEventListener('pointerup',e=>{if(mine(e)){stopNudgeRepeat();nudgePress.live=false}});
 b.addEventListener('pointercancel',e=>{if(mine(e)){cancelNudgePress();nudgePress.live=false}});
 b.oncontextmenu=e=>e.preventDefault();
}
for(const b of el('mvcSteps').children)b.onclick=()=>{nudgeScale=Number(b.dataset.scale);if(settings)configureNudges()};
el('mvcZero').onclick=()=>setTarget(0);
el('mvcRate').onchange=saveTuning;
el('mvcArm').onclick=arm;
// Position targets are in motor coordinates: the middle button returns to the
// takeover position (before takeover: the present one) instead of absolute 0.
el('mvcZero').onclick=()=>setTarget(settings&&settings.kind==='position'?posOrigin():0);
el('mvcClear').onclick=()=>send({op:'action',action:'clearError'});
el('mvcReadMode').onclick=()=>{modeTries=0;readMode()};
// The session was armed with the drive mode in force then: changing it while
// arming or running would send another mode's setpoints to that session.
// Locked in sync(); a late event is refused and the choice restored.
el('mvcManualSelect').onchange=e=>{
 if(active()){e.target.value=modeSource==='manual'&&driveMode||'';const msg='控制中不能切换驱动器模式，请先急停 / 停止后再指定';status(msg,'failed');toast(msg);return}
 // A late event from a menu opened before a re-read: the field is hidden, keep what is in force.
 if(el('mvcManualMode').hidden){e.target.value=modeSource==='manual'&&driveMode||'';return}
 // Back to the placeholder: withdraw the manual mode, so takeover is off until a
 // mode is read or picked again (it must never arm with the mode no longer shown).
 if(!e.target.value){
  if(modeSource!=='manual')return;
  driveMode=null;modeSource='';el('mvcDriveMode').textContent='未读到';
  status('已撤销手动指定的驱动器模式；请重新读取或指定','unknown');rebuild();return;
 }
 modeAsked=false;modeReply=null; // the manual pick ends the read: a later answer must not take over
 driveMode=e.target.value;modeSource='manual';status('已手动指定驱动器模式：'+DM_MODE_NAMES[driveMode],'unknown');rebuild()};
estop.onclick=()=>stopMotor('已按急停','unknown');
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&active()){e.preventDefault();stopMotor('已按 Esc 急停','unknown')}},true);
window.addEventListener('pagehide',()=>{if(active())stopMotor('页面关闭')});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&active())stopMotor('页面已隐藏，已停机','failed')});

window.addEventListener('developermode',e=>{
 developer=!!(e.detail&&e.detail.enabled);
 if(!developer){if(active())stopMotor('开发者模式已关闭');detach()}
 else if(typeof detailMotor!=='undefined'&&detailMotor&&controllableProfile(detailMotor.config))attach(detailMotor);
 sync();
});
window.addEventListener('motorcontrol',e=>{
 const d=e.detail||{};
 if(d.pending||d.info){if(d.info&&motor)status(d.message||'',d.stopFailed?'failed':'unknown');return}
 if(d.armed){
  if(phase==='arming'&&d.key===key){status(d.message||'已接管','success');begin();return}
  // Another panel armed a different motor: this page is not in control.
  if(active()&&d.key!==key){halt();status('电机控制已转到其他电机','unknown')}
  return;
 }
 if(active()||phase==='arming'){halt();status(d.message||'控制已结束',d.tripped||d.stopSent===false?'failed':'unknown')}
});

// Follow the detail page: open → attach, close or switch → stop and detach.
const originalOpen=root.openMotorDetail,originalClose=root.closeMotorDetail;
if(typeof originalOpen==='function')root.openMotorDetail=function(m){
 if(motor&&motor!==m)detach(true);
 // Choose the feed before the page publishes its subscription, so it subscribes once.
 root.motorControlRawFeed=!!(developer&&m&&controllableProfile(m.config)&&isDmConfig(m.config));
 const r=originalOpen.apply(this,arguments);
 if(developer&&m&&controllableProfile(m.config))attach(m);else detach();
 return r;
};
if(typeof originalClose==='function')root.closeMotorDetail=function(){
 if(motor)detach();
 return originalClose.apply(this,arguments);
};
root.motorControlConnectionChanged=()=>{linkChanged()};
// CTRL_MODE answers parsed from the raw feed (motor_roster.js / motor_detail.js).
root.motorModeReply=(m,raw)=>{if(m===motor&&modeAsked&&raw!==null&&raw!==undefined)modeReply=raw};
housekeeping=setInterval(()=>{
 if(motor&&(typeof detailMotor==='undefined'||detailMotor!==motor||!watchedMotors.includes(motor)||JSON.stringify(motor.config)!==key)){detach();return}
 if(motor&&!connected&&active())stopMotor('设备已断开','failed');
 linkChanged();
 pollMode();followPosition();sync();
},100);
(function frame(){paint();requestAnimationFrame(frame)})();
})(typeof window==='undefined'?globalThis:window);
