package dev.qianmo.canview;
import java.util.Arrays;
import java.util.UUID;
import java.util.function.Consumer;

/** Optional v1 batching, with whole-value validation before any dispatch. */
final class BleNotifications {
 static final UUID LEGACY=UUID.fromString("c0de0003-1212-efde-1523-785feabcd123");
 static final UUID BATCH=UUID.fromString("c0de0006-1212-efde-1523-785feabcd123");
 static final UUID COMPACT=UUID.fromString("c0de0007-1212-efde-1523-785feabcd123");
 static final UUID DIAGNOSTICS=UUID.fromString("c0de0005-1212-efde-1523-785feabcd123");
 /** Per-connection receive counters. Contains no addresses or packet contents. */
 static final class Counters {
  final UUID characteristic;
  final boolean diagnostics;
  volatile int mtu=23;
  private long notifications,packets,invalid,compactNotifications;
  Counters(UUID characteristic,boolean diagnostics){
   this.characteristic=characteristic;
   this.diagnostics=diagnostics;
  }
  synchronized void record(int decoded,boolean compact){
   if(decoded==0){invalid++;return;}
   notifications++;
   packets+=decoded;
   if(compact)compactNotifications++;
  }
  synchronized String snapshot(){
   return "batch="+!LEGACY.equals(characteristic)+" diagnostics="+diagnostics+" mtu="+mtu+
       " notifications="+notifications+" packets="+packets+" invalid="+invalid+
       " characteristic="+characteristic+" compact="+compactNotifications;
  }
 }
 static UUID select(boolean compact,boolean batch){
  if(compact)return COMPACT;
  return batch?BATCH:LEGACY;
 }
 static boolean compactHeader(byte[] value){
  return value!=null&&value.length>=2&&value[0]==(byte)0xd3&&value[1]==0x17;
 }
 /** Returns the number of reconstructed v1 records, or zero for a malformed value. */
 static int dispatch(byte[] value,UUID characteristic,Consumer<byte[]> receiver){
  if(COMPACT.equals(characteristic)&&compactHeader(value)){
   if(value.length<36||value.length>200)return 0;
   int shared=value[2]&255,literal=value[3]&255,end=12+12*shared;
   if(shared<2||shared>15||literal>1||value.length!=end+20*literal
       ||value[4]!=1||value[5]!=1||(value[7]&255)>8||(literal==1&&value[end]!=1))return 0;
   for(int offset=12;offset<end;offset+=12){
    byte[] packet=new byte[20];
    System.arraycopy(value,4,packet,0,8);
    System.arraycopy(value,offset,packet,8,12);
    receiver.accept(packet);
   }
   if(literal==1)receiver.accept(Arrays.copyOfRange(value,end,end+20));
   return shared+literal;
  }
  if(value==null||value.length==0||value.length>(LEGACY.equals(characteristic)?20:240)||value.length%20!=0)return 0;
  for(int offset=0;offset<value.length;offset+=20)if(value[offset]!=1)return 0;
  if(value.length==20)receiver.accept(value);
  else for(int offset=0;offset<value.length;offset+=20)receiver.accept(Arrays.copyOfRange(value,offset,offset+20));
  return value.length/20;
 }
}
