/* Bounded histories. Insertion never shifts or filters the retained records. */
(function(root){
'use strict';
const MAX_FREE_POOL=512;
class RingBuffer{
 constructor(capacity=0){this.capacity=capacity;this.items=new Array(capacity);this.state=new Uint8Array(capacity);this.head=0;this.length=0;this.version=0;this.cachedVersion=-1;this.cached=[]}
 push(value,owned=false,pendingRelease=null,freePool=null){
  if(!this.capacity)return;
  if(this.length===this.capacity){
   const oldState=this.state[this.head],oldItem=this.items[this.head];
   if(oldItem){
    if(oldState===1&&freePool&&freePool.length<MAX_FREE_POOL)freePool.push(oldItem);
    else if(oldState===2&&pendingRelease&&pendingRelease.length<MAX_FREE_POOL)pendingRelease.push(oldItem);
   }
  }
  this.items[this.head]=value;this.state[this.head]=owned?1:0;this.head=(this.head+1)%this.capacity;if(this.length<this.capacity)this.length++;this.version++;
 }
 claimReusable(){return this.capacity&&this.length===this.capacity&&this.state[this.head]===1?this.items[this.head]:null}
 commitReused(){this.state[this.head]=1;this.head=(this.head+1)%this.capacity;this.version++}
 markDisplayed(){const s=this.state;for(let i=0,n=s.length;i<n;i++)if(s[i]===1)s[i]=2;}
 pinAll(){this.state.fill(0)}
 at(index){return index>=0&&index<this.length?this.items[(this.head-1-index+this.capacity)%this.capacity]:undefined}
 snapshot(){
  if(this.cachedVersion!==this.version){
   const len=this.length,cap=this.capacity,items=this.items,out=new Array(len);
   let idx=this.head;
   for(let i=0;i<len;i++){if(--idx<0)idx=cap-1;out[i]=items[idx];}
   if(len)this.state.fill(0);
   this.cached=out;this.cachedVersion=this.version;
  }
  return this.cached;
 }
 clear(){this.items=new Array(this.capacity);this.state=new Uint8Array(this.capacity);this.head=0;this.length=0;this.version++;this.cachedVersion=-1;this.cached=[]}
 resize(capacity){if(capacity===this.capacity)return;const keep=this.snapshot().slice(0,capacity);this.capacity=capacity;this.clear();for(let i=keep.length-1;i>=0;i--)this.push(keep[i])}
 replace(records){this.clear();for(let i=Math.min(records.length,this.capacity)-1;i>=0;i--)this.push(records[i])}
}
class FrameHistory{
 constructor(rx=300,tx=300){this.rx=new RingBuffer(rx);this.tx=new RingBuffer(tx);this.sequence=0;this.rxVersion=-1;this.txVersion=-1;this.cached=[];this.cachedPinned=false;this.pendingRelease=[];this.freePool=[];this.displayBufs=[[],[]];this.displayBufIdx=0}
 push(frame){const entry={...frame,order:++this.sequence};(frame.kind===1?this.rx:this.tx).push(entry,false,this.pendingRelease,this.freePool)}
 pushOwned(frame){frame.order=++this.sequence;(frame.kind===1?this.rx:this.tx).push(frame,true,this.pendingRelease,this.freePool)}
 claimReusable(kind){return (kind===1?this.rx:this.tx).claimReusable()}
 popPooled(){
  while(this.freePool.length){const item=this.freePool.pop();if(item&&!item.fd)return item;}
  return null;
 }
 commitReused(frame){frame.order=++this.sequence;(frame.kind===1?this.rx:this.tx).commitReused()}
 pinAll(){this.rx.pinAll();this.tx.pinAll();this.pendingRelease.length=0;this.cachedPinned=true}
 releasePreviousDisplay(){
  const pending=this.pendingRelease,pool=this.freePool;
  for(let i=0,n=pending.length;i<n&&pool.length<MAX_FREE_POOL;i++)pool.push(pending[i]);
  pending.length=0;
 }
 resize(rx,tx){this.pinAll();this.freePool.length=0;this.rx.resize(rx);this.tx.resize(tx)}
 clear(){this.rx.clear();this.tx.clear();this.rxVersion=-1;this.txVersion=-1;this.cached=[];this.cachedPinned=false;this.pendingRelease.length=0;this.freePool.length=0;this.displayBufs[0].length=0;this.displayBufs[1].length=0}
 replace(records){this.clear();for(let i=records.length-1;i>=0;i--)this.push(records[i])}
 _fillSnapshot(out){
  const rLen=this.rx.length,tLen=this.tx.length,total=rLen+tLen;
  out.length=total;
  if(!tLen){
   const items=this.rx.items,cap=this.rx.capacity;
   let idx=this.rx.head;
   for(let k=0;k<rLen;k++){if(--idx<0)idx=cap-1;out[k]=items[idx];}
  }else if(!rLen){
   const items=this.tx.items,cap=this.tx.capacity;
   let idx=this.tx.head;
   for(let k=0;k<tLen;k++){if(--idx<0)idx=cap-1;out[k]=items[idx];}
  }else{
   let i=0,j=0,k=0;
   while(i<rLen||j<tLen){const r=this.rx.at(i),t=this.tx.at(j);if(!t||(r&&r.order>t.order)){out[k++]=r;i++}else{out[k++]=t;j++}}
  }
  return out;
 }
 displaySnapshot(){
  const rv=this.rx.version,tv=this.tx.version;
  if(rv===this.rxVersion&&tv===this.txVersion)return this.cached;
  this.displayBufIdx^=1;
  const out=this._fillSnapshot(this.displayBufs[this.displayBufIdx]);
  this.rx.markDisplayed();this.tx.markDisplayed();
  this.cached=out;this.cachedPinned=false;this.rxVersion=rv;this.txVersion=tv;
  return out;
 }
 snapshot(){
  const rv=this.rx.version,tv=this.tx.version;
  if(rv===this.rxVersion&&tv===this.txVersion){
   if(!this.cachedPinned){this.cached=this.cached.slice();this.pinAll();}
   return this.cached;
  }
  const out=this._fillSnapshot(new Array(this.rx.length+this.tx.length));
  this.pinAll();
  this.cached=out;this.rxVersion=rv;this.txVersion=tv;
  return out;
 }
}
root.RingBuffer=RingBuffer;root.FrameHistory=FrameHistory;if(typeof module!=='undefined')module.exports={RingBuffer,FrameHistory};
})(typeof window==='undefined'?globalThis:window);
