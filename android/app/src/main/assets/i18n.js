// Interface language for the shared pages (Android WebView and Qt desktop).
// The pages keep their Chinese source text; in English mode every visible
// string is mapped through i18n_en.js when it reaches the DOM, so protocol,
// state and firmware behaviour never depend on the display language.
// The same matching rules are implemented in desktop/can_scope/i18n.py and
// android/.../I18n.java for native dialogs, menus and notifications.
(()=>{
'use strict';
const CJK=/[㐀-鿿豈-﫿]/;
// Run-time numbers, IDs and versions are matched as {0}, {1}… (a token holding a digit).
const DIGIT_TOKEN=/[A-Za-z0-9_.+\-:/%#×]*\d[A-Za-z0-9_.+\-:/%#×]*/g;
// Composite messages are split into lines/clauses first, then into phrases.
const SPLIT_COARSE=/(\s*[；\n]\s*)/;
const SPLIT=/(\s*[：，。、！？]\s*|\s+·\s+|\s*[（）「」]\s*)/;
const SEP_MAP={'：':': ','；':'; ','，':', ','。':'. ','、':', ','！':'! ','？':'? ','（':' (','）':') ','「':'"','」':'"','·':' · '};
const STORAGE_KEY='canScopeLanguageV1';
const exact=new Map(),digit=new Map(),patterns=[];
const cache=new Map();
let language='zh',preference='auto';

function digitTemplate(text){
 const tokens=[];
 const template=text.replace(DIGIT_TOKEN,token=>{tokens.push(token);return '{'+(tokens.length-1)+'}'});
 return {template,tokens};
}
function escapeRegExp(text){return text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')}
function load(dict){
 for(const key of Object.keys(dict||{})){
  const value=dict[key];
  if(typeof value!=='string'||!value)continue;
  if(/\{s\d+\}/.test(key)){
   const literal=key.split(/\{s\d+\}/);
   const hint=literal.join(' ').split(/[^㐀-鿿豈-﫿]+/).sort((a,b)=>b.length-a.length)[0]||'';
   // A value never spans a clause or line break; longer text falls back to splitting.
   const source='^'+literal.map(escapeRegExp).join('([^；\\n]+?)')+'$';
   const order=(key.match(/\{s(\d+)\}/g)||[]).map(m=>+m.slice(2,-1));
   const any='^'+literal.map(escapeRegExp).join('([\\s\\S]+?)')+'$';
   patterns.push({re:new RegExp(source),any:new RegExp(any),hint,order,out:value,weight:literal.join('').length});
   continue;
  }
  exact.set(key,value);
  const {template,tokens}=digitTemplate(key);
  if(!tokens.length||digit.has(template))continue;
  // Put the same placeholders into the English text, in order.
  let out=value,from=0,ok=true;
  for(let i=0;i<tokens.length;i++){
   const at=out.indexOf(tokens[i],from);
   if(at<0){ok=false;break}
   const mark='{'+i+'}';
   out=out.slice(0,at)+mark+out.slice(at+tokens[i].length);from=at+mark.length;
  }
  if(ok)digit.set(template,out);
 }
 patterns.sort((a,b)=>b.weight-a.weight);
}
function translateCore(core){
 if(!CJK.test(core))return core;
 let found=exact.get(core);
 if(found!==undefined)return found;
 const {template,tokens}=digitTemplate(core);
 if(tokens.length){found=digit.get(template);if(found!==undefined)return found.replace(/\{(\d+)\}/g,(m,i)=>tokens[+i]!==undefined?tokens[+i]:m)}
 const viaPattern=strict=>{
  for(const p of patterns){
   if(p.hint&&core.indexOf(p.hint)<0)continue;
   const m=(strict?p.re:p.any).exec(core);
   if(m)return p.out.replace(/\{s(\d+)\}/g,(whole,i)=>{const at=p.order.indexOf(+i);return at<0?whole:fillValue(m[at+1])});
  }
  return null;
 };
 found=viaPattern(true);
 if(found!==null)return found;
 const split=splitTranslate(core);
 if(!CJK.test(split))return split;
 // A value may itself hold a clause break: retry with values spanning it.
 found=viaPattern(false);
 return found!==null&&!CJK.test(found)?found:split;
}
// A spliced-in value such as "1、2" reads as "1, 2" once it holds no Chinese.
function fillValue(value){const out=translate(value);return CJK.test(out)?out:out.replace(/\s*[、，]\s*/g,', ')}
function splitTranslate(core){
 let parts=core.split(SPLIT_COARSE);
 if(parts.length===1)parts=core.split(SPLIT);
 if(parts.length>1){
  let out='';
  for(let i=0;i<parts.length;i++){
   const part=parts[i];
   if(i%2===0){out+=translate(part);continue}
   const mark=part.trim(),lines=(part.match(/\n/g)||[]).length;
   if(!mark)out+=lines?'\n'.repeat(lines):part;
   else{const mapped=SEP_MAP[mark]!==undefined?SEP_MAP[mark]:part;out+=lines?mapped.trimEnd()+'\n'.repeat(lines):mapped}
  }
  return out.replace(/ +([,.;:!?)])/g,'$1').replace(/\( +/g,'(').replace(/[ \t]{2,}/g,' ').replace(/[ \t]+\n/g,'\n').replace(/\n[ \t]+/g,'\n').trim();
 }
 return core;
}
function translate(text){
 if(typeof text!=='string'||!CJK.test(text))return text;
 const m=/^(\s*)([\s\S]*?)(\s*)$/.exec(text);
 return m[1]+translateCore(m[2])+m[3];
}
// Display text for the current language; Chinese mode returns the text unchanged.
function t(text){
 if(language!=='en'||typeof text!=='string'||!CJK.test(text))return text;
 let out=cache.get(text);
 if(out===undefined){
  out=translate(text);
  if(cache.size>4000)cache.clear();
  cache.set(text,out);
 }
 return out;
}
load(window.CAN_I18N_EN);

// ---------------------------------------------------------------- DOM
const ATTRS=['title','placeholder','aria-label','alt','label','data-swipe-label'];
const textSource=new WeakMap(); // Text -> {src,out}
const attrSource=new WeakMap(); // Element -> {name:{src,out}}
// Text typed or pasted by the user (and code) is never translated; a
// textarea's placeholder and labels still are.
function skipped(node){
 const el=node.nodeType===1?node:node.parentElement;
 if(!el)return true;
 return !!el.closest(node.nodeType===1?'[translate="no"],[data-i18n-skip]':'script,style,textarea,[translate="no"],[data-i18n-skip],[contenteditable="true"]');
}
function syncText(node){
 const rec=textSource.get(node),data=node.data;
 if(rec&&data===rec.out){
  if(language==='en')return;
  textSource.delete(node);node.data=rec.src;return;
 }
 if(rec)textSource.delete(node);
 if(language!=='en'||!CJK.test(data)||skipped(node))return;
 const out=t(data);
 if(out===data)return;
 textSource.set(node,{src:data,out});
 node.data=out;
}
function syncAttr(el,name){
 if(!el.hasAttribute(name))return;
 let recs=attrSource.get(el);
 const value=el.getAttribute(name),rec=recs&&recs[name];
 if(rec&&value===rec.out){
  if(language==='en')return;
  delete recs[name];el.setAttribute(name,rec.src);return;
 }
 if(rec)delete recs[name];
 if(language!=='en'||!CJK.test(value)||skipped(el))return;
 const out=t(value);
 if(out===value)return;
 if(!recs)attrSource.set(el,recs={});
 recs[name]={src:value,out};
 el.setAttribute(name,out);
}
function syncTree(root){
 if(!root)return;
 if(root.nodeType===3){syncText(root);return}
 if(root.nodeType!==1&&root.nodeType!==9&&root.nodeType!==11)return;
 if(root.nodeType===1)for(const name of ATTRS)syncAttr(root,name);
 const walker=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
 for(let node=walker.nextNode();node;node=walker.nextNode()){
  if(node.nodeType===3)syncText(node);
  else for(const name of ATTRS)if(node.hasAttribute(name))syncAttr(node,name);
 }
}
const observer=typeof MutationObserver==='function'?new MutationObserver(records=>{
 for(const r of records){
  if(r.type==='characterData')syncText(r.target);
  else if(r.type==='attributes')syncAttr(r.target,r.attributeName);
  else for(const node of r.addedNodes)syncTree(node);
 }
}):null;
function observe(on){
 if(!observer)return;
 if(on)observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:ATTRS});
 else{observer.takeRecords();observer.disconnect()}
}

// ---------------------------------------------------------------- language choice
function normalizePreference(value){return value==='zh'||value==='en'?value:'auto'}
function normalizeLanguage(value){return /^en/i.test(String(value||''))?'en':'zh'}
function qtDesktop(){return !!(window.qt&&window.qt.webChannelTransport)}
// The native shell owns the choice and the system language; a page opened on
// its own (tests, previews) keeps Chinese unless a choice was stored here.
function hostLanguage(){
 if(window.CAN_SCOPE_LANGUAGE&&typeof window.CAN_SCOPE_LANGUAGE==='object')return window.CAN_SCOPE_LANGUAGE;
 if(qtDesktop())return null;
 for(const bridge of [window.CanAndroid,window.HomeAndroid]){
  if(bridge&&typeof bridge.getLanguage==='function'){try{const v=JSON.parse(bridge.getLanguage());if(v&&typeof v==='object')return v}catch(e){}}
 }
 return null;
}
let systemLanguage='zh';
function storedPreference(){try{return normalizePreference(localStorage.getItem(STORAGE_KEY))}catch(e){return 'auto'}}
function syncButtons(){
 document.querySelectorAll('[data-language-option]').forEach(btn=>{
  const active=btn.dataset.languageOption===preference;
  btn.setAttribute('aria-pressed',String(active));btn.classList.toggle('active',active);
 });
}
// Apply a preference (auto/zh/en); `system` is the host's system language.
window.applyAppLanguage=function(pref,system){
 preference=normalizePreference(pref);
 if(system!==undefined&&system!==null)systemLanguage=normalizeLanguage(system);
 const next=preference==='auto'?systemLanguage:preference;
 const changed=next!==language;
 language=next;
 try{if(preference==='auto')localStorage.removeItem(STORAGE_KEY);else localStorage.setItem(STORAGE_KEY,preference)}catch(e){}
 document.documentElement.lang=language==='en'?'en':'zh-CN';
 if(changed&&document.documentElement){observe(false);syncTree(document.documentElement);}
 observe(language==='en');
 syncButtons();
 if(changed)window.dispatchEvent(new CustomEvent('can-language-change',{detail:{language,preference}}));
 return language;
};
window.setAppLanguage=function(pref){
 const next=normalizePreference(pref);
 window.applyAppLanguage(next);
 try{
  if(qtDesktop()){if(window.CanAndroid)window.CanAndroid.setLanguage(next)}
  else for(const bridge of [window.CanAndroid,window.HomeAndroid]){if(bridge&&typeof bridge.setLanguage==='function'){bridge.setLanguage(next);break}}
 }catch(e){}
 return next;
};
window.canI18n=Object.freeze({t,translate,language:()=>language,preference:()=>preference});
// Native-looking dialogs raised from the page show the same language.
for(const name of ['alert','confirm','prompt']){
 const original=window[name];
 if(typeof original==='function')window[name]=function(message,...rest){return original.call(window,t(message),...rest)};
}
const host=hostLanguage();
if(host){systemLanguage=normalizeLanguage(host.system);preference=normalizePreference(host.pref)}
else preference=storedPreference();
window.applyAppLanguage(preference);
document.addEventListener('DOMContentLoaded',()=>{if(language==='en')syncTree(document.documentElement);syncButtons()});
})();
