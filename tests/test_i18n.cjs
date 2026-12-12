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
console.log('PASS: page translator matches shared samples; every entry translates; language follows host, choice and storage.');
