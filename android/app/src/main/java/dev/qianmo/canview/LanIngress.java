package dev.qianmo.canview;

/** Socket-reader routing. Only a nonzero manual CAN completion takes the UI lock. */
final class LanIngress {
    interface State { boolean current(Object source, int session); }
    interface Sink {
        void control(Object source, int session, int sequence, int status, byte[] ack, long arrived);
        void manual(byte[] packet);
        void overflow(Object source, int session);
        void available();
    }
    private final Object transportLock;
    private final State state;
    private final Sink sink;
    private final LanWriteSlot writes;
    private final TelemetryInbox inbox;
    LanIngress(Object transportLock, State state, Sink sink, LanWriteSlot writes, TelemetryInbox inbox) {
        this.transportLock=transportLock;this.state=state;this.sink=sink;this.writes=writes;this.inbox=inbox;
    }
    static boolean manualReply(byte[] packet) {
        int type=packet[1]&255;
        return MonitorCommands.read32(packet,16)!=0 &&
            (type==2||type==3||(type==0x1d&&(packet[2]&0x80)!=0));
    }
    void receive(Object source, int session, byte[] packet, long arrived) {
        if(packet==null||packet.length!=20||packet[0]!=1||!state.current(source,session))return;
        int type=packet[1]&255;
        if(type==18) {
            int sequence=writes.acknowledge(source,session,packet);
            if(sequence>=0)sink.control(source,session,sequence,packet[2]&255,null,arrived);
            return;
        }
        // Query ACKs and developer-mode guard events take the control-worker path.
        if(type==8||type==0x25) {
            sink.control(source,session,0,0,packet.clone(),arrived);
            return;
        }
        if(manualReply(packet))synchronized(transportLock) {
            if(!state.current(source,session))return;
            sink.manual(packet);
        }
        // Never re-read the current connection to label an old packet.
        if(!inbox.offer(packet,source,session,arrived))sink.overflow(source,session);
        else sink.available();
    }
}
