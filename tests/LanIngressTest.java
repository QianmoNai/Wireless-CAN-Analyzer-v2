package dev.qianmo.canview;

import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

public final class LanIngressTest {
    static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    static void await(CountDownLatch latch){try{check(latch.await(2,TimeUnit.SECONDS),"latch timeout");}catch(InterruptedException e){throw new AssertionError(e);}}
    static byte[] packet(int type,int token){byte[] p=new byte[20];p[0]=1;p[1]=(byte)type;FeedbackQueries.Request.put(p,16,token);return p;}
    static byte[] ack(int token){byte[] p=packet(18,0);FeedbackQueries.Request.put(p,4,token);return p;}
    static final class Event {
        final Object source;final int session,sequence,status;final byte[] ack;final long arrived;
        Event(Object source,int session,int sequence,int status,byte[] ack,long arrived){this.source=source;this.session=session;this.sequence=sequence;this.status=status;this.ack=ack;this.arrived=arrived;}
    }
    static final class Harness implements LanIngress.Sink {
        final Object lock=new Object();
        volatile Object source=new Object();volatile int session=1;
        final LanWriteSlot slot=new LanWriteSlot();final TelemetryInbox inbox=new TelemetryInbox(4,2);
        final ArrayBlockingQueue<Event> controls=new ArrayBlockingQueue<>(2);
        final List<Event> overflow=new CopyOnWriteArrayList<>();
        final AtomicInteger manuals=new AtomicInteger();
        CanTxResult pending;
        boolean current(Object from,int generation){return LanWriteSlot.current(from,generation,source,session);}
        LanIngress ingress(){return new LanIngress(lock,this::current,this,slot,inbox);}
        public void control(Object from,int generation,int sequence,int status,byte[] ack,long arrived){
            if(!controls.offer(new Event(from,generation,sequence,status,ack,arrived)))overflow(from,generation);
        }
        public void manual(byte[] p){check(Thread.holdsLock(lock),"manual state lock");manuals.incrementAndGet();if(pending!=null)pending.receive(p);}
        public void overflow(Object from,int generation){overflow.add(new Event(from,generation,0,0,null,0));}
        public void available(){}
    }
    static void fastPathsWhileUiLocked()throws Exception {
        Harness h=new Harness();LanIngress ingress=h.ingress();
        check(h.slot.reserve(h.source,1,packet(0x10,7),10),"reserve");
        ExecutorService worker=Executors.newSingleThreadExecutor();
        try {
            synchronized(h.lock) {
                CountDownLatch started=new CountDownLatch(1);
                Future<?> task=worker.submit(()->{
                    started.countDown();
                    ingress.receive(h.source,1,packet(1,99),10);
                    ingress.receive(h.source,1,packet(0x1d,99),11);
                    ingress.receive(h.source,1,packet(2,0),12);
                    ingress.receive(h.source,1,packet(3,0),13);
                    byte[] tx=packet(0x1d,0);tx[2]=(byte)0x80;ingress.receive(h.source,1,tx,14);
                    ingress.receive(h.source,1,ack(7),15);
                    ingress.receive(h.source,1,packet(8,5),16);
                });
                await(started);task.get(2,TimeUnit.SECONDS); // Must finish before unlocking UI.
                check(h.manuals.get()==0,"RX/token zero must skip manual completion");
                List<TelemetryInbox.Frame> frames=h.inbox.drain(10,true);
                check(frames.size()==5,"all raw packets entered");
                for(TelemetryInbox.Frame f:frames)check(f.source==h.source&&f.session==1,"captured receipt identity");
                Event transport=h.controls.poll(),query=h.controls.poll();
                check(transport.sequence==10&&transport.arrived==15&&transport.ack==null,"transport ACK receipt");
                check(query.ack[1]==8&&query.arrived==16,"query receipt");
            }
        } finally {worker.shutdownNow();check(worker.awaitTermination(2,TimeUnit.SECONDS),"worker stopped");}
    }
    static void switchBetweenPrecheckAndRouting(int type)throws Exception {
        Harness h=new Harness();Object old=h.source;int oldSession=h.session;
        CountDownLatch checked=new CountDownLatch(1),release=new CountDownLatch(1);
        LanIngress ingress=new LanIngress(h.lock,(source,session)->{
            boolean current=h.current(source,session);checked.countDown();await(release);return current;
        },h,h.slot,h.inbox);
        check(h.slot.reserve(old,oldSession,packet(0x10,7),1),"old reserve");
        ExecutorService worker=Executors.newSingleThreadExecutor();
        try {
            byte[] p=type==18?ack(7):packet(type,7);
            Future<?> task=worker.submit(()->ingress.receive(old,oldSession,p,123));await(checked);
            h.source=new Object();h.session=2;h.slot.clear();
            check(h.slot.reserve(h.source,2,packet(0x10,7),2),"new reserve");
            release.countDown();task.get(2,TimeUnit.SECONDS);
            for(TelemetryInbox.Frame f:h.inbox.drain(10,true)) {
                check(f.source==old&&f.session==oldSession,"old receipt never relabeled");
                check(!h.current(f.source,f.session),"UI drain rejects retired session");
            }
            for(Event e:h.controls)check(!h.current(e.source,e.session),"control drain rejects retired session");
            check(h.manuals.get()==0,"stale manual result rejected under lock");
            check(h.slot.acknowledge(h.source,2,ack(7))==2,"old ACK cannot consume new slot");
        } finally {release.countDown();worker.shutdownNow();check(worker.awaitTermination(2,TimeUnit.SECONDS),"worker stopped");}
    }
    static void overflowAndInvalidInput() {
        Harness h=new Harness();LanIngress ingress=h.ingress();Object old=h.source;
        for(int i=0;i<100;i++)ingress.receive(old,1,packet(0x1d,i),i);
        check(h.overflow.isEmpty()&&h.inbox.dropped()==96,"FD RX drops oldest data only");
        for(int i=0;i<3;i++)ingress.receive(old,1,packet(5,0),100+i);
        check(h.overflow.size()==1,"management overflow reported");
        for(int i=0;i<3;i++)ingress.receive(old,1,packet(8,0),110+i);
        check(h.overflow.size()==2,"control overflow reported");
        h.source=new Object();h.session=2;
        for(Event failure:h.overflow)check(!h.current(failure.source,failure.session),"delayed failure cannot close new connection");
        int before=h.overflow.size();
        ingress.receive(old,1,packet(5,0),0);ingress.receive(h.source,2,null,0);
        ingress.receive(h.source,2,new byte[19],0);ingress.receive(h.source,2,new byte[20],0);
        check(before==h.overflow.size(),"invalid/stale packet rejected before routing");
    }
    static void earlyCanCompletionAndAckOwnership() {
        Harness h=new Harness();LanIngress ingress=h.ingress();byte[] request=packet(0x10,7);request[4]=0x55;
        h.pending=new CanTxResult(new byte[][]{request},false);
        check(h.slot.reserve(h.source,1,request,12),"reserve");
        byte[] result=request.clone();result[1]=2;
        ingress.receive(h.source,1,result,10);
        check(h.manuals.get()==1&&h.pending.outcome()==CanTxResult.Outcome.WAITING,"early CAN result awaits transport submission");
        ingress.receive(h.source,1,ack(7),11);
        Event event=h.controls.poll();check(event.sequence==12&&event.status==0,"ACK claimed once");
        check(h.pending.outcome()==CanTxResult.Outcome.WAITING,"type18 does not finish CAN result");
        h.pending.submitted(100);check(h.pending.outcome()==CanTxResult.Outcome.SENT,"early CAN result retained");
        ingress.receive(h.source,1,ack(7),12);check(h.controls.isEmpty(),"late duplicate ignored");
        byte[] fd=packet(0x1d,7);check(!LanIngress.manualReply(fd),"FD RX sequence is not token");
        fd[2]=(byte)0x80;check(LanIngress.manualReply(fd),"FD TX token matches");
        check(h.slot.reserve(h.source,1,request,13),"next reserve");
        byte[] failed=ack(7);failed[2]=3;ingress.receive(h.source,1,failed,13);
        check(h.controls.poll().status==3,"failed ACK preserved");
    }
    static void simultaneousAckClaim()throws Exception {
        LanWriteSlot slot=new LanWriteSlot();Object source=new Object();
        check(slot.reserve(source,1,packet(0x10,7),33),"reserve");
        ExecutorService workers=Executors.newFixedThreadPool(2);CountDownLatch start=new CountDownLatch(1);
        try {
            Callable<Integer> claim=()->{await(start);return slot.acknowledge(source,1,ack(7));};
            Future<Integer> a=workers.submit(claim),b=workers.submit(claim);start.countDown();
            List<Integer> results=Arrays.asList(a.get(2,TimeUnit.SECONDS),b.get(2,TimeUnit.SECONDS));
            check(results.contains(33)&&results.contains(-1),"exactly one ACK claimant");
        } finally {workers.shutdownNow();}
    }
    public static void main(String[] args)throws Exception {
        fastPathsWhileUiLocked();
        for(int type:new int[]{1,0x1d,2,8,18})switchBetweenPrecheckAndRouting(type);
        overflowAndInvalidInput();earlyCanCompletionAndAckOwnership();simultaneousAckClaim();
        System.out.println("PASS: production LAN ingress independent of held UI lock; session races, ACK ownership, overflow and early CAN completion");
    }
}
