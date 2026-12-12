package dev.qianmo.canview;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;

/** Frame encodings match desktop/can_scope/motor_control.py; session order and stop paths. */
public final class MotorControlTest {
    private static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    private static String hex(byte[] data) {
        StringBuilder out = new StringBuilder();
        for (byte b : data) out.append(String.format("%02x", b & 255));
        return out.toString();
    }
    private static Map<String, Double> values(Object... pairs) {
        Map<String, Double> out = new HashMap<>();
        for (int i = 0; i < pairs.length; i += 2) out.put((String) pairs[i], ((Number) pairs[i + 1]).doubleValue());
        return out;
    }
    private static void refused(Runnable action, String message) {
        try { action.run(); } catch (IllegalArgumentException expected) { return; }
        throw new AssertionError(message);
    }
    private static byte[] event(int status, int reason, int token) {
        byte[] p = new byte[20]; p[0] = 1; p[1] = 0x25; p[2] = (byte) status; p[4] = (byte) reason;
        p[16] = (byte) token; p[17] = (byte) (token >> 8); p[18] = (byte) (token >> 16); p[19] = (byte) (token >>> 24);
        return p;
    }

    /** The device's answer to the first renewal: status, armed-slot bitmap, token. */
    private static byte[] renewReply(int status, int mask, int token) {
        byte[] p = event(status, status == MotorControl.GUARD_OK ? 0 : 1, token); p[3] = (byte) mask;
        return p;
    }

