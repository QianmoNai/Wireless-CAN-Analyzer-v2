package dev.qianmo.canview;
import java.util.*;
public class BleNotificationsTest {
 static void check(boolean value){if(!value)throw new AssertionError();}
 public static void main(String[] args){
  check(BleNotifications.select(false,true).equals(BleNotifications.BATCH));
  check(BleNotifications.select(false,false).equals(BleNotifications.LEGACY));
  BleNotifications.Counters counters=new BleNotifications.Counters(BleNotifications.BATCH,false);
  counters.mtu=247;
  counters.record(12,false);counters.record(1,false);counters.record(0,false);
  check(counters.snapshot().equals("batch=true diagnostics=false mtu=247 notifications=2 packets=13 invalid=1 characteristic="+BleNotifications.BATCH+" compact=0"));
  check(new BleNotifications.Counters(BleNotifications.LEGACY,true).snapshot().equals("batch=false diagnostics=true mtu=23 notifications=0 packets=0 invalid=0 characteristic="+BleNotifications.LEGACY+" compact=0"));
  for(int count:new int[]{1,2,10,12}){
   byte[] value=new byte[count*20];
   for(int i=0;i<count;i++){value[i*20]=1;value[i*20+1]=(byte)(i%2==0?8:11);value[i*20+16]=(byte)i;}
   ArrayList<byte[]> packets=new ArrayList<>();
   check(BleNotifications.dispatch(value,BleNotifications.BATCH,packets::add)==count&&packets.size()==count);
   for(int i=0;i<count;i++)check(packets.get(i).length==20&&packets.get(i)[16]==i);
   if(count>1){value[16]=99;check(packets.get(0)[16]==0);}
   if(count>1){
    packets.clear();check(BleNotifications.dispatch(value,BleNotifications.LEGACY,packets::add)==0&&packets.isEmpty());
    value[value.length-20]=2;check(BleNotifications.dispatch(value,BleNotifications.BATCH,packets::add)==0&&packets.isEmpty());
   }
  }
  for(byte[] invalid:new byte[][]{null,new byte[0],new byte[19],new byte[21],new byte[260],new byte[20]}){
   ArrayList<byte[]> packets=new ArrayList<>();check(BleNotifications.dispatch(invalid,BleNotifications.BATCH,packets::add)==0&&packets.isEmpty());
  }
  check(BleNotifications.select(true,true).equals(BleNotifications.COMPACT));
  byte[] value=new byte[56];value[0]=(byte)0xd3;value[1]=0x17;value[2]=2;value[3]=1;
  value[4]=1;value[5]=1;value[7]=8;value[12]=23;value[24]=42;value[36]=1;value[37]=0x1d;
  ArrayList<byte[]> out=new ArrayList<>();
  check(BleNotifications.dispatch(value,BleNotifications.BATCH,out::add)==0&&out.isEmpty());
  check(BleNotifications.dispatch(value,BleNotifications.COMPACT,out::add)==3);
  check(out.get(0)[8]==23&&out.get(1)[8]==42&&out.get(2)[1]==0x1d);
  value[36]=0;out.clear();
  check(BleNotifications.dispatch(value,BleNotifications.COMPACT,out::add)==0&&out.isEmpty());
  System.out.println("PASS: legacy/batch selection, MTU23 single frame, 2/10/12 frame values, ACK/sample order, immutable split payloads and atomic malformed rejection.");
 }
}
