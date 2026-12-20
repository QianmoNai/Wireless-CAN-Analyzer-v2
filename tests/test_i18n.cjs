// Interface language for the shared pages (i18n.js + i18n_en.js), without a browser:
// the same English as desktop i18n.py / Android I18n.java, and how the choice is resolved.
const fs=require('fs'),vm=require('vm'),{resolve}=require('path');
const assert=require('node:assert/strict');
const assets=resolve(__dirname,'../android/app/src/main/assets');
const samples=JSON.parse(fs.readFileSync(resolve(__dirname,'i18n_samples.json'),'utf8'));
const CJK=/[㐀-鿿豈-﫿]/;

// A page with an optional native host (`window.CAN_SCOPE_LANGUAGE` or a bridge with getLanguage).
function page({host,bridge,stored}={}){
 const storage=new Map(stored?[['canScopeLanguageV1',stored]]:[]);
 const calls=[],events=[];
 const window={CAN_SCOPE_LANGUAGE:host,CanAndroid:bridge,alert:m=>calls.push(['alert',m]),confirm:m=>(calls.push(['confirm',m]),true),
  dispatchEvent:e=>events.push(e.detail)};
 const document={documentElement:{lang:'zh-CN'},addEventListener(){},querySelectorAll:()=>[]};
 const ctx={window,document,localStorage:{getItem:k=>storage.has(k)?storage.get(k):null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)},
  CustomEvent:class{constructor(type,init){this.type=type;this.detail=init&&init.detail}},console};
 vm.createContext(ctx);
 for(const name of ['i18n_en.js','i18n.js'])vm.runInContext('var window=this.window;'+fs.readFileSync(resolve(assets,name),'utf8'),ctx,{filename:name});
 return {window,document,storage,calls,events};
}

// Shared samples: identical to the desktop and Android translators.
{
 const {window}=page({host:{pref:'en',system:'zh'}});
 for(const [source,english] of Object.entries(samples))assert.equal(window.canI18n.t(source),english,source);
 // Values marked raw() (file names, device names) keep their spelling; the marks are invisible isolates.
 const raw=window.canI18n.raw;
 assert.equal(window.canI18n.t('安装包：'+raw('fw、保存.zip')+'，未知大小').replace(/[\u2068\u2069]/g,''),'Package: fw、保存.zip, Unknown size');
 assert.equal(window.canI18n.t(raw('保存')).replace(/[\u2068\u2069]/g,''),'保存');
 // Every entry, with its values filled in, comes out without Chinese.
 for(const key of Object.keys(window.CAN_I18N_EN))for(const fill of ['12','abc']){
  const out=window.canI18n.t(key.replace(/\{s\d+\}/g,fill));
  assert.ok(!CJK.test(out),`${key} -> ${out}`);
 }
 for(const [key,value] of Object.entries(window.CAN_I18N_EN)){
  assert.ok(value&&!CJK.test(value),`English text for ${key}`);
  assert.deepEqual((value.match(/\{s\d+\}/g)||[]).sort(),(key.match(/\{s\d+\}/g)||[]).sort(),`placeholders of ${key}`);
 }
}
// A page opened on its own (tests, previews) stays Chinese.
{
 const {window,document}=page();
 assert.equal(window.canI18n.language(),'zh');assert.equal(window.canI18n.preference(),'auto');
 assert.equal(window.canI18n.t('保存'),'保存');assert.equal(document.documentElement.lang,'zh-CN');
}
// "auto" follows the host's system language; an explicit choice wins over it.
{
 assert.equal(page({host:{pref:'auto',system:'en'}}).window.canI18n.language(),'en');
 assert.equal(page({host:{pref:'auto',system:'zh'}}).window.canI18n.language(),'zh');
 assert.equal(page({host:{pref:'zh',system:'en'}}).window.canI18n.language(),'zh');
 const {window,document}=page({host:{pref:'en',system:'zh'}});
 assert.equal(window.canI18n.language(),'en');assert.equal(document.documentElement.lang,'en');
}
// Android: the bridge reports the choice; a choice made on the page is sent back to it.
{
 const sent=[];
 const bridge={getLanguage:()=>JSON.stringify({pref:'auto',system:'en'}),setLanguage:v=>sent.push(v)};
 const {window,storage,events}=page({bridge,stored:'zh'});
 assert.equal(window.canI18n.language(),'en','native choice wins over page storage');
 window.setAppLanguage('zh');
 assert.deepEqual(sent,['zh']);assert.equal(window.canI18n.language(),'zh');assert.equal(storage.get('canScopeLanguageV1'),'zh');
 assert.equal(events.at(-1).language,'zh');
 window.setAppLanguage('bogus');
 assert.deepEqual(sent,['zh','auto']);assert.equal(window.canI18n.language(),'en');assert.equal(storage.has('canScopeLanguageV1'),false);
 // A broken bridge answer falls back to the page's own choice.
 assert.equal(page({bridge:{getLanguage:()=>'not json'},stored:'en'}).window.canI18n.language(),'en');
}
// Dialogs raised by the page use the current language.
{
 const {window,calls}=page({host:{pref:'en',system:'zh'}});
 window.alert('保存');window.confirm('确认操作');
 assert.deepEqual(calls,[['alert','Save'],['confirm','Confirm action']]);
 window.applyAppLanguage('zh');window.alert('保存');
 assert.deepEqual(calls.at(-1),['alert','保存']);
}

