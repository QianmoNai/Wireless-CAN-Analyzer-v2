package dev.qianmo.canview;

import java.util.ArrayList;

public final class CanWriteQueueTest {
    private static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    private static byte[] packet(int kind, int token) {
        byte[] p = new byte[20]; p[0] = 1; p[1] = (byte) kind;
        p[16] = (byte) token; return p;
    }
    public static void main(String[] args) {
        ArrayList<byte[]> writes = new ArrayList<>();
        ArrayList<String> failures = new ArrayList<>();
        ArrayList<Integer> submitted = new ArrayList<>();
        CanWriteQueue[] holder = new CanWriteQueue[1];
        holder[0] = new CanWriteQueue(p -> { writes.add(p); return true; }, new CanWriteQueue.Listener() {
            public void submitted(CanWriteQueue.Command c) { submitted.add(c.token); }
            public void failed(CanWriteQueue.Command c, String code, String message) { failures.add(code); }
        }, 100);
        check(holder[0].enqueue(new byte[][]{packet(0x1e, 7), packet(0x1e, 7)}, 7, 2, 0x1e, 0), "enqueue");
        check(writes.size() == 1 && holder[0].hasActive(), "first fragment must be serialized");
        check(holder[0].onWriteResult(0, 10), "first callback");
        check(writes.size() == 2 && submitted.isEmpty(), "second fragment must wait for callback");
        check(holder[0].onWriteResult(0, 20), "second callback");
        check(submitted.size() == 1 && submitted.get(0) == 7, "submit event");
        check(!holder[0].onWriteResult(0, 21), "orphan callback");

        check(holder[0].enqueue(new byte[][]{packet(0x10, 8)}, 8, 1, 0x10, 30), "second enqueue");
        holder[0].onWriteResult(133, 31);
        check(failures.size() == 1 && "CAN_WRITE_FAILED".equals(failures.get(0)), "write failure");
        check(holder[0].enqueue(new byte[][]{packet(0x10, 9)}, 9, 1, 0x10, 40), "timeout enqueue");
        holder[0].tick(141);
        check(failures.size() == 2 && "CAN_WRITE_TIMEOUT".equals(failures.get(1)), "write timeout");

        byte[] classic = packet(0x10, 0x12345678); classic[2] = 0; classic[3] = 3; classic[8] = 1; classic[9] = 2; classic[10] = 3;
        check(MonitorCommands.manualClassicValid(classic), "valid classic");
        classic[2] = 8; check(!MonitorCommands.manualClassicValid(classic), "classic BRS rejected");
        byte[] fd = packet(0x1e, 0x10203040); fd[2] = 4; fd[3] = 9; fd[8] = 0; fd[9] = 3; fd[10] = 12; fd[11] = 1;
        check(MonitorCommands.manualFdFragmentValid(fd), "valid FD fragment");
        fd[11] = 2; check(!MonitorCommands.manualFdFragmentValid(fd), "FD channel mismatch");
        byte[] negative = packet(0x10, 7); negative[7]=(byte)0x80;
        check(!MonitorCommands.manualClassicValid(negative), "unsigned CAN ID outside range");
        byte[] request = packet(0x10, 42); request[2]=32; request[4]=0x55;
        byte[] legacy = request.clone(); legacy[1]=2; legacy[2]=0;
        CanTxResult oldResult = new CanTxResult(new byte[][]{request}, true);
        oldResult.receive(legacy);
        check(oldResult.outcome()==CanTxResult.Outcome.WAITING,"early device event before GATT callback");
        oldResult.submitted(100);
        check(oldResult.outcome()==CanTxResult.Outcome.SENT && oldResult.channel==2,"2.0.16 CAN2 channel from original command");
        CanTxResult modern = new CanTxResult(new byte[][]{request},false);modern.submitted(100);modern.receive(legacy);
        check(modern.outcome()==CanTxResult.Outcome.WAITING,"wrong modern channel");
        legacy[2]=32;legacy[16]++;modern.receive(legacy);legacy[16]--;legacy[4]++;modern.receive(legacy);legacy[4]--;
        check(modern.outcome()==CanTxResult.Outcome.WAITING,"wrong token or ID");
        legacy[1]=3;legacy[2]=0x40;modern.receive(legacy);
        check(modern.outcome()==CanTxResult.Outcome.FAILED,"type3 uses original channel");
        CanTxResult flushed = new CanTxResult(new byte[][]{request},false);flushed.submitted(100);
        legacy[2]=(byte)0xc0;flushed.receive(legacy);
        check(flushed.outcome()==CanTxResult.Outcome.CANCELLED,"type3 bits 6+7: dropped before the bus, not a failure");
        byte[] first = packet(0x1e, 13);first[2]=4;first[3]=8;first[9]=2;first[10]=8;first[11]=1;
        byte[] second=first.clone();second[8]=1;second[12]=99;
        CanTxResult fdResult=new CanTxResult(new byte[][]{first,second},false);fdResult.submitted(100);
        byte[] rx=first.clone();rx[1]=0x1d;fdResult.receive(rx);
        byte[] tx=second.clone();tx[1]=0x1d;tx[2]|=0x80;fdResult.receive(tx);fdResult.receive(tx);
        check(fdResult.outcome()==CanTxResult.Outcome.WAITING,"RX and duplicate are not TX completion");
        rx[2]|=0x80;fdResult.receive(rx);
        check(fdResult.outcome()==CanTxResult.Outcome.SENT,"out-of-order FD fragments");
        check(!holder[0].enqueue(new byte[][]{request},42,2,0x10,150),"no write after unacknowledged ATT timeout");
        System.out.println("PASS: serialized multi-fragment writes, callback failure, timeout, classic flags and FD fragment validation");
    }
}
