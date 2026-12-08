package dev.qianmo.canview;
import java.util.*;
public class LanWriteSlotTest {
 static void check(boolean b){if(!b)throw new AssertionError();}
 static byte[] packet(int kind,int token){byte[] p=new byte[20];p[0]=1;p[1]=(byte)kind;p[16]=(byte)token;return p;}
 static byte[] ack(int token,int status){byte[] p=packet(18,0);p[4]=(byte)token;p[2]=(byte)status;return p;}
 public static void main(String[] args){
  Object source=new Object(),old=new Object();LanWriteSlot slot=new LanWriteSlot();
  List<byte[]> writes=new ArrayList<>();List<String> failures=new ArrayList<>();
  int[] sequence={0},submitted={0};
  CanWriteQueue queue=new CanWriteQueue(p->{check(slot.reserve(source,2,p,++sequence[0]));writes.add(p);return true;},new CanWriteQueue.Listener(){
   public void submitted(CanWriteQueue.Command c){submitted[0]++;}
   public void failed(CanWriteQueue.Command c,String code,String message){failures.add(code);}
  },100);
  check(!LanWriteSlot.current(old,2,source,2));check(!LanWriteSlot.current(source,1,source,2));
  for(int kind:new int[]{0x10,0x1e}){
   byte[] p=packet(kind,7);p[4]=(byte)0xff;p[5]=7;p[8]=(byte)0xcc;
   byte[][] parts=kind==0x10?new byte[][]{p}:new byte[][]{p,p.clone(),p.clone()};
   CanTxResult result=new CanTxResult(parts,false);
   check(queue.enqueue(parts,7,1,kind,0));
   check(slot.acknowledge(old,2,ack(7,0))==-1);
   check(slot.acknowledge(source,1,ack(7,0))==-1);
   check(slot.acknowledge(source,2,ack(8,0))==-1);
   for(int i=0;i<parts.length;i++){
    check(slot.acknowledge(source,2,ack(7,0))==sequence[0]);
    check(queue.onWriteResult(0,10));result.receive(ack(7,0));
    check(result.outcome()==CanTxResult.Outcome.WAITING);
   }
   result.submitted(100);check(result.outcome()==CanTxResult.Outcome.WAITING);
   check(slot.acknowledge(source,2,ack(7,0))==-1);
  }
  check(submitted[0]==2&&writes.size()==4);
  check(queue.enqueue(new byte[][]{packet(0x10,8)},8,1,0x10,20));
  check(slot.acknowledge(source,2,ack(8,3))==sequence[0]);queue.onWriteResult(3,21);
  check(failures.equals(Arrays.asList("CAN_WRITE_FAILED")));
  check(queue.enqueue(new byte[][]{packet(0x10,9)},9,1,0x10,30));queue.tick(131);
  check(failures.get(1).equals("CAN_WRITE_TIMEOUT"));int count=writes.size();
  check(!queue.enqueue(new byte[][]{packet(0x10,10)},10,1,0x10,132));check(count==writes.size());
  queue.clear("DISCONNECTED","unknown");slot.clear();check(slot.acknowledge(source,2,ack(9,0))==-1);
  check(slot.reserve(source,3,packet(0x10,9),99));check(slot.acknowledge(source,2,ack(9,0))==-1);
  check(slot.acknowledge(source,3,ack(9,0))==99);
  System.out.println("PASS: LAN source/generation/token, serialized classic/FD, ACK != CAN result, failures/timeout without resend");
 }
}
