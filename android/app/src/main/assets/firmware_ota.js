'use strict';
// Phone Wi-Fi OTA entry. Shown only where the native bridge offers it (the
// Android App); the desktop keeps its own menu and USB drag-and-drop paths.
let firmwareOtaBusy=false;
function firmwareOtaAvailable(){
 if(window.qt&&window.qt.webChannelTransport)return false;
 const bridge=typeof native==='function'?native():null;
 return !!(bridge&&typeof bridge.firmwareUpdate==='function');
}
function firmwareOtaReady(){return connected&&typeof transportMode!=='undefined'&&transportMode==='wifi';}
function refreshFirmwareOta(){
 const box=$('firmwareOta');if(!box)return;
 box.hidden=!firmwareOtaAvailable();if(box.hidden)return;
 const button=$('firmwareOtaButton');button.disabled=firmwareOtaBusy||!firmwareOtaReady();
 button.textContent=firmwareOtaBusy?'正在升级…':'选择 .bin 并通过 Wi-Fi 升级';
 if(!firmwareOtaBusy&&!$('firmwareOtaStatus').dataset.result)
  $('firmwareOtaStatus').textContent=firmwareOtaReady()?'选择本项目 C5 目标生成的 can_scope_v2mini.bin；确认后会暂停采集。':'先在「连接方式」选择局域网 Wi-Fi 并连接设备；蓝牙连接不能升级固件。';
}
function firmwareOtaStart(){
 if(firmwareOtaBusy||!firmwareOtaReady())return;
 delete $('firmwareOtaStatus').dataset.result;$('firmwareOtaProgress').hidden=true;
 invoke('firmwareUpdate');
}
function firmwareOtaEvent(type,d){
 const status=$('firmwareOtaStatus'),bar=$('firmwareOtaProgress');
 firmwareOtaBusy=type==='otaProgress'&&d.busy!==false;
 status.textContent=d.message||'';
 if(type==='otaResult'){status.dataset.result=d.ok?'ok':'fail';bar.hidden=true;}
 else{delete status.dataset.result;if(Number.isFinite(d.percent)){bar.hidden=false;bar.value=d.percent;}}
 status.classList.toggle('ota-ok',type==='otaResult'&&!!d.ok);
 status.classList.toggle('ota-fail',type==='otaResult'&&!d.ok);
 refreshFirmwareOta();
}
const previousNetworkEventForOta=window.networkEvent;
window.networkEvent=function(type,d){
 if(previousNetworkEventForOta)previousNetworkEventForOta(type,d);
 if(type==='otaProgress'||type==='otaResult')firmwareOtaEvent(type,d||{});
 else if(type==='networkMode'||type==='state')refreshFirmwareOta();
};
const previousDeviceConnectionForOta=window.deviceConnection;
window.deviceConnection=function(){if(previousDeviceConnectionForOta)previousDeviceConnectionForOta();refreshFirmwareOta();};
refreshFirmwareOta();
