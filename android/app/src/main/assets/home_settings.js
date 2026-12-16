'use strict';
// 首页的「应用设置」：语言、外观和开发者模式对所有设备生效，所以不必先添加或打开设备。
// Relies on home.js (callNative, themeChannel, lastAppearance, normalizeAccent, ACCENT_PRESETS).
(()=>{
const homeMain=$('homeMain'),page=$('appSettings'),openButton=$('openAppSettings'),closeButton=$('closeAppSettings'),title=$('appSettingsTitle');
// Same choices and defaults as monitor.js; the first choice is the plain look, APPEARANCE_DEFAULTS starts a fresh install.
const APPEARANCE_OPTIONS={darkSurface:['black','gray','tinted'],radius:['standard','compact','round'],contrast:['standard','high'],glass:['off','light','strong'],fontSize:['standard','small','large'],density:['standard','compact'],motion:['standard','reduced']};
const APPEARANCE_DEFAULTS={glass:'strong'};
function normalizeAppearance(value){const v=value&&typeof value==='object'?value:{},out={};for(const key in APPEARANCE_OPTIONS){const choices=APPEARANCE_OPTIONS[key];out[key]=choices.includes(v[key])?v[key]:(APPEARANCE_DEFAULTS[key]||choices[0])}return out}
function syncPressed(selector,isActive){document.querySelectorAll(selector).forEach(btn=>{const active=!!isActive(btn);btn.setAttribute('aria-pressed',String(active));btn.classList.toggle('active',active)})}
function syncTheme(mode){syncPressed('#themeModeControl button[data-theme-option]',btn=>btn.dataset.themeOption===mode)}
function syncAccent(value){
 let preset=false;
 syncPressed('#accentControl button[data-accent-option]',btn=>{const active=normalizeAccent(btn.dataset.accentOption)===value;preset=preset||active;return active});
 const input=$('accentColor');if(input)input.value=value.toLowerCase();
 const custom=$('accentCustom');if(custom){custom.classList.toggle('active',!preset);custom.style.setProperty('--swatch',value)}
 const label=$('accentCustomLabel');if(label)label.textContent=preset?'自定义':value;
}
let currentAppearance=normalizeAppearance(lastAppearance);
function syncAppearance(value){syncPressed('button[data-appearance-key]',btn=>value[btn.dataset.appearanceKey]===btn.dataset.appearanceValue)}
// Keep the buttons in step whatever changed the setting: this page, a device page or the native shell.
const applyTheme=window.applyAppTheme,applyAccent=window.applyAppAccent,applyAppearance=window.applyAppAppearance;
window.applyAppTheme=function(mode,options){const next=applyTheme(mode,options);syncTheme(next);return next};
window.applyAppAccent=function(value,options){const next=applyAccent(value,options);syncAccent(next);return next};
window.applyAppAppearance=function(value){const next=normalizeAppearance(value);applyAppearance(next);currentAppearance=next;syncAppearance(next);return next};
window.getAppAppearance=function(){return Object.assign({},currentAppearance)};
window.setAppAppearance=function(partial){
 // Same as monitor.js: picking a 深色背景 while the interface is light also switches it to 深色.
 if(partial&&Object.keys(partial).length===1&&APPEARANCE_OPTIONS.darkSurface.includes(partial.darkSurface)&&resolveThemeMode(window.getAppTheme())!=='dark')window.setAppTheme('dark');
 const next=window.applyAppAppearance(Object.assign({},currentAppearance,partial));
 if(themeChannel){try{themeChannel.postMessage({appearance:next})}catch(e){}}
 callNative('setThemeAppearance',JSON.stringify(next));
 return next;
};
if(themeChannel)themeChannel.addEventListener('message',event=>{const data=event&&event.data;if(data&&data.appearance)window.applyAppAppearance(data.appearance)});
// Live preview while the colour picker is dragged; the change event saves the final pick.
window.previewCustomAccent=function(value){if(/^#[0-9a-fA-F]{6}$/.test(value))applyAccent(value,{persist:false})};
let statusTimer=0;
function showStatus(text){const node=$('appearanceStatus');if(!node)return;clearTimeout(statusTimer);node.textContent=text;statusTimer=setTimeout(()=>{node.textContent=''},4000)}
window.resetAppAppearance=function(){window.setAppTheme('auto');window.setAppAccent(ACCENT_PRESETS.cyan);window.setAppAppearance(normalizeAppearance({}));showStatus('已恢复默认外观')};
// In a light interface 深色背景 has no effect: dim it and say so (same as the device page).
function syncDarkSurfaceAvailability(){const light=resolveThemeMode(window.getAppTheme())!=='dark',group=$('darkSurfaceControl'),hint=$('darkSurfaceHint');if(group)group.classList.toggle('theme-inactive',light);if(hint)hint.hidden=!light}
window.addEventListener('can-theme-change',syncDarkSurfaceAvailability);
syncDarkSurfaceAvailability();
syncTheme(window.getAppTheme());syncAccent(normalizeAccent(window.getAppAccent()));syncAppearance(currentAppearance);

// 开发者模式：开关只反映原生端的结果，确认弹窗由原生端负责，取消后保持关闭。
const devSwitch=$('homeDeveloperSwitch'),devPanel=$('homeDeveloperPanel');
let developerMode=false;
window.homeDeveloperMode=function(enabled){developerMode=enabled===true;if(devSwitch)devSwitch.checked=developerMode};
if(devPanel)devPanel.hidden=!(window.HomeAndroid&&typeof HomeAndroid.setDeveloperMode==='function');
if(devSwitch)devSwitch.onchange=()=>{const wanted=devSwitch.checked;devSwitch.checked=developerMode;callNative('setDeveloperMode',wanted)};
if(window.HomeAndroid&&typeof HomeAndroid.getDeveloperMode==='function'){try{window.homeDeveloperMode(HomeAndroid.getDeveloperMode()===true)}catch(e){}}

let returnFocus=null;
function setOpen(open){
 if(open===!page.hidden)return;
 if(open)returnFocus=document.activeElement;
 page.hidden=!open;homeMain.hidden=open;
 openButton.setAttribute('aria-expanded',String(open));
 window.scrollTo(0,0);
 const target=open?title:(returnFocus&&returnFocus!==document.body&&document.contains(returnFocus)&&!returnFocus.closest('[hidden]')?returnFocus:openButton);
 try{target.focus({preventScroll:true})}catch(e){}
}
window.openAppSettings=()=>setOpen(true);
window.closeAppSettings=()=>setOpen(false);
// Android's back key closes this page before it leaves the app.
window.consumeHomeBack=function(){if(page.hidden)return false;setOpen(false);return true};
openButton.onclick=window.openAppSettings;closeButton.onclick=window.closeAppSettings;
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!page.hidden&&!event.defaultPrevented){event.preventDefault();setOpen(false)}});
})();
