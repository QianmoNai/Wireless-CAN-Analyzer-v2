'use strict';
// VOFA+ compatible plotting for the shared UART page.
// FireWater: comma/space separated ASCII floats terminated by LF.
// JustFloat: little-endian float32 channels followed by 00 00 80 7f.
(()=>{
 const root=document.createElement('section');root.id='uartWaveform';root.className='panel uart-waveform';
 root.innerHTML=`<div class="section-row"><div><h3>串口波形</h3><p class="hint uart-wave-help">兼容 VOFA+ FireWater 文本和 JustFloat 二进制协议；数据只在本机解析。</p></div><button class="secondary" id="uartWavePause">暂停波形</button></div><div class="form-grid uart-wave-controls"><label>协议<select id="uartWaveProtocol"><option value="auto">自动检测</option><option value="firewater">FireWater 文本</option><option value="justfloat">JustFloat 二进制</option></select></label><label>通道数<select id="uartWaveChannels"><option value="0" selected>自动识别</option><option value="1">1</option><option value="2">2</option><option value="3">3</option><option value="4">4</option><option value="5">5</option><option value="6">6</option><option value="7">7</option><option value="8">8</option><option value="12">12</option><option value="16">16</option></select></label><label>显示点数<select id="uartWaveWindow"><option value="256">256</option><option value="512" selected>512</option><option value="1024">1024</option><option value="2048">2048</option></select></label></div><p class="uart-wave-status" id="uartWaveStatus" role="status">等待 UART 波形数据</p><canvas id="uartWaveCanvas" height="230" aria-label="UART 多通道波形"></canvas><div id="uartWaveValues" class="uart-wave-values" aria-live="polite"></div>`;
 const style=document.createElement('style');style.textContent=`.uart-waveform{margin:16px 0}.uart-wave-help{margin:5px 0 0}.uart-wave-controls{margin:14px 0 8px}.uart-wave-controls label{display:flex;flex-direction:column;gap:7px;color:var(--muted);font-size:12px}.uart-wave-controls select{background:#0b1320;color:var(--ink);border:1px solid #304059;border-radius:10px;padding:9px}.uart-wave-status{font-size:11px;color:var(--muted);min-height:18px;margin:8px 0}.uart-wave-status.ready{color:var(--cyan)}.uart-wave-status.warn{color:#ffbc79}.uart-waveform canvas{display:block;width:100%;height:230px;background:#0b1320;border:1px solid #243044;border-radius:12px}.uart-wave-values{display:flex;flex-wrap:wrap;gap:7px;margin-top:10px}.uart-wave-value{font:11px monospace;color:var(--muted);background:#182638;border-radius:7px;padding:6px 8px}.uart-wave-value b{color:var(--cyan);font-weight:600}.uart-wave-empty{color:var(--muted);font-size:11px}`;document.head.append(style);
 const uart=document.querySelector('#view-uart');if(!uart)return;uart.append(root);
 const canvas=$('uartWaveCanvas'),ctx=canvas.getContext('2d'),status=$('uartWaveStatus'),values=$('uartWaveValues');
 const chartStyle=getComputedStyle(canvas);
 const background=chartStyle.backgroundColor, grid=chartStyle.borderTopColor;
 const labelColor=chartStyle.getPropertyValue('--muted').trim() || '#91a0b7';
 const series=chartStyle.getPropertyValue('--wave-series').trim();
 const colors=series ? series.split(/\s+/) : ['#65e6cb','#83aaff','#ffbc79','#ff8c95','#c7a6ff','#8dd3ff','#f4e285','#a4e38b','#e7a6cf','#d6d1b1','#9fe5d5','#b6b9ff','#ffc58f','#f49aa6','#d3b7ff','#a9dfff'];
 const PREF='canScope.uartWaveform.v1';let protocol='auto',channels=0,windowPoints=512,paused=false,detected='',sampleStore=[],sampleStart=0,sampleCount=0,fireText='',justBytes=new Uint8Array(0),frameCount=0,lastValues=[],paint=0,sampleRate=0,rateAt=0,rateFrames=0;
 const maxSamples=4096, maxChannels=16, maxTextLine=1024;
 const decoder=new TextDecoder();
 let inferredChannels=0, skipTextLine=false, incompleteBinaryFrame=false;

 function clearCanvas(){const dpr=window.devicePixelRatio||1,w=Math.max(1,canvas.clientWidth),h=230;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);ctx.fillStyle=background;ctx.fillRect(0,0,w,h);return [w,h];}
 function resetParser(){fireText='';justBytes=new Uint8Array(0);detected='';inferredChannels=0;skipTextLine=false;incompleteBinaryFrame=false;}
 function reset(){resetParser();sampleStore=[];sampleStart=sampleCount=0;lastValues=[];frameCount=0;sampleRate=0;rateAt=rateFrames=0;status.className='uart-wave-status';status.textContent='等待 UART 波形数据';renderValues();draw();}
 function selectedChannels(){const n=Number($('uartWaveChannels').value);return Number.isFinite(n)&&n>=0&&n<=16?n:4;}
 function loadPrefs(){try{const p=JSON.parse(localStorage.getItem(PREF)||'{}');if(['auto','firewater','justfloat'].includes(p.protocol))protocol=p.protocol;if([0,1,2,3,4,5,6,7,8,12,16].includes(p.channels))channels=p.channels;if([256,512,1024,2048].includes(p.windowPoints))windowPoints=p.windowPoints;}catch(_){}}
 function savePrefs(){try{localStorage.setItem(PREF,JSON.stringify({protocol,channels,windowPoints}));}catch(_){} }
 function applyPrefs(){loadPrefs();$('uartWaveProtocol').value=protocol;$('uartWaveChannels').value=String(channels);$('uartWaveWindow').value=String(windowPoints);}
 function add(values,kind){
  if(!values.length || !values.every(Number.isFinite))return;
  const width=channels || Math.min(maxChannels,values.length);
  if(values.length<width)return;
  inferredChannels=width;
  const row=values.slice(0,width);
  const index=(sampleStart+sampleCount)%maxSamples;
  sampleStore[index]=row;
  if(sampleCount===maxSamples)sampleStart=(sampleStart+1)%maxSamples;
  else sampleCount++;
  lastValues=row;frameCount++;detected=kind;
 }
 function parseFire(bytes){
  const lines=decoder.decode(bytes).split(/[\r\n]/);
  for(let i=0;i<lines.length;i++){
   const part=lines[i];
   if(fireText.length+part.length>maxTextLine)skipTextLine=true;
   if(!skipTextLine)fireText+=part;
   if(i===lines.length-1)break;
   const line=fireText.trim();
   if(line&&!skipTextLine)add(line.split(/[;,\t ]+/).map(Number),'FireWater');
   fireText='';skipTextLine=false;
  }
 }
 function markerAt(a,i){return a[i]===0&&a[i+1]===0&&a[i+2]===0x80&&a[i+3]===0x7f;}
 function parseJust(bytes){
  const previous=justBytes.length;
  const joined=new Uint8Array(previous+bytes.length);
  joined.set(justBytes);joined.set(bytes,previous);
  const view=new DataView(joined.buffer);
  let start=0;
  // A delimiter can straddle two packets. No earlier prefix needs rescanning.
  for(let i=Math.max(0,previous-3);i+3<joined.length;i++){
   if(!markerAt(joined,i))continue;
   const length=i-start;
   const width=channels || (incompleteBinaryFrame ? 0 : length/4);
   if(Number.isInteger(width)&&width>=1&&width<=maxChannels&&length>=width*4){
    const values=[];
    for(let pos=i-width*4;pos<i;pos+=4)values.push(view.getFloat32(pos,true));
    add(values,'JustFloat');
   }
   start=i+4;i+=3;incompleteBinaryFrame=false;
  }
  const keep=maxChannels*4+3;
  if(joined.length-start>keep)incompleteBinaryFrame=true;
  justBytes=joined.slice(Math.max(start,joined.length-keep));
 }
 function ingest(bytes){
  if(!window.uartMode || !bytes.length)return;
  const before=frameCount;
  const mode=protocol==='auto'?detected:protocol;
  if(mode==='justfloat'||mode==='JustFloat')parseJust(bytes);
  else if(mode==='firewater'||mode==='FireWater')parseFire(bytes);
  else {
   parseJust(bytes);
   if(!detected)parseFire(bytes);
  }
  if(frameCount===before)return;
  const now=performance.now();
  if(!rateAt)rateAt=now;
  const elapsed=now-rateAt;
  if(elapsed>=500){sampleRate=(frameCount-rateFrames)*1000/elapsed;rateFrames=frameCount;rateAt=now;}
  status.className='uart-wave-status ready';
  status.textContent=`${detected} · ${frameCount} 帧${sampleRate?' · '+sampleRate.toFixed(1)+' Hz':''} · 最近 ${Math.min(windowPoints,sampleCount)} 点`;
  renderValues();
  if(!paused)requestDraw();
 }
 function renderValues(){values.replaceChildren();if(!lastValues.length){const empty=document.createElement('span');empty.className='uart-wave-empty';empty.textContent='尚未解析到完整波形帧';values.append(empty);return}lastValues.forEach((v,i)=>{const el=document.createElement('span');el.className='uart-wave-value';el.innerHTML=`CH${i+1} <b>${Number.isFinite(v)?v.toFixed(4):'—'}</b>`;values.append(el);});}
 function draw(){paint=0;const [w,h]=clearCanvas();if(!sampleCount){ctx.fillStyle=labelColor;ctx.font='12px system-ui';ctx.fillText('等待完整帧…',14,28);return}const count=Math.min(windowPoints,sampleCount),first=(sampleStart+sampleCount-count)%maxSamples;const rowAt=i=>sampleStore[(first+i)%maxSamples];let min=Infinity,max=-Infinity;for(let i=0;i<count;i++)for(const v of rowAt(i)){if(Number.isFinite(v)){min=Math.min(min,v);max=Math.max(max,v);}}if(!Number.isFinite(min)||!Number.isFinite(max))return;if(min===max){min-=1;max+=1}const pad={l:42,r:10,t:12,b:22},cw=Math.max(1,w-pad.l-pad.r),ch=h-pad.t-pad.b;ctx.font='10px monospace';ctx.strokeStyle=grid;ctx.fillStyle=labelColor;ctx.lineWidth=1;for(let i=0;i<=4;i++){const y=pad.t+ch*i/4;ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();const label=(max-(max-min)*i/4).toPrecision(5);ctx.fillText(label,4,y+3)}ctx.fillText(`0`,pad.l-3,h-5);ctx.fillText(String(count),w-pad.r-18,h-5);for(let c=0;c<(channels||inferredChannels);c++){ctx.strokeStyle=colors[c%colors.length];ctx.lineWidth=1.6;ctx.beginPath();let started=false;for(let i=0;i<count;i++){const v=rowAt(i)[c];if(!Number.isFinite(v)){started=false;continue}const x=pad.l+(count===1?0:i*cw/(count-1)),y=pad.t+(max-v)*ch/(max-min);if(!started){ctx.moveTo(x,y);started=true}else ctx.lineTo(x,y)}ctx.stroke();}}
 function requestDraw(){if(paint)return;paint=requestAnimationFrame(draw)}
 $('uartWaveProtocol').onchange=()=>{protocol=$('uartWaveProtocol').value;savePrefs();reset();};$('uartWaveChannels').onchange=()=>{channels=selectedChannels();savePrefs();reset();};$('uartWaveWindow').onchange=()=>{windowPoints=Number($('uartWaveWindow').value)||512;savePrefs();requestDraw();};$('uartWavePause').onclick=()=>{paused=!paused;$('uartWavePause').textContent=paused?'继续波形':'暂停波形';if(!paused)requestDraw();};
 new ResizeObserver(()=>requestDraw()).observe(canvas);window.addEventListener('resize',()=>requestDraw());
 window.uartWaveformBytes=ingest;window.uartWaveformReset=reset;window.uartWaveformState=()=>({protocol,channels:channels||inferredChannels,detected,frames:frameCount,samples:sampleCount,sampleRate,windowPoints,paused});applyPrefs();reset();
})();
