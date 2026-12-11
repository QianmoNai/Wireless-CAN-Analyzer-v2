package dev.qianmo.canview;

import java.util.ArrayDeque;
import java.util.Iterator;
import java.util.Map;

/**
 * Developer-mode control of one motor on one analyzer, the Android counterpart of
 * the desktop engine's control_* methods. Not thread safe: the caller serializes
 * every call (MainActivity holds its transport lock) and owns the single write lane.
 *
 * Order on the lane: stop frames, guard renewals, queued commands (arm, enable,
 * one-shot setpoints and actions), then streaming setpoints. The device guard
 * (command 0x24) stops the motor by itself once renewals stop arriving.
 */
final class MotorSession {
    static final long RENEW_MS = 100;
    static final long UI_TIMEOUT_MS = 3000;
    static final long ARM_REPLY_MS = 1000;
    // The first renewal's OK must come back within this window from when it was
    // put on the lane: the device processed it no earlier, so the lease it
    // renewed is still running. A later OK may describe an expired lease whose
    // trip notice is still on the way. 300 ms lease less a margin.
    static final long FIRST_RENEW_REPLY_MS = 250;
    static final long BUSY_WAIT_MS = 2000;
    static final long BUSY_RETRY_MS = 50;
    static final long STOP_TIMEOUT_MS = 500;
    static final int MAX_QUEUED = 4;

    /** One UI update, mirrored to the page as a "motorControl" event. */
    static final class Report {
        boolean armed, streaming, tripped, info, stopFailed, toast;
        Boolean stopSent;
        String key = "", message = "";
        // Key of an arm that ended before the device confirmed it, so the page can unlock its target.
        String attempt = "";
    }
    interface Listener { void report(Report report); }

    enum State { IDLE, ARMING, ARMED }
    enum Kind { ARM, ENABLE, ONCE, FIRST_RENEW, RENEW, STREAM, GUARD_STOP, STOP_FRAME, SILENT_STOP, PROBE }

    private static final class Entry {
        final Kind kind; final byte[] packet; final long notBefore;
        Entry(Kind kind, byte[] packet, long notBefore) { this.kind = kind; this.packet = packet; this.notBefore = notBefore; }
    }

    private final Listener listener;
    private final ArrayDeque<Entry> stops = new ArrayDeque<>(), commands = new ArrayDeque<>(), probes = new ArrayDeque<>();
    private State state = State.IDLE;
    private MotorControl.Target target;
    private String key = "";
    private Entry inFlight;
    private int nextToken;
    private int armToken;
    private boolean armAccepted;
    // First renewal after the arm reply. It carries renewToken so the device
    // answers it; the session only becomes ARMED (enable, setpoints) on an OK
    // answer with slot 0 still armed. A failed write, a refusal, a trip or no
    // answer before renewDeadline cancels the takeover.
    private int renewToken;
    private boolean renewPending;
    private long renewSentAt, renewDeadline;
    private long armDeadline, busyDeadline, renewAt, seen, nextAt;
    private byte[] stream;
    private int hz;
    // Setpoint TTL of a host control loop: release when it stops updating.
    private int ttl;
    private long expires;
    // Release in progress: reported when both stop writes finish or time out.
    private String releaseMessage;
    private boolean releaseDji, guardStopOk, stopFrameOk;
    private int releaseWrites;
    private long releaseDeadline;

    MotorSession(Listener listener, int seed) {
        this.listener = listener;
        nextToken = seed;
    }

    State state() { return state; }
    boolean active() { return state != State.IDLE; }
    boolean armed() { return state == State.ARMED; }
    String key() { return key; }
    /** Stop writes still queued or in flight. */
    boolean stopping() { return releaseMessage != null || !stops.isEmpty() || (inFlight != null && isStop(inFlight.kind)); }
    boolean writing() { return inFlight != null; }
    /** Until when a disconnect should wait for pending stop writes. */
    long stopDeadline(long now) { return releaseMessage != null ? releaseDeadline : now + STOP_TIMEOUT_MS; }
    /** Work that must take the lane before the next manual command, query or telemetry write. */
    boolean urgent(long now) { return !stops.isEmpty() || (state == State.ARMED && now >= renewAt) || (state == State.ARMING && renewPending); }

    private int token() {
        do nextToken++; while (nextToken == 0);
        return nextToken;
    }