    /** Writes the first renewal and confirms it (OK, slot 0 armed). */
    private static void confirmRenew(MotorSession s, long now) {
        byte[] r = s.nextPacket(now, false);
        check(r[1] == 0x24 && r[2] == 2 && MotorControl.token(r) != 0, "first renewal carries a token");
        s.written(0, now);
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(r)), now);
    }

    public static void main(String[] args) {
        encodings();
        session();
        gate();
        visualControl();
        System.out.println("MotorControlTest: frame encodings, guard packets, arm/renew/stream order, trips, stop paths, CTRL_MODE read and setpoint TTL PASS");
    }

    private static void encodings() {
        MotorControl.Target mit = new MotorControl.Target("dm4310", 2, 1, "mit", 12.5, 30, 10);
        MotorControl.Frame f = mit.setpoint(values("p", 1.0, "v", -2.5, "kp", 10, "kd", 1, "t", 0.5));
        check(f.id == 1 && hex(f.data).equals("8a3c754051333865"), "MIT packing matches desktop");
        f = mit.stopFrame();
        check(f.id == 1 && hex(f.data).equals("fffffffffffffffd"), "DM stop = disable");
        check(hex(mit.enableFrame().data).equals("fffffffffffffffc"), "DM enable");
        refused(() -> mit.setpoint(values("p", 13, "v", 0, "kp", 0, "kd", 0, "t", 0)), "position out of range");
        refused(() -> mit.setpoint(values("p", 0, "v", 0, "kp", 0, "kd", 0)), "missing torque");
        refused(() -> mit.setpoint(values("p", 12.5, "v", 30, "kp", 500, "kd", 5, "t", 9.991)), "special-command collision");

        MotorControl.Target posvel = new MotorControl.Target("dm4310", 1, 3, "posvel", 12.5, 30, 10);
        f = posvel.setpoint(values("p", 1.5, "v", 2));
        check(f.id == 0x103 && hex(f.data).equals("0000c03f00000040"), "position-speed float pair");
        check(posvel.stopFrame().id == 0x103, "special commands use the mode-offset ID");
        refused(() -> posvel.setpoint(values("p", 1, "v", -1)), "negative speed limit");
        MotorControl.Target forcepos = new MotorControl.Target("dm4310", 1, 3, "forcepos", 12.5, 30, 10);
        f = forcepos.setpoint(values("p", 0.12, "v", 1.5, "i", 0.2));
        check(f.id == 0x303 && hex(f.data).equals("8fc2f53d9600d007"), "force-position: float position, u16 speed x100, u16 current x10000");
        check(forcepos.stopFrame().id == 0x303 && hex(forcepos.enableFrame().data).equals("fffffffffffffffc"), "force-position specials at 0x300 + ID");
        f = forcepos.setpoint(values("p", 0, "v", 0.125, "i", 0.00005));
        check(hex(f.data).equals("000000000d000100"), "force-position rounds half up like desktop");
        f = forcepos.setpoint(values("p", 0, "v", 0.004999999999999999, "i", 0.000049999999999999996));
        check(hex(f.data).equals("0000000000000000"), "force-position just below half a unit rounds down like desktop");
        f = forcepos.setpoint(values("p", 0, "v", 0.005, "i", 0.00005));
        check(hex(f.data).equals("0000000001000100"), "force-position half a unit rounds up like desktop");
        refused(() -> forcepos.setpoint(values("p", 0, "v", 30.1, "i", 0.1)), "force-position speed above V_MAX");
        refused(() -> forcepos.setpoint(values("p", 0, "v", 1, "i", 1.01)), "force-position current above 1");
        refused(() -> forcepos.setpoint(values("p", 0, "v", 1)), "force-position missing current");
        MotorControl.Target wide = new MotorControl.Target("dm4310", 1, 3, "forcepos", 12.5, 200, 10);
        check(hex(wide.setpoint(values("p", 0, "v", 100, "i", 0)).data).substring(8, 12).equals("1027"), "force-position speed field tops out at 100 rad/s");
        refused(() -> wide.setpoint(values("p", 0, "v", 100.01, "i", 0)), "force-position speed above 100 rad/s");
        refused(() -> new MotorControl.Target("dm4310", 1, 0x4FF, "forcepos", 12.5, 30, 10), "force-position ID beyond 0x7FE");
        MotorControl.Target velocity = new MotorControl.Target("dm4310", 1, 3, "velocity", 12.5, 30, 10);
        f = velocity.setpoint(values("v", -3.25));
        check(f.id == 0x203 && hex(f.data).equals("000050c0"), "velocity float");

        MotorControl.Target c620 = new MotorControl.Target("c620", 1, 6, null, Double.NaN, Double.NaN, Double.NaN);
        f = c620.setpoint(values("raw", -1000));
        check(f.id == 0x1FF && hex(f.data).equals("0000fc1800000000"), "C620 ID 6 in group 0x1FF slot 1");
        check(hex(c620.stopFrame().data).equals("0000000000000000") && c620.enableFrame() == null, "DJI stop zeroes the group");
        refused(() -> c620.special("enable"), "DJI has no special commands");
        refused(() -> c620.setpoint(values("raw", 16385)), "C620 limit");
        MotorControl.Target gm = new MotorControl.Target("gm6020", 2, 2, null, Double.NaN, Double.NaN, Double.NaN);
        check(hex(gm.setpoint(values("raw", 25000)).data).equals("000061a800000000") && gm.group == 0x1FF, "GM6020 voltage group");
        refused(() -> gm.setpoint(values("raw", 25001)), "GM6020 manual v1.4 limit");

        refused(() -> new MotorControl.Target("gm3510", 1, 1, null, 0, 0, 0), "GM3510 not controllable");
        refused(() -> new MotorControl.Target("dm_imu_l1", 1, 1, "mit", 1, 1, 1), "IMU not controllable");
        refused(() -> new MotorControl.Target("dm4310", 1, 1, "hybrid", 1, 1, 1), "unknown DM mode not supported");
        refused(() -> new MotorControl.Target("dm4310", 1, 0x700, "velocity", 1, 1, 1), "offset ID beyond 0x7FE");
        refused(() -> new MotorControl.Target("dm_custom", 1, 1, "mit", Double.NaN, 1, 1), "custom limits required");
        refused(() -> new MotorControl.Target("c610", 3, 1, null, 0, 0, 0), "channel");
        refused(() -> new MotorControl.Target("c610", 1, 9, null, 0, 0, 0), "DJI ID");

        check(hex(MotorControl.guardArm(0, 2, 0x1FF, new byte[8], 0x1234)).equals("01240110ff010000000000000000000034120000"), "arm packet");
        check(hex(MotorControl.guardRenew(0)).equals("0124020000000000000000000000000000000000"), "renew packet");
        byte[] summary = event(MotorControl.GUARD_TRIPPED, 1, 0);
        check(MotorControl.guardHeartbeats(summary).isEmpty(), "older firmware: no heartbeat summary");
        summary[12] = (byte) 210; summary[14] = 37;
        check(MotorControl.guardHeartbeats(summary).contains("210 ms 处理首条心跳，共处理 37 条"), "heartbeat summary");
        check(hex(MotorControl.guardStop(7)).equals("0124030000000000000000000000000007000000"), "stop packet");
        byte[] enable = MotorControl.canCommand(0x101, mit.enableFrame().data, 2, 0);
        check(hex(enable).equals("0110200801010000fffffffffffffffc00000000"), "CAN2 standard frame");
    }

    /** Manual sends wait while a motor write holds the shared lane. */
    private static void gate() {
        ArrayList<byte[]> writes = new ArrayList<>();
        boolean[] open = {false};
        CanWriteQueue q = new CanWriteQueue(p -> { writes.add(p); return true; }, new CanWriteQueue.Listener() {
            public void submitted(CanWriteQueue.Command c) {}
            public void failed(CanWriteQueue.Command c, String code, String message) { throw new AssertionError(code); }
        }, 100, () -> open[0]);
        byte[] p = new byte[20]; p[0] = 1; p[1] = 0x10; p[16] = 9;
        check(q.enqueue(new byte[][]{p}, 9, 1, 0x10, 0) && writes.isEmpty() && !q.hasActive() && q.queued() == 1, "closed gate holds the command");
        q.resume(1);
        check(writes.isEmpty(), "still closed");
        open[0] = true; q.resume(2);
        check(writes.size() == 1 && q.hasActive(), "resumes when the lane opens");
        // Fragments of the active command stay back to back; the next command re-arbitrates.
        byte[] fd = new byte[20]; fd[0] = 1; fd[1] = 0x1e; fd[16] = 10;
        q.onWriteResult(0, 3);
        check(q.enqueue(new byte[][]{fd, fd}, 10, 1, 0x1e, 4) && writes.size() == 2, "FD command starts");
        p[16] = 11;
        check(q.enqueue(new byte[][]{p}, 11, 1, 0x10, 5), "next command queued");
        open[0] = false; // a motor stop or renewal became urgent
        q.onWriteResult(0, 6);
        check(writes.size() == 3, "second fragment still follows the first");
        q.onWriteResult(0, 7);
        check(writes.size() == 3 && !q.hasActive() && q.queued() == 1, "next manual command waits for the motor write");
        open[0] = true; q.resume(8);
        check(writes.size() == 4, "then it goes");
    }

    private static void session() {
        ArrayList<MotorSession.Report> reports = new ArrayList<>();
        MotorSession s = new MotorSession(reports::add, 0x40);
        MotorControl.Target dm = new MotorControl.Target("dm4310", 1, 1, "mit", 12.5, 30, 10);
        check(s.nextPacket(0, false) == null, "idle session writes nothing");
        check(s.setpoint(values("p", 0, "v", 0, "kp", 0, "kd", 0, "t", 0), 0, 0) != null, "setpoint before arm");

        s.arm(dm, "k1", 0);
        byte[] arm = s.nextPacket(0, false);
        check(arm[1] == 0x24 && arm[2] == 1 && hex(arm).substring(16, 32).equals("fffffffffffffffd"), "arm carries the stop frame");
        check(s.nextPacket(1, false) == null, "one write in flight");
        s.written(0, 2);
        check(s.nextPacket(3, false) == null, "no motor frame before the guard confirms");
        int token = MotorControl.token(arm);
        s.event(event(MotorControl.GUARD_OK, 0, token + 1), 4);
        check(!s.armed(), "foreign token ignored");
        s.event(event(MotorControl.GUARD_OK, 0, token), 5);
        check(!s.armed() && s.active(), "not armed before the first renewal is confirmed");
        byte[] firstRenew = s.nextPacket(5, false);
        check(firstRenew[1] == 0x24 && firstRenew[2] == 2 && MotorControl.token(firstRenew) != 0, "first renewal right after the arm reply, with a token");
        check(s.setpoint(values("p", 0, "v", 0, "kp", 0, "kd", 0, "t", 0), 0, 5) != null, "no setpoint before the renewal is confirmed");
        s.written(0, 5);
        check(s.nextPacket(5, false) == null, "no enable while the answer is pending");
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(firstRenew)), 6);
        check(s.armed(), "armed after confirmation");
        byte[] enable = s.nextPacket(6, false);
        check(enable[1] == 0x10 && (enable[15] & 255) == 0xFC, "enable first");
        s.written(0, 7);
        check(reports.get(reports.size() - 1).armed && reports.get(reports.size() - 1).key.equals("k1"), "armed report");
        check(s.nextPacket(8, false) == null, "renewal waits for its period");
        byte[] renew = s.nextPacket(105, false);
        check(renew[1] == 0x24 && renew[2] == 2 && MotorControl.token(renew) == 0, "silent renewal at 100 ms");
        s.written(0, 106);

        check(s.setpoint(values("p", 0, "v", 1, "kp", 0, "kd", 1, "t", 0), 50, 110) == null, "stream accepted");
        byte[] stream = s.nextPacket(110, false);
        check(stream[1] == 0x10 && MotorControl.token(stream) == 0, "streamed setpoint, token 0");
        s.written(0, 111);
        check(s.nextPacket(115, false) == null, "50 Hz spacing");
        check(s.nextPacket(130, true) == null, "manual command goes before streaming");
        check(s.nextPacket(130, false) != null, "next stream frame");
        s.written(0, 131);
        byte[] due = s.nextPacket(210, false);
        check(due[1] == 0x24 && due[2] == 2, "renewal outranks streaming");
        s.written(0, 211);
        check(s.action("setZero", 212) == null, "action queued");
        byte[] zero = s.nextPacket(212, false);
        check((zero[15] & 255) == 0xFE, "one-shot command before the stream");
        s.written(0, 213);

        // Explicit stop: guard stop, then the direct stop frame, then one report.
        int before = reports.size();
        s.release("已停止", 220);
        check(!s.active() && s.stopping(), "stopping");
        byte[] guardStop = s.nextPacket(220, false);
        check(guardStop[2] == MotorControl.GUARD_STOP && MotorControl.token(guardStop) != 0, "guard stop first");
        s.written(0, 221);
        byte[] direct = s.nextPacket(221, false);
        check((direct[15] & 255) == 0xFD, "direct disable");
        s.written(0, 222);
        check(!s.stopping() && reports.size() == before + 1 && Boolean.TRUE.equals(reports.get(before).stopSent), "stop reported as sent");
        check(s.nextPacket(400, false) == null, "nothing after release");

        // Old firmware rejects 0x24: no motor frame is ever sent.
        s.arm(dm, "k2", 500);
        s.nextPacket(500, false);
        s.written(19, 501);
        check(!s.active() && !reports.get(reports.size() - 1).armed, "rejected arm");
        check(s.nextPacket(502, false) == null, "no frames after rejected arm");

        // Missing reply: arm times out and sends a silent guard stop.
        s.arm(dm, "k3", 600);
        s.nextPacket(600, false); s.written(0, 601);
        s.tick(1700);
        check(!s.active(), "arm reply timeout");
        byte[] silent = s.nextPacket(1700, false);
        check(silent[1] == 0x24 && silent[2] == MotorControl.GUARD_STOP, "silent stop after lost reply");
        s.written(0, 1701);

        // Busy slot: retry after 50 ms with a new token.
        s.arm(dm, "k4", 2000);
        byte[] first = s.nextPacket(2000, false); s.written(0, 2001);
        s.event(event(MotorControl.GUARD_REJECTED, MotorControl.GUARD_REASON_BUSY, MotorControl.token(first)), 2002);
        check(s.nextPacket(2010, false) == null, "busy retry waits");
        byte[] retry = s.nextPacket(2060, false);
        check(retry[1] == 0x24 && MotorControl.token(retry) != MotorControl.token(first), "busy retry");
        s.written(0, 2061);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(retry)), 2062);
        confirmRenew(s, 2062);
        check(s.armed(), "armed after retry");
        s.nextPacket(2063, false); s.written(0, 2064);

        // Device trip (token 0) ends control without host stop frames.
        byte[] tripEvent = event(MotorControl.GUARD_TRIPPED, 1, 0);
        tripEvent[12] = (byte) 0xFF; tripEvent[13] = (byte) 0xFF;
        s.event(tripEvent, 2100);
        MotorSession.Report trip = reports.get(reports.size() - 1);
        check(!s.active() && trip.tripped && trip.toast && !s.stopping(), "trip");
        check(trip.message.contains("接管后未处理到任何心跳"), "trip carries the device heartbeat summary");
        byte[] done = event(MotorControl.GUARD_DONE, 1, 0); done[6] = 1;
        s.event(done, 2200);
        check(reports.get(reports.size() - 1).info && !reports.get(reports.size() - 1).stopFailed, "done with ACK");

        // Page keepalive timeout releases.
        s.arm(dm, "k5", 3000);
        byte[] a5 = s.nextPacket(3000, false); s.written(0, 3001);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(a5)), 3002);
        confirmRenew(s, 3002);
        s.nextPacket(3003, false); s.written(0, 3004);
        s.keepalive(5000);
        s.tick(7900);
        check(s.armed(), "keepalive extends");
        s.tick(8100);
        check(!s.active() && s.stopping(), "UI timeout releases");
        // The link stays busy: after 500 ms the release reports that the guard takes over.
        s.tick(8700);
        MotorSession.Report late = reports.get(reports.size() - 1);
        check(Boolean.FALSE.equals(late.stopSent) && !s.stopping(), "unsent stop reported");

        // A lost connection resets everything and reports once.
        s.arm(dm, "k6", 9000);
        byte[] a6 = s.nextPacket(9000, false); s.written(0, 9001);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(a6)), 9002);
        before = reports.size();
        s.reset();
        check(!s.active() && reports.size() == before + 1 && !reports.get(before).armed, "reset reports");
        check(s.nextPacket(9100, false) == null, "nothing after reset");

        // Releasing before the arm left the phone sends nothing.
        s.arm(dm, "k7", 9200);
        s.release("已停止", 9200);
        check(!s.stopping() && s.nextPacket(9201, false) == null, "unsent arm needs no stop");

        // Cancelling before the device confirmed: only the guard is withdrawn, never a CAN frame.
        MotorControl.Target group = new MotorControl.Target("c620", 1, 1, null, Double.NaN, Double.NaN, Double.NaN);
        s.arm(group, "g1", 9210);
        s.nextPacket(9210, false); s.written(0, 9211); // transport accepted, no 0x25 yet
        before = reports.size();
        s.release("连接即将断开", 9212);
        check(reports.size() == before + 1 && reports.get(before).attempt.equals("g1") && !reports.get(before).armed, "unconfirmed release report");
        byte[] w1 = s.nextPacket(9212, false);
        check(w1[1] == 0x24 && w1[2] == MotorControl.GUARD_STOP, "guard withdrawn");
        s.written(0, 9213);
        check(s.nextPacket(9214, false) == null && !s.stopping(), "no zero group for an unconfirmed arm");
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(w1)), 9215);
        check(!s.active(), "late confirmation ignored");
        // Same while the arm write itself is still in flight.
        s.arm(group, "g2", 9220);
        byte[] g2 = s.nextPacket(9220, false);
        s.release("App 已进入后台", 9221);
        s.written(0, 9222); // callback after the cancel
        byte[] w2 = s.nextPacket(9222, false);
        check(w2[1] == 0x24 && w2[2] == MotorControl.GUARD_STOP, "guard withdrawn after in-flight arm");
        s.written(0, 9223);
        check(s.nextPacket(9224, false) == null, "still no CAN frame");
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(g2)), 9225);
        check(!s.active(), "confirmation after cancel ignored");

        // Urgency: due renewals and pending stops go before manual commands; stop budget.
        s.arm(dm, "u1", 9300 - 100);
        byte[] u1 = s.nextPacket(9200, false); s.written(0, 9201);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(u1)), 9202);
        check(s.urgent(9202), "first renewal is urgent right after the arm reply");
        byte[] r1 = s.nextPacket(9202, true); s.written(0, 9203);
        check(r1[1] == 0x24 && r1[2] == 2, "first renewal");
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(r1)), 9203);
        check(!s.urgent(9204), "renewal not yet due");
        check(s.urgent(9302), "due renewal is urgent");
        s.nextPacket(9204, true); s.written(0, 9205); // enable
        s.nextPacket(9302, true); s.written(0, 9303); // renewal
        check(!s.urgent(9304), "renewed");
        s.release("已停止", 9305);
        check(s.urgent(9305) && s.stopDeadline(9305) == 9305 + MotorSession.STOP_TIMEOUT_MS, "stop is urgent with its own deadline");
        check(s.stopDeadline(9400) == 9305 + MotorSession.STOP_TIMEOUT_MS, "remaining budget kept");
        s.nextPacket(9306, true); s.written(0, 9307);
        s.nextPacket(9308, true); s.written(0, 9309);
        check(!s.stopping() && !s.urgent(9310), "stop done");

        // DM: guard confirmed but the enable write not back yet (page still pending), then stop.
        s.arm(dm, "e1", 9500);
        byte[] e1 = s.nextPacket(9500, false); s.written(0, 9501);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(e1)), 9502);
        confirmRenew(s, 9502);
        byte[] en = s.nextPacket(9503, false);
        check((en[15] & 255) == 0xFC && s.armed(), "enable in flight");
        before = reports.size();
        s.release("已停止", 9504);
        s.written(0, 9505); // enable callback after the cancel: no armed report
        check(reports.size() == before, "no armed report after cancel");
        s.nextPacket(9505, false); s.written(0, 9506);
        s.nextPacket(9506, false); s.written(0, 9507);
        MotorSession.Report end = reports.get(reports.size() - 1);
        check(reports.size() == before + 1 && Boolean.TRUE.equals(end.stopSent) && end.attempt.equals("e1"), "final report names the pending arm");
        // Disconnect before the device's CAN result: the result is reported as unknown.
        before = reports.size();
        s.reset();
        MotorSession.Report unknown = reports.get(reports.size() - 1);
        check(reports.size() == before + 1 && unknown.info && !unknown.stopFailed && unknown.toast, "unknown result after disconnect");
        s.reset();
        check(reports.size() == before + 1, "reported once");
        // Stop then disconnect while the stop writes are still pending.
        s.arm(dm, "e2", 9600);
        byte[] e2 = s.nextPacket(9600, false); s.written(0, 9601);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(e2)), 9602);
        confirmRenew(s, 9602);
        s.nextPacket(9603, false); s.written(0, 9604);
        s.release("已停止", 9605);
        s.nextPacket(9605, false); s.written(0, 9606); // guard stop accepted
        before = reports.size();
        s.reset(); // direct stop frame never written
        check(reports.size() == before + 2 && Boolean.TRUE.equals(reports.get(before).stopSent) && reports.get(before + 1).info, "release result and unknown CAN result both reported");
        // A device result that did arrive is not followed by an unknown report.
        s.arm(dm, "e3", 9700);
        byte[] e3 = s.nextPacket(9700, false); s.written(0, 9701);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(e3)), 9702);
        confirmRenew(s, 9702);
        s.nextPacket(9703, false); s.written(0, 9704);
        s.release("已停止", 9705);
        s.nextPacket(9705, false); s.written(0, 9706);
        s.nextPacket(9706, false); s.written(0, 9707);
        byte[] failedDone = event(MotorControl.GUARD_DONE, 3, 0); failedDone[7] = 1;
        s.event(failedDone, 9800);
        check(reports.get(reports.size() - 1).stopFailed, "CAN failure reported");
        before = reports.size();
        s.reset();
        check(reports.size() == before, "nothing unknown after a final result");

        // Switching motors stops the old one first.
        s.arm(dm, "k8", 9300);
        byte[] a8 = s.nextPacket(9300, false); s.written(0, 9301);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(a8)), 9302);
        confirmRenew(s, 9302);
        s.nextPacket(9303, false); s.written(0, 9304); // enable
        MotorControl.Target dji = new MotorControl.Target("c610", 2, 1, null, Double.NaN, Double.NaN, Double.NaN);
        s.arm(dji, "k9", 9400);
        byte[] s1 = s.nextPacket(9400, false); s.written(0, 9401);
        byte[] s2 = s.nextPacket(9401, false); s.written(0, 9402);
        byte[] a9 = s.nextPacket(9402, false);
        check(s1[2] == MotorControl.GUARD_STOP && (s2[15] & 255) == 0xFD && a9[2] == MotorControl.GUARD_ARM && (a9[3] & 255) == 0x10, "old motor stopped before the new arm on CAN2");
        s.written(0, 9403);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(a9)), 9404);
        int beforeDji = reports.size();
        byte[] r9 = s.nextPacket(9405, false);
        check(r9 != null && r9[1] == 0x24 && r9[2] == 2, "DJI renews right after the arm reply");
        check(!s.armed() && reports.size() == beforeDji, "armed report waits for the confirmed first renewal");
        s.written(0, 9406);
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(r9)), 9406);
        check(reports.get(reports.size() - 1).armed, "DJI armed without enable");
        check(s.nextPacket(9407, false) == null, "DJI sends no enable");

        // A failed first renewal write cancels the takeover: no enable, no setpoint.
        s.release("已停止", 9410);
        while (s.stopping()) { s.nextPacket(9411, false); s.written(0, 9411); }
        byte[] stopDone = event(MotorControl.GUARD_DONE, 3, 0); stopDone[6] = 1;
        s.event(stopDone, 9412);
        s.arm(dm, "f1", 9500);
        byte[] f1 = s.nextPacket(9500, false); s.written(0, 9501);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f1)), 9502);
        byte[] fr = s.nextPacket(9502, false);
        check(fr[1] == 0x24 && fr[2] == 2, "first renewal");
        int beforeFail = reports.size();
        s.written(7, 9503);
        MotorSession.Report failed = reports.get(reports.size() - 1);
        check(!s.active() && reports.size() == beforeFail + 1 && !failed.armed && failed.message.contains("首条心跳发送失败") && failed.attempt.equals("f1"), "write failure cancels");
        byte[] fs1 = s.nextPacket(9503, false); s.written(0, 9504);
        check(fs1[2] == MotorControl.GUARD_STOP && MotorControl.token(fs1) == 0, "lease withdrawn silently");
        check(s.nextPacket(9600, false) == null, "no motor frame after the failure");

        // The write succeeds but the device refuses (lease already expired); its
        // async trip notice arrives only afterwards.
        s.arm(dm, "f3", 9620);
        byte[] f3 = s.nextPacket(9620, false); s.written(0, 9621);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f3)), 9622);
        byte[] f3r = s.nextPacket(9622, false); s.written(0, 9623);
        before = reports.size();
        byte[] refused = renewReply(MotorControl.GUARD_TRIPPED, 0, MotorControl.token(f3r));
        refused[12] = (byte) 54; refused[13] = 1; // 310 ms
        s.event(refused, 9625);
        MotorSession.Report rejected = reports.get(reports.size() - 1);
        check(!s.active() && reports.size() == before + 1 && rejected.message.contains("设备拒绝首条心跳") && rejected.message.contains("310 ms"), "device refusal cancels");
        s.event(event(MotorControl.GUARD_TRIPPED, 1, 0), 9630); // the late notice
        check(reports.size() == before + 1, "late notice adds nothing");
        byte[] f3s = s.nextPacket(9631, false); s.written(0, 9632);
        check(f3s[2] == MotorControl.GUARD_STOP && s.nextPacket(9700, false) == null, "no enable after the refusal");
        // An OK answer whose bitmap no longer holds the slot is refused as well.
        s.arm(dm, "f4", 9640);
        byte[] f4 = s.nextPacket(9640, false); s.written(0, 9641);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f4)), 9642);
        byte[] f4r = s.nextPacket(9642, false); s.written(0, 9643);
        s.event(renewReply(MotorControl.GUARD_OK, 0, MotorControl.token(f4r)), 9644);
        check(!s.active(), "slot no longer armed cancels");
        s.nextPacket(9645, false); s.written(0, 9646);
        // No answer within the reply budget cancels too.
        s.arm(dm, "f5", 9650);
        byte[] f5 = s.nextPacket(9650, false); s.written(0, 9651);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f5)), 9652);
        s.nextPacket(9652, false); s.written(0, 9653);
        s.tick(9652 + MotorSession.FIRST_RENEW_REPLY_MS - 1);
        check(s.active() && !s.armed(), "still waiting for the answer");
        s.tick(9652 + MotorSession.FIRST_RENEW_REPLY_MS);
        check(!s.active() && reports.get(reports.size() - 1).message.contains("首条心跳未在 250 ms 内得到设备确认"), "missing answer cancels");
        s.nextPacket(10700, false); s.written(0, 10701);
        check(s.nextPacket(10702, false) == null, "only the guard stop went out");

        // A valid OK that comes back after the lease window (350 ms round trip)
        // is refused even before tick() noticed, and the trip notice that
        // follows in a second batch changes nothing.
        s.arm(dm, "f6", 10800);
        byte[] f6 = s.nextPacket(10800, false); s.written(0, 10801);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f6)), 10802);
        byte[] f6r = s.nextPacket(10802, false); s.written(0, 10803);
        before = reports.size();
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(f6r)), 11152);
        check(!s.active() && reports.size() == before + 1 && reports.get(before).message.contains("确认过晚"), "late OK refused");
        s.event(event(MotorControl.GUARD_TRIPPED, 1, 0), 11160);
        check(reports.size() == before + 1, "late trip notice adds nothing");
        byte[] f6s = s.nextPacket(11161, false); s.written(0, 11162);
        check(f6s[2] == MotorControl.GUARD_STOP && s.nextPacket(11200, false) == null, "no enable, no renewal after the late OK");
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(f6r)), 11210); // a duplicate cannot restart it
        check(!s.active() && s.nextPacket(11300, false) == null, "stale OK cannot restart the takeover");
        // Stop while the first renewal awaits its OK: the OK that follows enables nothing.
        s.arm(dm, "f7", 11400);
        byte[] f7 = s.nextPacket(11400, false); s.written(0, 11401);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f7)), 11402);
        byte[] f7r = s.nextPacket(11402, false); s.written(0, 11403);
        s.release("已停止", 11404);
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(f7r)), 11434);
        check(!s.active(), "stop wins over the later OK");
        byte[] f7s = s.nextPacket(11435, false); s.written(0, 11436);
        check(f7s[2] == MotorControl.GUARD_STOP && s.nextPacket(11500, false) == null, "only the guard stop after the stop");

        // A timely OK, but the lane stays busy past the confirmation window: the
        // silent renewal that goes out first does not license the enable frame.
        s.arm(dm, "f8", 11600);
        byte[] f8 = s.nextPacket(11600, false); s.written(0, 11601);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f8)), 11610);
        byte[] f8r = s.nextPacket(11620, false); s.written(0, 11621);
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(f8r)), 11660);
        check(s.armed(), "timely OK confirms");
        byte[] f8silent = s.nextPacket(11970, false);
        check(f8silent[2] == 2 && MotorControl.token(f8silent) == 0, "silent renewal first");
        s.written(0, 11971);
        before = reports.size();
        byte[] f8next = s.nextPacket(11972, false);
        check(f8next[1] == 0x24 && f8next[2] == MotorControl.GUARD_STOP, "enable past the window is replaced by a guard stop");
        check(!s.active() && reports.size() == before + 1 && reports.get(before).message.contains("仍未发出使能"), "stale enable cancels the takeover");
        s.written(0, 11973);
        check(s.nextPacket(12000 - 1, false) == null, "no enable at all");

        // The link drops while the first renewal is in flight: nothing more goes out.
        s.arm(dm, "f2", 12000);
        byte[] f2 = s.nextPacket(12000, false); s.written(0, 12001);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(f2)), 12002);
        byte[] f2r = s.nextPacket(12002, false);
        int beforeDrop = reports.size();
        s.reset();
        s.written(0, 12003); // late callback after the reset
        s.event(renewReply(MotorControl.GUARD_OK, 1, MotorControl.token(f2r)), 12004); // late answer
        check(!s.active() && reports.size() == beforeDrop + 1 && !reports.get(beforeDrop).armed, "lost link reported once");
        check(s.nextPacket(12100, false) == null, "no enable after the lost link");
    }

    /** Visual control: CTRL_MODE read probe and quiet setpoints with a TTL. */
    private static void visualControl() {
        check(hex(MotorControl.dmReadMode("dm4310", 2, 0x123)).equals("01102004ff0700002301330a0000000000000000"), "CTRL_MODE read: 0x7FF DLC4 [ID_L ID_H 33 0A] on CAN2, token 0");
        refused(() -> MotorControl.dmReadMode("c620", 1, 1), "DJI has no CTRL_MODE");
        refused(() -> MotorControl.dmReadMode("dm_imu_l1", 1, 1), "IMU has no CTRL_MODE");
        refused(() -> MotorControl.dmReadMode("dm4310", 1, 0x7FF), "0x7FF is not a slave ID");
        refused(() -> MotorControl.dmReadMode("dm4310", 3, 1), "channel");

        ArrayList<MotorSession.Report> reports = new ArrayList<>();
        MotorSession s = new MotorSession(reports::add, 0x80);
        check(s.probe(MotorControl.dmReadMode("dm4310", 1, 1)) == null, "probe while idle");
        byte[] probe = s.nextPacket(0, false);
        check(probe != null && (probe[4] & 255) == 0xFF && (probe[5] & 255) == 0x07 && probe[3] == 4, "probe goes out without a session");
        s.written(0, 1);
        check(reports.isEmpty(), "probe sends no report");
        check(s.probe(probe) == null && s.probe(probe) == null && s.probe(probe) != null, "at most two probes queued");
        s.reset();
        check(s.nextPacket(2, false) == null, "reset drops probes");

        MotorControl.Target dm = new MotorControl.Target("dm4310", 1, 1, "mit", 12.5, 30, 10);
        s.arm(dm, "k", 10);
        byte[] arm = s.nextPacket(10, false); s.written(0, 11);
        s.event(event(MotorControl.GUARD_OK, 0, MotorControl.token(arm)), 12);
        confirmRenew(s, 12);
        s.nextPacket(13, false); s.written(0, 14); // enable
        int count = reports.size();
        Map<String, Double> torque = values("p", 0, "v", 0, "kp", 0, "kd", 0, "t", 0.5);
        check(s.setpoint(torque, 50, 20, true, 300) == null && reports.size() == count, "quiet setpoint sends no report");
        check(s.setpoint(torque, 50, 20, true, 10) != null && s.setpoint(torque, 50, 20, true, 5000) != null, "TTL range 50–2000 ms");
        s.tick(200);
        check(s.armed(), "within TTL");
        check(s.setpoint(torque, 50, 250, true, 300) == null, "renewed");
        s.tick(500);
        check(s.armed(), "renewed TTL still running at 500 ms");
        s.tick(551);
        check(!s.armed() && s.stopping(), "TTL expiry releases the session");
        byte[] stop = s.nextPacket(552, false);
        check(stop[1] == 0x24 && stop[2] == 3, "guard stop first");
        s.written(0, 553);
        byte[] frame = s.nextPacket(554, false);
        check(frame[1] == 0x10 && (frame[15] & 255) == 0xFD, "then the disable frame");
        s.written(0, 555);
        MotorSession.Report last = reports.get(reports.size() - 1);
        check(!last.armed && last.message.contains("300 ms 未更新给定") && Boolean.TRUE.equals(last.stopSent), "TTL release report");
    }
}
