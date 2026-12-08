package dev.qianmo.canview;

/** Internally synchronized; no callbacks or I/O while holding the slot lock. A type18 ACK submits one transport write,
 * never a CAN result. Firmware has no fragment index in this ACK: duplicate ACKs
 * within one FD command/token cannot be distinguished by this protocol. */
final class LanWriteSlot {
    private Object source;
    private int generation, token, sequence;
    synchronized boolean reserve(Object source, int generation, byte[] packet, int sequence) {
        if (this.source != null) return false;
        this.source = source; this.generation = generation;
        this.token = MonitorCommands.read32(packet, 16); this.sequence = sequence;
        return true;
    }
    synchronized int acknowledge(Object source, int generation, byte[] ack) {
        if (this.source != source || this.generation != generation || source == null ||
            ack.length != 20 || ack[0] != 1 || ack[1] != 18 ||
            MonitorCommands.read32(ack, 4) != token) return -1;
        int result = sequence; clear(); return result;
    }
    static boolean current(Object source, int generation, Object current, int currentGeneration) {
        return source != null && source == current && generation == currentGeneration;
    }
    synchronized void clear() { source = null; }
}