    private static boolean isStop(Kind kind) { return kind == Kind.GUARD_STOP || kind == Kind.STOP_FRAME || kind == Kind.SILENT_STOP; }

    private String lastAttempt = "";
    // The page learns about an arm only from the armed report (for DM after the enable write).
    private boolean announced;
    // A device trip is in progress whose final 0x25 result (status 3) has not arrived.
    private boolean awaitingDone;
    private String releaseAttempt = "";

    private void report(boolean armed, String message) {
        Report r = new Report();
        r.attempt = takeAttempt();
        r.armed = armed; r.key = armed ? key : ""; r.message = message;
        listener.report(r);
    }

    /** Starts arming the device guard; motor frames only follow its confirmation. */
    void arm(MotorControl.Target next, String nextKey, long now) {
        if (active()) release("已切换控制对象", now);
        lastAttempt = "";
        target = next; key = nextKey == null ? "" : nextKey;
        state = State.ARMING;
        busyDeadline = now + BUSY_WAIT_MS;
        stream = null; hz = 0;
        queueArm(now);
    }

    private void queueArm(long notBefore) {
        MotorControl.Frame stop = target.stopFrame();
        armToken = token(); armAccepted = false; armDeadline = 0;
        commands.addLast(new Entry(Kind.ARM, MotorControl.guardArm(0, target.channel, stop.id, stop.data, armToken), notBefore));
    }

    void keepalive(long now) { if (armed()) seen = now; }

    /** Returns null when queued, otherwise the reason it was refused. */
    String setpoint(Map<String, Double> values, int rate, long now) { return setpoint(values, rate, now, false, 0); }

    /**
     * quiet: no report (a host control loop updates the stream every tick).
     * ttlMs: nonzero releases the session when no further setpoint arrives in time.
     */
    String setpoint(Map<String, Double> values, int rate, long now, boolean quiet, int ttlMs) {
        if (!armed()) return "请先接管电机";
        if (rate != 0 && (rate < MotorControl.STREAM_MIN_HZ || rate > MotorControl.STREAM_MAX_HZ)) return "持续发送频率须为 1–100 Hz";
        if (ttlMs != 0 && (ttlMs < MotorControl.SETPOINT_TTL_MIN_MS || ttlMs > MotorControl.SETPOINT_TTL_MAX_MS)) return "给定有效期须为 50–2000 ms";
        MotorControl.Frame frame;
        try { frame = target.setpoint(values); } catch (IllegalArgumentException e) { return e.getMessage(); }
        seen = now;
        ttl = ttlMs; expires = ttlMs != 0 ? now + ttlMs : 0;
        byte[] packet = MotorControl.canCommand(frame.id, frame.data, target.channel, 0);
        if (rate == 0) {
            if (commands.size() >= MAX_QUEUED) return "电机指令发送过快，请稍后再试";
            stream = null; hz = 0;
            commands.addLast(new Entry(Kind.ONCE, packet, 0));
        } else {
            stream = packet; hz = rate; nextAt = now;
        }
        if (quiet) return null;
        Report r = new Report();
        r.armed = true; r.key = key; r.streaming = rate != 0;
        r.message = rate != 0 ? "持续发送 " + rate + " Hz" : "已发送一次给定";
        listener.report(r);
        return null;
    }

    /** A read-only frame (Damiao CTRL_MODE read), independent of the control session. */
    String probe(byte[] packet) {
        if (probes.size() >= 2) return "读取请求过于频繁，请稍后再试";
        probes.addLast(new Entry(Kind.PROBE, packet, 0));
        return null;
    }

    String action(String action, long now) {
        if (!armed()) return "请先接管电机";
        if (!"enable".equals(action) && !"clearError".equals(action) && !"setZero".equals(action)) return "不支持的电机操作";
        MotorControl.Frame frame;
        try { frame = target.special(action); } catch (IllegalArgumentException e) { return e.getMessage(); }
        if (commands.size() >= MAX_QUEUED) return "电机指令发送过快，请稍后再试";
        seen = now;
        commands.addLast(new Entry(Kind.ONCE, MotorControl.canCommand(frame.id, frame.data, target.channel, 0), 0));
        return null;
    }

