'use strict';
// Optional decoder on the shared UART page. A transport ACK never updates telemetry.
(()=>{
 const panel=document.createElement('section');
 panel.id='uartMotor';panel.className='panel';
 panel.innerHTML=`
  <div class="section-row"><h3>张大头电机</h3>
   <select id="zdtModel" aria-label="串口电机型号">
    <option value="">不解码</option><option value="emm42">Emm42 V5.0</option>
    <option value="emm">X42S · Emm</option><option value="x">X42S · X</option>
   </select>
  </div>
  <div id="zdtBody" hidden>
   <p class="hint">按电机固件选择型号，确认串口为 3.3 V TTL。仅监听反馈，点击时单次读取。</p>
   <div class="form-grid">
    <label class="field">电机地址 (1–255)<input id="zdtAddress" value="1" inputmode="numeric"></label>
    <label class="field">校验方式<select id="zdtCheck"><option value="6b">0x6B</option><option value="xor">XOR</option><option value="crc8">CRC-8</option></select></label>
    <label class="field">读取内容<select id="zdtCode">
     <option value="43">系统状态</option><option value="35">实时转速</option><option value="36">实时位置</option>
     <option value="33">目标位置</option><option value="37">位置误差</option><option value="24">总线电压</option>
     <option value="27">相电流</option><option value="31">编码器</option><option value="3a">电机状态</option><option value="3b">回零状态</option>
    </select></label>
    <button id="zdtRead" class="primary" disabled>读取一次</button>
   </div>
   <p class="hint" id="zdtStatus" role="status"></p>
   <dl id="zdtValues"></dl>
  </div>`;
 $('uartCompose').after(panel);
 const fields=[
  ['position','实时位置','°',3],['speed','实时转速','RPM',1],['error','位置误差','°',3],
  ['target','目标位置','°',3],['voltage','总线电压','mV'],['phase','相电流','mA'],
  ['encoder','编码器',''],['busCurrent','总线电流','mA'],['rawEncoder','原始编码器',''],
  ['temperature','电机温度','°C'],['flags','电机状态',''],['home','回零状态','']
 ];
 const flags={
  flags:['已使能','已到位','堵转','堵转保护'],
  home:['编码器就绪','已校准','正在回零','回零失败']
 };
 const cells=new Map();
 for(const [key,label] of fields){
  const box=document.createElement('div'),name=document.createElement('dt'),detail=document.createElement('dd');
  const value=document.createElement('span'),stamp=document.createElement('time');
  name.textContent=label;
  detail.append(value,stamp);box.append(name,detail);$('zdtValues').append(box);
  cells.set(key,{box,value,stamp});
 }
 let decoder=null,waiting=null,timer=null,listening=false,values={};
 const dirty=new Set();
 function controls(){
  $('zdtRead').disabled=!decoder||$('uartSend').disabled||waiting!==null;
  $('zdtCode').disabled=waiting!==null;
 }
 function message(text){
  clearTimeout(timer);waiting=null;listening=false;
  if(decoder)decoder.expect(null);
  $('zdtStatus').textContent=text;$('zdtStatus').hidden=!text;
  controls();
 }
 // Coalesce fast reports on the existing UART display tick. Individual reads
 // update only their own timestamp, even while other fields are streaming.
 function render(){
  if(!dirty.size)return;
  for(const [key,,unit,precision=0] of fields){
   if(!dirty.has(key))continue;
   const {box,value,stamp}=cells.get(key),sample=values[key];
   box.hidden=false;
   if(flags[key]){
    const set=flags[key].filter((_,bit)=>sample.value&(1<<bit));
    value.textContent=['0x'+sample.value.toString(16).padStart(2,'0').toUpperCase(),...set].join(' · ');
   }else value.textContent=sample.value.toFixed(precision)+(unit?' '+unit:'');
   stamp.textContent=new Date(sample.time).toTimeString().slice(0,8);
  }
  dirty.clear();
 }
 function received(code,data){
  const time=Date.now();
  for(const [key,value] of Object.entries(data)){
   values[key]={value,time};dirty.add(key);
  }
  if(waiting===code||(waiting===null&&listening))message('');
 }
 function reset(){
  const model=$('zdtModel').value,addr=$('zdtAddress').value;
  $('zdtBody').hidden=!model;
  decoder=model&&/^\d{1,3}$/.test(addr)?ZdtUart.create(Number(addr),model==='emm42'?'emm':model,$('zdtCheck').value,received):null;
  values={};dirty.clear();
  for(const {box,value,stamp} of cells.values()){box.hidden=true;value.textContent=stamp.textContent='';}
  message(!model?'':decoder?'等待电机反馈':'请输入 1–255 的电机地址');
  listening=!!decoder;
 }
 $('zdtModel').onchange=$('zdtCheck').onchange=$('zdtAddress').oninput=reset;
 $('zdtRead').onclick=()=>{
  if($('zdtRead').disabled)return;
  // A passive prefix must never become part of the new response, including one
  // still in flight that reaches the app after this click.
  decoder.discard();
  waiting=parseInt($('zdtCode').value,16);
  decoder.expect(waiting);
  $('zdtStatus').hidden=false;$('zdtStatus').textContent='等待读取反馈…';controls();
  timer=setTimeout(()=>{
   decoder.discard();
   message('未收到匹配的反馈，请检查接线、型号、地址、校验和波特率。');
  },3000);
  window.uartSendBytes(decoder.request(waiting));
 };
 window.uartMotor={reset,controls,render,receive(bytes,gap){
  if(!decoder)return;
  if(gap)decoder.discard();
  decoder.push(bytes);
 }};
 reset();
})();
