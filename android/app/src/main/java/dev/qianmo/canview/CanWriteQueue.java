package dev.qianmo.canview;

import java.util.ArrayDeque;
import java.util.Arrays;

/** Serializes transport writes for one logical CAN command. */
final class CanWriteQueue {
    interface Writer { boolean write(byte[] packet); }
    interface Listener {
        void submitted(Command command);
        void failed(Command command, String code, String message);
    }
    static final class Command {
        final byte[][] packets;
        final int token, channel, kind;
        int next;
        long deadline;
        Command(byte[][] packets, int token, int channel, int kind) {
            this.packets = new byte[packets.length][];
            for (int i = 0; i < packets.length; i++) this.packets[i] = packets[i].clone();
            this.token = token; this.channel = channel; this.kind = kind;
        }
    }

    private final Writer writer;
    private final Listener listener;
    private final long timeoutMs;
    // Closed while another owner (developer-mode motor control) holds the
    // shared write lane; resume() starts the next command once it opens.
    private final java.util.function.BooleanSupplier gate;
    private final ArrayDeque<Command> pending = new ArrayDeque<>();
    private Command active;
    private boolean timedOut;

    CanWriteQueue(Writer writer, Listener listener, long timeoutMs) {
        this(writer, listener, timeoutMs, null);
    }
    CanWriteQueue(Writer writer, Listener listener, long timeoutMs, java.util.function.BooleanSupplier gate) {
        this.writer = writer; this.listener = listener; this.timeoutMs = timeoutMs; this.gate = gate;
    }
    /** Starts the next queued command if the lane is free. */
    void resume(long now) { pump(now); }
    boolean enqueue(byte[][] packets, int token, int channel, int kind, long now) {
        if (packets == null || packets.length == 0 || packets.length > 16 || queued() >= 16 || timedOut) return false;
        for (byte[] packet : packets) if (packet == null || packet.length != 20) return false;
        pending.addLast(new Command(packets, token, channel, kind));
        pump(now);
        return true;
    }
    boolean hasActive() { return active != null; }
    int queued() { return pending.size() + (active == null ? 0 : 1); }
    /** Returns true when the callback belonged to this queue. */
    boolean onWriteResult(int status, long now) {
        if (active == null) return false;
        Command command = active;
        if (status != 0) {
            active = null;
            listener.failed(command, "CAN_WRITE_FAILED", "传输分片写入失败（" + status + "）");
            pump(now);
            return true;
        }
        command.next++;
        if (command.next >= command.packets.length) {
            active = null;
            listener.submitted(command);
            pump(now);
        } else {
            command.deadline = now + timeoutMs;
            if (!writeCurrent(command)) {
                active = null;
                listener.failed(command, "CAN_WRITE_REJECTED", "传输忙，无法提交 CAN 分片");
                pump(now);
            }
        }
        return true;
    }
    void tick(long now) {
        if (active != null && now >= active.deadline) {
            Command command = active;
            active = null;
            timedOut = true;
            listener.failed(command, "CAN_WRITE_TIMEOUT", "传输分片写入超时");
            pump(now);
        }
    }
    void clear(String code, String message) {
        if (active != null) listener.failed(active, code, message);
        active = null;
        while (!pending.isEmpty()) listener.failed(pending.removeFirst(), code, message);
        timedOut = false;
    }
    private void pump(long now) {
        if (timedOut || active != null || pending.isEmpty() || (gate != null && !gate.getAsBoolean())) return;
        active = pending.removeFirst();
        active.deadline = now + timeoutMs;
        if (!writeCurrent(active)) {
            Command command = active; active = null;
            listener.failed(command, "CAN_WRITE_REJECTED", "传输忙，无法提交 CAN 分片");
            pump(now);
        }
    }
    private boolean writeCurrent(Command command) {
        try { return writer.write(Arrays.copyOf(command.packets[command.next], 20)); }
        catch (RuntimeException ignored) { return false; }
    }
}