    /**
     * Stop the motor: guard stop first (it also flushes queued setpoints in firmware), then a direct stop frame.
     * Before the device confirmed the guard no motor frame went out, so only the guard is withdrawn:
     * a direct stop (a DJI zero group in particular) would hit motors this session never controlled.
     */
    void release(String message, long now) {
        if (!active()) return;
        boolean confirmed = state == State.ARMED;
        boolean armSent = confirmed || armAccepted || renewToken != 0 || (inFlight != null && inFlight.kind == Kind.ARM);
        MotorControl.Target old = target;
        clearSession();
        if (!armSent) { report(false, message + "，未发送任何电机指令"); return; }
        if (!confirmed) {
            // The device may have armed already. The protocol has no silent disarm:
            // a guard stop (like the 300 ms lease expiring) sends the armed stop frame
            // once. The host itself sends no CAN frame.
            stops.addLast(new Entry(Kind.SILENT_STOP, MotorControl.guardStop(0), 0));
            report(false, message + "；设备尚未确认看门狗，App 未发送任何电机帧（若设备已启用看门狗，会按其停止帧收尾）");
            return;
        }
        MotorControl.Frame stop = old.stopFrame();
        stops.addLast(new Entry(Kind.GUARD_STOP, MotorControl.guardStop(token()), 0));
        stops.addLast(new Entry(Kind.STOP_FRAME, MotorControl.canCommand(stop.id, stop.data, old.channel, 0), 0));
        releaseAttempt = takeAttempt();
        releaseMessage = message; releaseDji = old.dji(); guardStopOk = stopFrameOk = false; releaseWrites = 0;
        releaseDeadline = now + STOP_TIMEOUT_MS;
    }

    /** Ends control without host stop frames, e.g. after the device switched to UART and flushed the guard itself. */
    void end(String message) {
        if (!active()) return;
        clearSession();
        report(false, message);
    }

    /** The connection is gone: drop every pending write. Reports a release that never got out. */
    void reset() {
        boolean wasActive = active();
        clearSession();
        stops.clear();
        probes.clear();
        inFlight = null;
        if (releaseMessage != null) finishRelease(guardStopOk || stopFrameOk);
        else if (wasActive) report(false, "连接已断开；上位机未能发出停止指令，设备端看门狗会在 " + MotorControl.GUARD_TIMEOUT_MS + " ms 内自动发送停止帧");
        if (awaitingDone) {
            // The device's CAN result can no longer arrive: say so instead of staying silent.
            awaitingDone = false;
            Report r = new Report();
            r.info = true; r.toast = true;
            r.message = "连接已断开，未收到设备端停止帧的 CAN 发送结果，停机结果未知；请确认电机已停止";
            listener.report(r);
        }
    }

    private String takeAttempt() { String a = lastAttempt; lastAttempt = ""; return a; }

    private void clearSession() {
        lastAttempt = state == State.ARMING || (state == State.ARMED && !announced) ? key : "";
        announced = false;
        state = State.IDLE; target = null; key = ""; stream = null; hz = 0; ttl = 0; expires = 0; armAccepted = false; armToken = 0;
        renewToken = 0; renewPending = false; renewDeadline = 0;
        commands.clear();
    }

    /** Next packet for the idle lane, or null. manualQueued holds back streaming only. */
    Entry next(long now, boolean manualQueued) {
        if (inFlight != null) return null;
        Entry entry = null;
        if (!stops.isEmpty()) entry = stops.removeFirst();
        else if (state == State.ARMING && renewPending) {
            renewPending = false; renewSentAt = now; renewDeadline = now + FIRST_RENEW_REPLY_MS;
            entry = new Entry(Kind.FIRST_RENEW, MotorControl.guardRenew(renewToken), 0);
        } else if (state == State.ARMED && now >= renewAt) {
            renewAt = now + RENEW_MS;
            entry = new Entry(Kind.RENEW, MotorControl.guardRenew(0), 0);
        } else if (!commands.isEmpty() && commands.peekFirst().notBefore <= now) {
            entry = commands.removeFirst();
            // The enable frame relies on the confirmed first renewal: once its
            // window has passed (the lane was busy), a silent renewal written
            // since is no substitute for that confirmation.
            if (entry.kind == Kind.ENABLE && now - renewSentAt >= FIRST_RENEW_REPLY_MS) {
                cancelTakeover("首条心跳确认后 " + (now - renewSentAt) + " ms 仍未发出使能，租约确认已过期");
                entry = stops.pollFirst();
            }
        }
        else if (!probes.isEmpty()) entry = probes.removeFirst();
        else if (state == State.ARMED && stream != null && now >= nextAt && !manualQueued) {
            nextAt = Math.max(nextAt + 1000L / hz, now);
            entry = new Entry(Kind.STREAM, stream, 0);
        }
        inFlight = entry;
        return entry;
    }

