package dev.qianmo.canview;

/** An echoed device result can arrive before Android completes its last ATT write. */
final class CanTxResult {
    enum Outcome { WAITING, SENT, FAILED, CANCELLED }

    final int token, channel;
    final byte[][] request;
    private final boolean legacyChannel;
    private int fragmentMask;
    private boolean submitted;
    private Outcome result = Outcome.WAITING;
    long deadline;

    CanTxResult(byte[][] request, boolean legacyChannel) {
        this.request = request;
        this.legacyChannel = legacyChannel;
        byte[] first = request[0];
        token = MonitorCommands.read32(first, 16);
        channel = MonitorCommands.channel(first);
    }

    void submitted(long deadline) {
        submitted = true;
        this.deadline = deadline;
    }

    Outcome outcome() { return submitted ? result : Outcome.WAITING; }

    void receive(byte[] event) {
        if (result != Outcome.WAITING || event.length != 20 || event[0] != 1 ||
            MonitorCommands.read32(event, 16) != token) return;
        byte[] first = request[0];
        int kind = event[1] & 255;
        if (first[1] == 0x10) {
            if (kind != 2 && kind != 3) return;
            // Older C5 firmware clears bit 5 even for a successful CAN2 TX.
            // Type 3 also uses bit 5 for stuffing. Use the originating request
            // and echoed ID, flags, DLC and bytes when the channel is ambiguous.
            if (kind == 2 && !legacyChannel && (event[2] & 0x20) != (first[2] & 0x20)) return;
            if ((event[2] & 3) != (first[2] & 3)) return;
            for (int i = 3; i < 16; i++) if (event[i] != first[i]) return;
            // Byte2 bits 6+7: the device dropped the queued frame before it
            // reached the bus (motor stop or UART switch); not a TX failure.
            result = kind == 2 ? Outcome.SENT : (event[2] & 0xfc) == 0xc0 ? Outcome.CANCELLED : Outcome.FAILED;
            return;
        }
        int index = event[8] & 255;
        if (kind != 0x1d || (event[2] & 0x80) == 0 || index >= request.length) return;
        byte[] part = request[index];
        if ((event[2] & 0x3f) != part[2]) return;
        for (int i = 3; i < 16; i++) if (event[i] != part[i]) return;
        if ((event[2] & 0x40) != 0) {
            result = Outcome.FAILED;
        } else {
            fragmentMask |= 1 << index;
            if (fragmentMask == (1 << request.length) - 1) result = Outcome.SENT;
        }
    }
}