// The dictionary is read only for English. A page that opens in Chinese never loads it;
// choosing English later loads it in the background and switches once it has run.
function lazyPage({host,readyState}){
 const written=[],appended=[],events=[];
 const window={CAN_SCOPE_LANGUAGE:host,dispatchEvent:e=>events.push(e.detail)};
 const head={appendChild:el=>appended.push(el)};
 const document={documentElement:{lang:'zh-CN'},head,readyState,currentScript:{src:'https://home.local/i18n.js',async:false,defer:false},
  listeners:{},addEventListener(type,fn){(this.listeners[type]=this.listeners[type]||[]).push(fn)},querySelectorAll:()=>[],write:html=>written.push(html),createElement:tag=>({tag,remove(){}})};
 const ctx={window,document,localStorage:{getItem:()=>null,setItem(){},removeItem(){}},
  CustomEvent:class{constructor(type,init){this.type=type;this.detail=init&&init.detail}},console};
 vm.createContext(ctx);
 vm.runInContext('var window=this.window;'+fs.readFileSync(resolve(assets,'i18n.js'),'utf8'),ctx,{filename:'i18n.js'});
 const runDictionary=()=>vm.runInContext('var window=this.window;'+fs.readFileSync(resolve(assets,'i18n_en.js'),'utf8'),ctx,{filename:'i18n_en.js'});
 const loaded=()=>{document.readyState='interactive';document.currentScript=null;for(const fn of document.listeners.DOMContentLoaded||[])fn()};
 return {window,document,written,appended,events,runDictionary,loaded};
}
{
 // Chinese: nothing is fetched, nothing is translated.
 const zh=lazyPage({host:{pref:'zh',system:'en'},readyState:'loading'});
 assert.deepEqual(zh.written,[]);assert.deepEqual(zh.appended,[]);
 assert.equal(zh.window.canI18n.language(),'zh');assert.equal(zh.window.CAN_I18N_EN,undefined);
 // English chosen in settings after the page loaded: a background script next to i18n.js,
 // and the page stays Chinese until it has run.
 zh.document.readyState='complete';zh.document.currentScript=null;
 assert.equal(zh.window.setAppLanguage('en'),'en');
 assert.equal(zh.appended.length,1);assert.equal(zh.appended[0].src,'https://home.local/i18n_en.js');
 assert.equal(zh.window.canI18n.language(),'zh');assert.equal(zh.window.canI18n.t('保存'),'保存');
 zh.window.setAppLanguage('en');assert.equal(zh.appended.length,1,'one request only');
 zh.runDictionary();
 assert.equal(zh.window.canI18n.language(),'en');assert.equal(zh.window.canI18n.t('保存'),'Save');
 assert.equal(zh.events.at(-1).language,'en');
 // Back to Chinese and English again: the loaded dictionary is reused.
 zh.window.applyAppLanguage('zh');zh.window.applyAppLanguage('en');
 assert.equal(zh.appended.length,1);assert.equal(zh.window.canI18n.language(),'en');
}
{
 // Switched back to Chinese before the dictionary arrived: it stays Chinese.
 const page2=lazyPage({host:{pref:'zh',system:'zh'},readyState:'complete'});
 page2.window.applyAppLanguage('en');page2.window.applyAppLanguage('zh');page2.runDictionary();
 assert.equal(page2.window.canI18n.language(),'zh');
}
{
 // English before the page opened: the dictionary is written in right after i18n.js,
 // so it runs before any page script.
 const en=lazyPage({host:{pref:'auto',system:'en'},readyState:'loading'});
 assert.deepEqual(en.written,['<script src="https://home.local/i18n_en.js"><\/script>']);
 assert.deepEqual(en.appended,[]);
 en.runDictionary();
 assert.equal(en.window.canI18n.language(),'en');assert.equal(en.window.canI18n.t('保存'),'Save');
}
{
 // English before the page opened, but the dictionary written in fails to load:
 // the page retries once in the background when it has loaded.
 const en=lazyPage({host:{pref:'auto',system:'en'},readyState:'loading'});
 assert.equal(en.written.length,1);
 en.loaded();
 assert.equal(en.appended.length,1,'retried after the parse-time load failed');
 assert.equal(en.window.canI18n.language(),'zh');
 en.runDictionary();en.appended[0].onload();
 assert.equal(en.window.canI18n.language(),'en');assert.equal(en.window.canI18n.t('保存'),'Save');
}
{
 // Both loads fail: switching to Chinese and back to English asks once more.
 const en=lazyPage({host:{pref:'auto',system:'en'},readyState:'loading'});
 en.loaded();assert.equal(en.appended.length,1);
 en.appended[0].onerror();
 en.window.setAppLanguage('zh');en.window.setAppLanguage('en');
 assert.equal(en.appended.length,2,'a later switch to English retries');
 en.window.setAppLanguage('en');assert.equal(en.appended.length,2,'still one request at a time');
 en.runDictionary();
 assert.equal(en.window.canI18n.language(),'en');
}
{
 // The parse-time load worked: no second request.
 const en=lazyPage({host:{pref:'auto',system:'en'},readyState:'loading'});
 en.runDictionary();en.loaded();
 assert.deepEqual(en.appended,[]);assert.equal(en.window.canI18n.language(),'en');
}
{
 // It failed but the user picked Chinese meanwhile: nothing is fetched until English is chosen.
 const zh=lazyPage({host:{pref:'auto',system:'en'},readyState:'loading'});
 zh.window.applyAppLanguage('zh');zh.loaded();
 assert.deepEqual(zh.appended,[]);
 zh.window.applyAppLanguage('en');assert.equal(zh.appended.length,1);
}
for(const name of ['index.html','home.html']){
 const html=fs.readFileSync(resolve(assets,name),'utf8');
 assert.ok(html.includes('<script src="i18n.js"></script>'),name);
 assert.ok(!html.includes('i18n_en.js'),`${name} must not load the English dictionary up front`);
}
console.log('PASS: page translator matches shared samples; every entry translates; language follows host, choice and storage; the dictionary loads only for English and is retried after a failed load.');