    /** Same as next(), returning only the bytes to write. */
    byte[] nextPacket(long now, boolean manualQueued) {
        Entry entry = next(now, manualQueued);
        return entry == null ? null : entry.packet;
    }

    /** Transport result of the packet returned by next(): 0 accepted, anything else rejected or not submitted. */
    void written(int status, long now) {
        Entry entry = inFlight;
        inFlight = null;
        if (entry == null) return;
        switch (entry.kind) {
            case ARM:
                if (state != State.ARMING || MotorControl.token(entry.packet) != armToken) return;
                if (status != 0) {
                    clearSession();
                    report(false, "未接管：设备未确认断线保护（看门狗），未发送任何电机指令；请升级到支持开发者模式的固件（状态 " + status + "）");
                    return;
                }
                armAccepted = true; armDeadline = now + ARM_REPLY_MS;
                return;
            case FIRST_RENEW:
                if (state != State.ARMING || MotorControl.token(entry.packet) != renewToken) return;
                if (status != 0) cancelTakeover("首条心跳发送失败（状态 " + status + "）");
                return;
            case ENABLE:
                if (status != 0 && active()) release("使能指令发送失败（状态 " + status + "），已停止接管", now);
                else if (status == 0 && armed()) armedReport("已接管并发送使能指令");
                return;
            case ONCE:
                if (status != 0 && armed()) report(true, "设备拒绝电机指令（状态 " + status + "），未发送");
                return;
            case GUARD_STOP:
                guardStopOk = status == 0; releaseWrite();
                if (status == 0) awaitingDone = true;
                return;
            case STOP_FRAME:
                stopFrameOk = status == 0; releaseWrite();
                return;
            default:
                // Renewals and streamed setpoints are best effort: link loss is
                // reported by the transport and the device guard stops the motor.
        }
    }

    private void releaseWrite() {
        if (releaseMessage != null && ++releaseWrites >= 2) finishRelease(guardStopOk || stopFrameOk);
    }

    private void finishRelease(boolean sent) {
        String message = releaseMessage;
        releaseMessage = null;
        if (message == null) return;
        if (sent) message += "，已发出停止 / 失能指令" + (releaseDji ? "（零给定，不代表转子已停转）" : "");
        else message += "；上位机未能发出停止指令，设备端看门狗会在 " + MotorControl.GUARD_TIMEOUT_MS + " ms 内自动发送停止帧";
        Report r = new Report();
        r.stopSent = sent; r.message = message; r.attempt = releaseAttempt;
        releaseAttempt = "";
        listener.report(r);
    }

    /** The device armed but the first renewal was not confirmed: withdraw the lease, no motor frame went out. */
    private void cancelTakeover(String why) {
        clearSession();
        stops.addLast(new Entry(Kind.SILENT_STOP, MotorControl.guardStop(0), 0));
        report(false, "未接管：" + why + "，已撤回看门狗，未发送使能或给定");
    }

    private void armedReport(String what) {
        announced = true;
        report(true, what + "；断线或 " + MotorControl.GUARD_TIMEOUT_MS + " ms 无心跳时设备会自动发送停止帧");
    }

