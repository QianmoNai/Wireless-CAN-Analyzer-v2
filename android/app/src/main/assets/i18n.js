// Interface language for the shared pages (Android WebView and Qt desktop).
// The pages keep their Chinese source text; in English mode every visible
// string is mapped through i18n_en.js when it reaches the DOM, so protocol,
// state and firmware behaviour never depend on the display language.
// The dictionary (about 170 KB) is only fetched and parsed once English is
// chosen; a page in Chinese never reads it.
// The same matching rules are implemented in desktop/can_scope/i18n.py and
// android/.../I18n.java for native dialogs, menus and notifications.
(()=>{
'use strict';
// i18n_en.js sits next to this file.
const self=typeof document!=='undefined'&&document.currentScript;
const DICTIONARY_URL=self&&self.src?self.src.replace(/i18n\.js(?:[?#].*)?$/,'i18n_en.js'):'i18n_en.js';
const CJK=/[㐀-鿿豈-﫿]/;
// Run-time numbers, IDs and versions are matched as {0}, {1}… (a token holding a digit).
const DIGIT_TOKEN=/[A-Za-z0-9_.+\-:/%#×]*\d[A-Za-z0-9_.+\-:/%#×]*/g;
// Composite messages are split into lines/clauses first, then into phrases.
const SPLIT_COARSE=/(\s*[；\n]\s*)/;
const SPLIT=/(\s*[：，。、！？]\s*|\s+·\s+|\s*[（）「」]\s*)/;
// Every clause break at once, for joining neighbouring pieces back into a known sentence.
const SPLIT_ALL=/(\s*[。！？]\s+·\s+|\s*[；\n]\s*|\s*[：，。、！？]\s*|\s+·\s+|\s*[（）「」]\s*)/,MERGE=6;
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
   // A value never spans a clause or line break; longer text falls back to
   // splitting. A value at either end may be empty ('' + '位置为…').
   const holes=strict=>literal.map(escapeRegExp).reduce((re,part,i)=>{
    if(!i)return part;
    const edge=(i===1&&literal[0]==='')||(i===literal.length-1&&part==='');
    return re+(strict?'([^；\\n]'+(edge?'*?':'+?')+')':'([\\s\\S]'+(edge?'*?':'+?')+')')+part;
   },'');
   const source='^'+holes(true)+'$';
   const order=(key.match(/\{s(\d+)\}/g)||[]).map(m=>+m.slice(2,-1));
   const any='^'+holes(false)+'$';
   patterns.push({re:new RegExp(source),any:new RegExp(any),hint,order,out:value,weight:literal.join('').length,lead:literal[0]===''});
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
   if(!m)continue;
   const out=p.out.replace(/\{s(\d+)\}/g,(whole,i)=>{const at=p.order.indexOf(+i);return at<0?whole:fillValue(m[at+1])});
   return m.slice(1).some(v=>v==='')?tidyEmpty(out,p.lead&&m[1]===''):out;
  }
  return null;
 };
 found=viaPattern(true);
 if(found!==null)return found;
 const split=splitTranslate(core);
 if(!CJK.test(split))return split;
 // A value may itself hold a clause break: retry with values spanning it.
 found=viaPattern(false);
 if(found!==null&&!CJK.test(found))return found;
 // A known sentence that holds a clause break of its own, joined to other
 // pieces: "已识别 v2 C5 · v1 通信协议兼容 · 双路 CAN".
 const merged=mergeTranslate(core);
 return merged!==null?merged:split;
}
// Dictionary text for a whole piece (exact or with its numbers), else undefined.
function known(text){
 const found=exact.get(text);
 if(found!==undefined)return found;
 const {template,tokens}=digitTemplate(text);
 if(!tokens.length)return undefined;
 const out=digit.get(template);
 return out===undefined?undefined:out.replace(/\{(\d+)\}/g,(m,i)=>tokens[+i]!==undefined?tokens[+i]:m);
}
function mergeTranslate(core){
 const parts=core.split(SPLIT_ALL);
 if(parts.length<5)return null;
 const pieces=[];let joinedAny=false;
 for(let i=0;i<parts.length;){
  if(i%2){pieces.push(parts[i]);i++;continue}
  let hit=false;
  for(let j=Math.min(parts.length-1,i+2*(MERGE-1));j>i;j-=2){
   const joined=parts.slice(i,j+1).join('').trim();
   let found=known(joined);
   // A sentence's own full stop may sit in the break that follows it: "…固件。 · 双路 CAN".
   const end=j+1<parts.length?parts[j+1].trimStart().charAt(0):'';
   if(found===undefined&&(end==='。'||end==='！'||end==='？')){
    found=known(joined+end);
    if(found!==undefined)parts[j+1]=parts[j+1].trimStart().slice(1);
   }
   if(found!==undefined){pieces.push(found);i=j+1;joinedAny=true;hit=true;break}
  }
  if(!hit){pieces.push(translate(parts[i]));i++}
 }
 if(!joinedAny)return null;
 const out=assemble(pieces);
 return CJK.test(out)?null:out;
}
// An empty value at an end leaves its spacing behind: " position is…" -> "Position is…".
function tidyEmpty(text,lead){
 const out=text.replace(/[ \t]{2,}/g,' ').replace(/^[\s·]+|[\s·]+$/g,'');
 return lead?out.charAt(0).toUpperCase()+out.slice(1):out;
}
// A spliced-in value keeps its own spelling (a file name such as "fw、a.bin"
// stays as it is); only a translated value, or a plain list such as "1、2",
// gets English list commas.
const LIST_ONLY=/^[A-Za-z0-9#+\-]+(?:\s*[、，]\s*[A-Za-z0-9#+\-]+)+$/;
function fillValue(value){
 const out=translate(value);
 if(CJK.test(out))return out;
 return out!==value||LIST_ONLY.test(value)?out.replace(/\s*[、，]\s*/g,', '):out;
}
function splitTranslate(core){
 let parts=core.split(SPLIT_COARSE);
 if(parts.length===1)parts=core.split(SPLIT);
 if(parts.length===1)return core;
 return assemble(parts.map((part,i)=>i%2?part:translate(part)));
}
// Join translated pieces (even places) with English forms of the breaks between them.
function assemble(parts){
 let out='';
 for(let i=0;i<parts.length;i++){
  const part=parts[i];
  if(i%2===0){out+=part;continue}
  const mark=part.trim(),lines=(part.match(/\n/g)||[]).length;
  if(!mark)out+=lines?'\n'.repeat(lines):part;
  else{const mapped=SEP_MAP[mark]!==undefined?SEP_MAP[mark]:part;out+=lines?mapped.trimEnd()+'\n'.repeat(lines):mapped}
 }
 return out.replace(/ +([,.;:!?)])/g,'$1').replace(/\( +/g,'(').replace(/[ \t]{2,}/g,' ').replace(/[ \t]+\n/g,'\n').replace(/\n[ \t]+/g,'\n').trim();
}
// User data (device and Wi-Fi names, received text, file names) is wrapped in
// Unicode isolates U+2068…U+2069 by raw(); it is never translated and stays
// where it was in the sentence.
const RAW=/\u2068[^\u2068\u2069]*\u2069/g,RAW_BASE=0xE100,RAW_MAX=0x1700;
function raw(value){return '\u2068'+String(value==null?'':value).replace(/[\u2068\u2069]/g,'')+'\u2069'}
function translate(text){
 if(typeof text!=='string'||!CJK.test(text))return text;
 if(text.indexOf('\u2068')>=0){
  const kept=[];
  const masked=text.replace(RAW,m=>kept.length<RAW_MAX?(kept.push(m),String.fromCharCode(RAW_BASE+kept.length-1)):m);
  if(!kept.length)return translatePlain(text);
  if(!CJK.test(masked))return text;
  return translatePlain(masked).replace(/[\uE100-\uF7FF]/g,c=>{const i=c.charCodeAt(0)-RAW_BASE;return i<kept.length?kept[i]:c});
 }
 return translatePlain(text);
}
function translatePlain(text){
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
// ---------------------------------------------------------------- dictionary
let dictionary=null,dictionaryRequested=false;
function takeDictionary(dict){
 if(dictionary!==null||!dict||typeof dict!=='object')return false;
 dictionary=dict;load(dict);cache.clear();
 return true;
}
// i18n_en.js assigns window.CAN_I18N_EN; catching that assignment applies the
// waiting English choice as soon as the dictionary has run, whichever way it was loaded.
const preloaded=window.CAN_I18N_EN;
try{
 Object.defineProperty(window,'CAN_I18N_EN',{configurable:true,enumerable:true,
  get(){return dictionary===null?undefined:dictionary},
  set(value){if(takeDictionary(value)&&window.applyAppLanguage)window.applyAppLanguage(preference)}});
}catch(e){}
if(preloaded)takeDictionary(preloaded);
function dictionaryArrived(){if(takeDictionary(window.CAN_I18N_EN)&&window.applyAppLanguage)window.applyAppLanguage(preference)}
// While the page is still being parsed (English chosen before the page
// opened) the dictionary is written in right after this script, so it has run
// before any page script does. Later (English chosen in settings) it loads in
// the background and the page switches once it has run.
function requestDictionary(){
 if(dictionary!==null||dictionaryRequested||typeof document==='undefined')return;
 dictionaryRequested=true;
 const current=document.currentScript;
 if(document.readyState==='loading'&&current&&!current.async&&!current.defer&&typeof document.write==='function'){
  document.write('<script src="'+DICTIONARY_URL.replace(/"/g,'&quot;')+'"><\/script>');
  // A script written in while parsing has no error callback. By
  // DOMContentLoaded it has either run or failed; if it failed, release the
  // lock and try once more in the background. If that fails too, its error
  // callback releases the lock, so choosing English again asks once more.
  document.addEventListener('DOMContentLoaded',()=>{
   if(dictionary!==null)return;
   dictionaryRequested=false;
   if((preference==='auto'?systemLanguage:preference)==='en')requestDictionary();
  },{once:true});
  return;
 }
 const script=document.createElement('script');
 script.src=DICTIONARY_URL;
 script.onload=dictionaryArrived;
 script.onerror=()=>{dictionaryRequested=false;script.remove()};
 (document.head||document.documentElement).appendChild(script);
}

// ---------------------------------------------------------------- DOM
const ATTRS=['title','placeholder','aria-label','alt','label','data-swipe-label'];
const textSource=new WeakMap(); // Text -> {src,out}
const attrSource=new WeakMap(); // Element -> {name:{src,out}}
// Text typed or pasted by the user (and code) is never translated; a
// textarea's placeholder and labels still are. Text inside [data-i18n-raw]
// (received data, names) is user data too, while that element's own labels
// such as aria-label are still translated.
function skipped(node){
 const el=node.nodeType===1?node:node.parentElement;
 if(!el)return true;
 return !!el.closest(node.nodeType===1?'[translate="no"],[data-i18n-skip]':'script,style,textarea,[translate="no"],[data-i18n-skip],[data-i18n-raw],[contenteditable="true"]');
}
// User data shown inside a text node (a device or motor name, a Wi-Fi name)
// is registered with keep(); those parts stay as they are in either language.
// Text that holds user data (device, motor and Wi-Fi names) is registered with
// the same text marked by raw() at the places where the data was inserted:
// only those places are kept, the fixed words around them still translate.
const keptText=new WeakMap(); // Text -> marked source
const keptAttr=new WeakMap(); // Element -> {name: marked source}
function plain(text){return String(text==null?'':text).replace(/[⁨⁩]/g,'')}
function textNodes(root){
 if(!root)return [];
 if(root.nodeType===3)return [root];
 const list=[],walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
 for(let node=walker.nextNode();node;node=walker.nextNode())list.push(node);
 return list;
}
function sourceOf(node){const rec=textSource.get(node);return rec&&node.data===rec.out?rec.src:node.data}
// Register `marked` for the text node(s) of root that show its plain text.
function keep(root,marked){
 const text=plain(marked),keepIt=marked!==text;
 for(const node of textNodes(root)){
  if(sourceOf(node)!==text)continue;
  if(keepIt){if(keptText.get(node)===marked)continue;keptText.set(node,marked)}
  else if(keptText.has(node))keptText.delete(node);else continue;
  const rec=textSource.get(node);if(rec&&node.data===rec.out){textSource.delete(node);node.data=rec.src}
  syncText(node);
 }
}
function keepAttr(el,name,marked){
 if(!el||el.nodeType!==1)return;
 const text=plain(marked);let map=keptAttr.get(el);
 if(marked!==text){if(!map)keptAttr.set(el,map={});map[name]=marked}else if(map)delete map[name];
 const recs=attrSource.get(el);
 if(recs&&recs[name]&&el.getAttribute(name)===recs[name].out){el.setAttribute(name,recs[name].src);delete recs[name]}
 if(el.getAttribute(name)!==text)el.setAttribute(name,text);else syncAttr(el,name);
}
// Translation of a source text: with its registered marks when they still describe it.
function translateMarked(text,marked){
 return marked!==undefined&&plain(marked)===text?plain(translate(marked)):t(text);
}
// The source text of an element with its registered marks, for building a longer line from it.
function marked(root){return textNodes(root).map(node=>{const src=sourceOf(node),m=keptText.get(node);return m!==undefined&&plain(m)===src?m:src}).join('')}
// The Chinese source text of an element as the page wrote it, in either language.
function source(root){return textNodes(root).map(sourceOf).join('')}
function syncText(node){
 const rec=textSource.get(node),data=node.data;
 if(rec&&data===rec.out){
  if(language==='en')return;
  textSource.delete(node);node.data=rec.src;return;
 }
 if(rec)textSource.delete(node);
 if(language!=='en'||!CJK.test(data)||skipped(node))return;
 const out=translateMarked(data,keptText.get(node));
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
 const map=keptAttr.get(el);
 const out=translateMarked(value,map&&map[name]);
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
 try{if(preference==='auto')localStorage.removeItem(STORAGE_KEY);else localStorage.setItem(STORAGE_KEY,preference)}catch(e){}
 // English waits for its dictionary; the page stays as it is until then.
 if(next==='en'&&dictionary===null){requestDictionary();syncButtons();return language}
 const changed=next!==language;
 language=next;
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
  if(qtDesktop()){const bridge=window.CanAndroid||window.HomeAndroid;if(bridge)bridge.setLanguage(next)}
  else for(const bridge of [window.CanAndroid,window.HomeAndroid]){if(bridge&&typeof bridge.setLanguage==='function'){bridge.setLanguage(next);break}}
 }catch(e){}
 return next;
};
window.canI18n=Object.freeze({t,translate,raw,plain,keep,keepAttr,marked,source,language:()=>language,preference:()=>preference});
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
