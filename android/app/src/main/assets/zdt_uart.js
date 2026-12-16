'use strict';
// Zhangdatou free protocol, see docs/UART.md. All multi-byte values are big-endian.
// The only commands exposed here are reads. 0x43 has an extra request byte.
const ZdtUart=(()=>{
 const lengths=new Map([[0x24,5],[0x27,5],[0x31,5],[0x33,8],[0x35,6],[0x36,8],[0x37,8],[0x3a,4],[0x3b,4],[0x43,0]]);
 function checksum(bytes,kind){
  if(kind==='6b')return 0x6b;
  // The manual seeds CRC with the address, then applies the reflected 0x31 table.
  let value=bytes[0];
  for(let i=1;i<bytes.length;i++){
   value^=bytes[i];
   if(kind==='crc8')for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0x8c:0);
  }
  return value;
 }
 function decode(frame,x){
  const view=new DataView(frame.buffer,frame.byteOffset,frame.length);
  const word=i=>view.getUint16(i);
  function signed(i,size){
   if(frame[i]>1)return NaN;
   const magnitude=size===4?view.getUint32(i+1):size===2?word(i+1):frame[i+1];
   return frame[i]?-magnitude:magnitude;
  }
  const angle=i=>signed(i,4)*(x?0.1:360/65536);
  const error=i=>signed(i,4)*(x?0.01:360/65536);
  const speed=i=>signed(i,2)/(x?10:1);
  switch(frame[1]){
   case 0x24:return {voltage:word(2)};
   case 0x27:return {phase:word(2)};
   case 0x31:return {encoder:word(2)};
   case 0x33:return {target:angle(2)};
   case 0x35:return {speed:speed(2)};
   case 0x36:return {position:angle(2)};
   case 0x37:return {error:error(2)};
   case 0x3a:return {flags:frame[2]};
   case 0x3b:return {home:frame[2]};
   case 0x43:{
    const start=x?14:10;
    const data={voltage:word(4),phase:word(x?8:6),encoder:word(start-2),
     target:angle(start),speed:speed(start+5),position:angle(start+8),error:error(start+13),
     home:frame[frame.length-3],flags:frame[frame.length-2]};
    if(x)Object.assign(data,{busCurrent:word(6),rawEncoder:word(10),temperature:signed(32,1)});
    return data;
   }
  }
 }
 function create(address,profile,kind,onFrame){
  if(!Number.isInteger(address)||address<1||address>255||
     !['emm','x'].includes(profile)||!['6b','xor','crc8'].includes(kind))return null;
  let tail=new Uint8Array(),lastByteAt=0,expected=null;
  function request(code){
   if(!lengths.has(code))throw RangeError('Unsupported ZDT read');
   const bytes=[address,code];
   if(code===0x43)bytes.push(0x7a);
   return Uint8Array.of(...bytes,checksum(bytes,kind));
  }
  // What starts at bytes[i]: null (not a frame), 'short' (wait for more bytes),
  // or {length,values}; values is null for another motor's or profile's frame.
  function inspect(bytes,i){
   const left=bytes.length-i;
   if(bytes[i]===0)return null;
   if(left<2)return 'short';
   const code=bytes[i+1];
   let length=lengths.get(code);
   if(length===undefined)return null;
   // Do not split on 0x6B. It can be a data byte, even in a valid response.
   if(code===0x43){
    if(left<3)return 'short';
    length=bytes[i+2];
    if(length!==31&&length!==37)return null;
    if(left<4)return 'short';
    if(bytes[i+3]!==(length===31?9:12))return null;
   }
   if((code===0x33||code===0x35||code===0x36||code===0x37)&&left>=3&&bytes[i+2]>1)return null;
   if(left<length)return 'short';
   const frame=bytes.subarray(i,i+length);
   if(checksum(frame.subarray(0,-1),kind)!==frame[length-1])return null;
   const x=profile==='x';
   if(frame[0]!==address||(code===0x43&&length!==(x?37:31)))return {length,values:null};
   const values=decode(frame,x);
   return Object.values(values).every(Number.isFinite)?{length,values}:null;
  }
  // While a read waits, bytes that reached the app after the click may still be
  // an older truncated report of any function code. If one of our frames starts
  // inside a candidate and runs past its end, the candidate may be a splice.
  // Consecutive valid reports keep their boundary: only when the bytes after
  // the candidate do not parse does the later frame win. Undecided means wait.
  // Frames wholly inside a candidate are payload, not a restart.
  function restart(bytes,i,length){
   for(let k=1;k<length&&i+k+1<bytes.length;k++){
    if(bytes[i+k]!==address||!lengths.has(bytes[i+k+1]))continue;
    const later=inspect(bytes,i+k);
    if(later!=='short'&&!(later&&later.values&&k+later.length>length))continue;
    const next=inspect(bytes,i+length);
    if(next==='short')return -1;
    if(next)return 0;
    return later==='short'?-1:k;
   }
   return 0;
  }
  function push(bytes,now=performance.now()){
   // A truncated response must not absorb the next report after a silent gap.
   if(tail.length&&now-lastByteAt<3000){
    const joined=new Uint8Array(tail.length+bytes.length);
    joined.set(tail);joined.set(bytes,tail.length);bytes=joined;
   }
   let i=0;
   while(i<bytes.length){
    // Consume other motors' frames as a whole, even if a payload resembles our ID.
    const found=inspect(bytes,i);
    if(found==='short')break;
    if(!found){i++;continue;}
    if(!found.values){i+=found.length;continue;}
    if(expected!==null){
     const later=restart(bytes,i,found.length);
     if(later<0)break;
     if(later){i+=later;continue;}
    }
    const code=bytes[i+1];
    if(code===expected)expected=null;
    onFrame(code,found.values);
    i+=found.length;
   }
   // Keep only an incomplete candidate (at most 36 bytes), never the RX batch.
   tail=bytes.slice(i);lastByteAt=now;
  }
  return {request,push,discard(){tail=new Uint8Array();},expect(code){expected=code;}};
 }
 return {create};
})();