    /** Guard event 0x25: arm replies (nonzero token) and asynchronous trips (token 0). */
    void event(byte[] p, long now) {
        if (p == null || p.length != 20 || (p[1] & 255) != MotorControl.GUARD_EVENT) return;
        int token = MotorControl.token(p), status = p[2] & 255, reason = p[4] & 255;
        if (token != 0) {
            if (state == State.ARMING && renewToken != 0 && token == renewToken) {
                if (status != MotorControl.GUARD_OK || (p[3] & 1) == 0) {
                    String why = MotorControl.guardReason(reason);
                    cancelTakeover("设备拒绝首条心跳：" + (why.isEmpty() ? "状态 " + status : why)
                        + (status == MotorControl.GUARD_TRIPPED ? MotorControl.guardHeartbeats(p) : ""));
                    return;
                }
                if (now - renewSentAt >= FIRST_RENEW_REPLY_MS) {
                    cancelTakeover("首条心跳确认过晚（" + (now - renewSentAt) + " ms），租约可能已到期");
                    return;
                }
                state = State.ARMED; renewToken = 0; renewDeadline = 0;
                seen = now; renewAt = renewSentAt + RENEW_MS;
                MotorControl.Frame enable = target.enableFrame();
                if (enable != null) commands.addFirst(new Entry(Kind.ENABLE, MotorControl.canCommand(enable.id, enable.data, target.channel, 0), 0));
                else armedReport("已接管");
                return;
            }
            if (state != State.ARMING || token != armToken) return;
            if (status == MotorControl.GUARD_REJECTED && reason == MotorControl.GUARD_REASON_BUSY && now < busyDeadline) {
                // The previous motor's stop frame is still pending on the device;
                // it keeps that frame and this arm waits instead of replacing it.
                queueArm(now + BUSY_RETRY_MS);
                return;
            }
            if (status != MotorControl.GUARD_OK) {
                String why = MotorControl.guardReason(reason);
                clearSession();
                report(false, "未接管：设备拒绝启用断线保护：" + (why.isEmpty() ? "状态 " + status : why));
                return;
            }
            // The device started its 300 ms lease when it accepted the arm and the
            // reply already spent part of it on the link: the first renewal goes
            // out now, and the session stays ARMING until the device confirms it.
            armAccepted = false; armToken = 0;
            renewToken = token(); renewPending = true; renewDeadline = 0;
            return;
        }
        String why = MotorControl.guardReason(reason);
        if (why.isEmpty()) why = "设备端看门狗已触发";
        if (status == MotorControl.GUARD_TRIPPED && active()) {
            boolean dji = target.dji();
            clearSession();
            awaitingDone = true;
            Report r = new Report();
            r.tripped = true; r.toast = true; r.attempt = takeAttempt();
            r.message = why + MotorControl.guardHeartbeats(p) + "；保护已触发，设备正在发送" + (dji ? "零给定" : "失能") + "帧，等待发送结果";
            listener.report(r);
        } else if (status == MotorControl.GUARD_DONE) {
            int sent = p[6] & 255, failed = p[7] & 255;
            awaitingDone = false;
            Report r = new Report();
            r.info = true; r.armed = armed(); r.key = armed() ? key : "";
            r.stopFailed = failed != 0 || sent == 0; r.toast = r.stopFailed;
            r.message = (sent != 0 ? "设备端停止帧：" + sent + " 帧收到 CAN ACK" : "设备端停止帧未收到 CAN ACK")
                + (failed != 0 ? "，" + failed + " 帧重试后仍失败，请立即断开电机电源" : "")
                + "（ACK 只说明总线有节点应答，大疆零给定也不代表转子已停转）";
            listener.report(r);
        }
    }

    /** Timeouts: arm reply, page keepalive and the host-side stop budget. */
    void tick(long now) {
        if (state == State.ARMING && armAccepted && now >= armDeadline) {
            clearSession();
            // The device may have armed even though its reply was lost.
            stops.addLast(new Entry(Kind.SILENT_STOP, MotorControl.guardStop(0), 0));
            report(false, "未接管：设备未确认断线保护（看门狗），未发送任何电机指令；请升级到支持开发者模式的固件");
        } else if (state == State.ARMING && renewDeadline != 0 && now >= renewDeadline) {
            cancelTakeover("首条心跳未在 " + FIRST_RENEW_REPLY_MS + " ms 内得到设备确认");
        } else if (state == State.ARMED && now - seen > UI_TIMEOUT_MS) {
            release("界面超过 3 秒无响应", now);
        } else if (state == State.ARMED && expires != 0 && now > expires) {
            release("上位机控制循环超过 " + ttl + " ms 未更新给定", now);
        }
        if (releaseMessage != null && now >= releaseDeadline) {
            for (Iterator<Entry> it = stops.iterator(); it.hasNext();) if (it.next().kind != Kind.SILENT_STOP) it.remove();
            finishRelease(guardStopOk || stopFrameOk);
        }
    }
}
