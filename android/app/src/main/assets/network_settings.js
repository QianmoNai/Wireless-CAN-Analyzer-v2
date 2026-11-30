'use strict';
let transportMode='ble',wifiBusy=false;
function wifiNotice(message){if(message!==undefined)$('wifiResult').textContent=message;$('wifiResult').scrollIntoView({block:'nearest'})}
function refreshNetworkControls(){
 $('connectionMode').value=transportMode;$('transportBadge').textContent=transportMode==='usb'?'USB直连':transportMode==='wifi'?'Wi-Fi':'BLE';
 $('lanManual').hidden=transportMode!=='wifi';
 for(const id of ['wifiRefresh','wifiClear'])$(id).disabled=wifiBusy||!connected||!['ble','usb'].includes(transportMode);
 for(const id of ['wifiScan','wifiSave'])$(id).disabled=wifiBusy||!connected||transportMode!=='ble';
 $('wifiSave').title=transportMode==='usb'?'连接并保存 Wi-Fi 请使用 BLE':'';
 $('connectionMode').disabled=wifiBusy;$('wifiPassword').disabled=wifiBusy;$('wifiSsid').disabled=wifiBusy;$('wifiNetworks').disabled=wifiBusy;
}
function selectConnectionMode(value){invoke('connectionMode',value)}
function wifiRequest(op){
 if(wifiBusy)return;
 if(transportMode==='usb'&&(op===2||op===5)){wifiNotice('USB 可读取或清除 Wi-Fi 配置；扫描和配网请使用 BLE。');return;}
 const ssid=$('wifiSsid').value,password=$('wifiPassword').value;
 if(op===5){const count=new TextEncoder().encode(ssid).length;if(!count||count>32){wifiNotice('Wi-Fi 名称须为 1–32 个 UTF-8 字节');return;}if(password&&!(/^[\x20-\x7e]{8,63}$/.test(password)||/^[0-9a-fA-F]{64}$/.test(password))){wifiNotice('密码须为 8–63 个英文字符；开放网络留空');return;}}
 if(op===6&&!confirm('清除设备保存的 Wi-Fi 名称和密码？之后可通过蓝牙重新配置。'))return;
 wifiNotice('正在处理 Wi-Fi 配置…');
 invoke('wifiConfigure',op,ssid,password);if(op===5)$('wifiPassword').value='';
}
function wifiChannelLabel(channel){return Number.isInteger(channel)&&channel>=1&&channel<=14?' · 2.4 GHz · CH '+channel:Number.isInteger(channel)&&channel>=32&&channel<=177?' · 5 GHz · CH '+channel:'';}
function wifiSelect(){const value=$('wifiNetworks').value;if(value)$('wifiSsid').value=value;}
function connectManualLan(){invoke('connectLan',$('lanIp').value.trim());}
function decodeSsid(hex){try{return new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(hex.match(/.{2}/g)||[],x=>parseInt(x,16)))}catch(e){return '';}}
window.networkEvent=function(type,d){
 if(type==='networkMode'){if(typeof d.busy==='boolean')wifiBusy=d.busy;transportMode=d.mode==='usb'&&$('connectionMode').querySelector('option[value=usb]')?'usb':d.mode==='wifi'?'wifi':'ble';if(d.ip)$('lanIp').value=d.ip;$('wifiKnown').textContent=transportMode==='usb'?'USB 可读取或清除 Wi-Fi 配置；扫描和配网请使用 BLE。':d.id||d.ip?'已记录此设备的 Wi-Fi 连接信息':'通过蓝牙配网后可选择 Wi-Fi 连接';refreshNetworkControls();}
 else if(type==='wifiResult'){wifiBusy=!!d.busy;$('wifiResult').textContent=d.message||'';refreshNetworkControls();}
 else if(type==='wifiStatus'){const statuses=['未配置 / 待机','连接中','Wi-Fi 已连接','已断开','连接失败'];$('wifiState').textContent=(statuses[d.state]||'未知状态')+' · 设备模式：'+(d.transport==='usb'?'USB':d.mode?'Wi-Fi':'蓝牙')+(d.ip?' · IP '+d.ip:'');const ssid=decodeSsid(d.ssid||'');if(d.cleared){$('wifiSsid').value='';$('wifiPassword').value='';$('wifiNetworks').value='';$('lanIp').value='';}else if(ssid)$('wifiSsid').value=ssid;}
 else if(type==='wifiScan'){const select=$('wifiNetworks');select.replaceChildren(new Option('手动输入 / 隐藏网络',''));for(const row of d.rows||[]){const ssid=decodeSsid(row[0]);if(ssid)select.add(new Option(ssid+' · '+row[1]+' dBm'+wifiChannelLabel(row[3])+(row[2]===0?' · 开放':''),ssid));}}
};
const previousDeviceConnection=window.deviceConnection;
window.deviceConnection=function(){if(previousDeviceConnection)previousDeviceConnection();if(!connected)wifiBusy=false;refreshNetworkControls();invoke('networkState');};
refreshNetworkControls();invoke('networkState');
