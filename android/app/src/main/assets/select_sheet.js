// Themed replacement for the native <select> popup. Android WebView and Qt WebEngine draw their own
// white option dialogs that ignore the app's dark background, accent and corner radius, so taps and
// keyboard opens are intercepted and the options are shown in an in-page listbox instead.
// The <select> stays the source of truth: picking an option sets .value and fires input + change.
(function(){
 'use strict';
 if(window.SelectSheet)return;
 let open=null,touch=null;
 const eligible=el=>el&&el.tagName==='SELECT'&&!el.multiple&&!(el.size>1)&&!el.disabled&&
  !el.classList.contains('ios-segmented-native')&&el.getAttribute('aria-hidden')!=='true'&&el.dataset.nativePicker===undefined;
 const wide=()=>document.body.classList.contains('desktop-app')||window.matchMedia('(min-width: 700px) and (pointer: fine)').matches;
 function labelFor(select){
  if(select.getAttribute('aria-label'))return select.getAttribute('aria-label');
  if(select.labels&&select.labels[0]){const copy=select.labels[0].cloneNode(true);copy.querySelectorAll('select,input,button').forEach(n=>n.remove());const t=copy.textContent.trim();if(t)return t}
  return '';
 }
 function close(restoreFocus){
  if(!open)return;
  const {select,root}=open;open=null;
  root.remove();document.removeEventListener('keydown',onKey,true);window.removeEventListener('resize',onResize);
  select.removeAttribute('aria-expanded');
  if(restoreFocus!==false)try{select.focus({preventScroll:true})}catch(e){}
 }
 function choose(option){
  const {select}=open;
  // The page may disable the field while the menu is open (e.g. a busy state or a
  // motor takeover): rows that were live when it opened must not change it then.
  if(select.disabled||!select.isConnected){close();return}
  // The page may rebuild options while the menu is open; resolve the tapped row to the live option by value.
  if(option.parentNode===null||!select.contains(option)){option=[...select.options].find(o=>o.value===option.value&&!o.disabled);if(!option){close();return}}
  if(option.disabled||(option.parentElement&&option.parentElement.disabled)){close();return}
  const changed=select.value!==option.value||select.selectedIndex!==option.index;
  select.selectedIndex=option.index;close();
  if(changed){select.dispatchEvent(new Event('input',{bubbles:true}));select.dispatchEvent(new Event('change',{bubbles:true}))}
 }
 function items(){return open?[...open.list.querySelectorAll('.select-sheet-option:not([aria-disabled="true"])')]:[]}
 function focusItem(el){if(!el)return;items().forEach(i=>i.tabIndex=-1);el.tabIndex=0;el.focus({preventScroll:true});el.scrollIntoView({block:'nearest'})}
 function onKey(e){
  if(!open)return;
  const list=items(),i=list.indexOf(document.activeElement);
  if(e.key==='Escape'||e.key==='Tab'){e.preventDefault();e.stopPropagation();close();return}
  if(e.key==='ArrowDown'){e.preventDefault();focusItem(list[Math.min(list.length-1,i+1)]||list[0]);return}
  if(e.key==='ArrowUp'){e.preventDefault();focusItem(list[Math.max(0,i-1)]||list[0]);return}
  if(e.key==='Home'||e.key==='End'){e.preventDefault();focusItem(e.key==='Home'?list[0]:list[list.length-1]);return}
  if((e.key==='Enter'||e.key===' ')&&i>=0){e.preventDefault();list[i].click()}
 }
 function place(){
  if(!open||!open.wide)return;
  const r=open.select.getBoundingClientRect(),panel=open.panel,vh=window.innerHeight,vw=window.innerWidth;
  panel.style.minWidth=Math.max(180,r.width)+'px';
  const below=vh-r.bottom-12,above=r.top-12,up=below<220&&above>below;
  panel.style.maxHeight=Math.max(160,Math.min(420,up?above:below))+'px';
  const w=panel.offsetWidth;panel.style.left=Math.max(8,Math.min(r.left,vw-w-8))+'px';
  if(up){panel.style.top='';panel.style.bottom=(vh-r.top+6)+'px'}else{panel.style.bottom='';panel.style.top=(r.bottom+6)+'px'}
 }
 function onResize(){if(open&&open.wide)place()}
 function show(select){
  if(open)close(false);
  const isWide=wide(),root=document.createElement('div');
  root.className='select-sheet'+(isWide?' select-sheet-popover':'');
  const backdrop=document.createElement('div');backdrop.className='select-sheet-backdrop';
  const panel=document.createElement('div');panel.className='select-sheet-panel';
  const title=labelFor(select);
  if(!isWide){
   const handle=document.createElement('div');handle.className='select-sheet-handle';panel.append(handle);
   if(title){const h=document.createElement('div');h.className='select-sheet-title';h.textContent=title;panel.append(h)}
  }
  const list=document.createElement('div');list.className='select-sheet-list';list.setAttribute('role','listbox');
  // Names such as Wi-Fi SSIDs may differ only in runs of spaces: show them as they are.
  if(select.dataset.sheetKeepSpaces!==undefined)list.classList.add('keep-spaces');
  if(title)list.setAttribute('aria-label',title);
  let current=null;
  const addOption=(option,grouped)=>{
   if(option.hidden)return;
   const row=document.createElement('div');row.className='select-sheet-option'+(grouped?' grouped':'');
   row.setAttribute('role','option');row.tabIndex=-1;row.textContent=option.textContent;
   // The option already shows its text in the current language (user names kept as they are): never translate it again.
   row.dataset.i18nRaw='';
   const selected=option.index===select.selectedIndex;row.setAttribute('aria-selected',String(selected));
   if(option.disabled||(option.parentElement&&option.parentElement.disabled))row.setAttribute('aria-disabled','true');
   else row.addEventListener('click',()=>choose(option));
   if(selected)current=row;list.append(row);
  };
  for(const child of select.children){
   if(child.tagName==='OPTGROUP'){
    const g=document.createElement('div');g.className='select-sheet-group';g.setAttribute('role','presentation');g.textContent=child.label;list.append(g);
    for(const o of child.children)if(o.tagName==='OPTION')addOption(o,true);
   }else if(child.tagName==='OPTION')addOption(child,false);
  }
  panel.append(list);root.append(backdrop,panel);
  backdrop.addEventListener('pointerdown',e=>{e.preventDefault();close()});
  document.body.append(root);
  open={select,root,panel,list,wide:isWide};
  select.setAttribute('aria-expanded','true');
  document.addEventListener('keydown',onKey,true);window.addEventListener('resize',onResize);
  place();
  focusItem(current||items()[0]);
  requestAnimationFrame(()=>root.classList.add('open'));
 }
 // Touch: a tap (not a scroll) opens the sheet; cancelling touchend stops the native dialog.
 document.addEventListener('touchstart',e=>{const s=e.target.closest&&e.target.closest('select');touch=eligible(s)&&e.touches.length===1?{s,x:e.touches[0].clientX,y:e.touches[0].clientY}:null},{capture:true,passive:true});
 document.addEventListener('touchend',e=>{
  if(!touch)return;const t=e.changedTouches[0],start=touch;touch=null;
  if(Math.abs(t.clientX-start.x)>10||Math.abs(t.clientY-start.y)>10)return;
  e.preventDefault();show(start.s);
 },{capture:true,passive:false});
 // Mouse/pen: the native popup opens on mousedown, so cancel it there.
 document.addEventListener('mousedown',e=>{const s=e.target.closest&&e.target.closest('select');if(e.button!==0||!eligible(s))return;e.preventDefault();try{s.focus({preventScroll:true})}catch(_){}if(open&&open.select===s)close();else show(s)},true);
 // Keyboard opens (Space/Enter/Alt+Down/F4); plain arrows still step through options natively.
 document.addEventListener('keydown',e=>{const s=e.target;if(open||!eligible(s))return;if(e.key===' '||e.key==='Enter'||e.key==='F4'||(e.altKey&&(e.key==='ArrowDown'||e.key==='ArrowUp'))){e.preventDefault();show(s)}},true);
 window.SelectSheet={open:show,close:()=>close(),isOpen:()=>!!open};
})();
