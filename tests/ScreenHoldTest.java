package dev.qianmo.canview;

import java.util.ArrayList;
import java.util.List;

/**
 * The screen stays on for the whole BLE link: from connectGatt through the wait for
 * the subscription, across the 800 ms retry after a transient timeout, and off again
 * only on failure or disconnect. The model below repeats MainActivity's order of
 * calls (pinned by tests/test_android_keep_links.py) with a fake window flag, GATT
 * and clock, and records FLAG_KEEP_SCREEN_ON (128) after every updateScreenHold().
 */
public class ScreenHoldTest {
    static final int KEEP_SCREEN_ON = 128;
    static void check(boolean b, String what) { if (!b) throw new AssertionError(what); }

    /** One device panel, BLE only, no OTA. */
    static class Panel {
        boolean closed, ready, lanConnecting, gattOpen, bleRetryWait, bleRetrying, gattFails;
        int retries, generation, flags;
        long now;
        final List<long[]> timers = new ArrayList<>(); // {due, token, kind}
        final List<String> log = new ArrayList<>();

        void updateScreenHold() { flags = ScreenHold.linking(closed, ready, lanConnecting, gattOpen, bleRetryWait) ? KEEP_SCREEN_ON : 0; }
        void state(String value) { updateScreenHold(); log.add(value + "@" + now + ":" + flags); }
        void disconnectDevice() { bleRetrying = false; bleRetryWait = false; generation++; ready = false; gattOpen = false; }
        void fail() { disconnectDevice(); state("idle"); }
        void startConnection() {
            if (ready || gattOpen || lanConnecting) return;
            boolean preserveRetry = bleRetrying, retryWait = bleRetryWait;
            disconnectDevice();
            bleRetryWait = retryWait;
            if (!preserveRetry) retries = 0;
            bleRetrying = false;
            state("connecting");
            if (gattFails) { fail(); return; }
            gattOpen = true;
            bleRetryWait = false; updateScreenHold();
            timers.add(new long[]{now + 15000, generation, 0});
        }
        boolean retryTransientBle(int status) {
            if (status != 8 || closed || retries >= 1 || !gattOpen) return false;
            retries++;
            disconnectDevice();
            bleRetryWait = true;
            state("connecting");
            timers.add(new long[]{now + 800, generation, 1});
            return true;
        }
        void subscribed() { ready = true; state("ready"); }
        void advance(long to) {
            while (true) {
                long[] next = null;
                for (long[] t : timers) if (t[0] <= to && (next == null || t[0] < next[0])) next = t;
                if (next == null) break;
                timers.remove(next);
                now = next[0];
                int token = (int) next[1];
                if (next[2] == 0) {
                    if (token == generation && !ready && gattOpen && !retryTransientBle(8)) fail();
                } else {
                    if (token != generation) continue;
                    if (!closed && !ready && !gattOpen) { bleRetrying = true; startConnection(); }
                    if (!gattOpen) bleRetryWait = false;
                    updateScreenHold();
                }
            }
            now = to;
        }
    }

    public static void main(String[] args) {
        // The predicate itself.
        check(!ScreenHold.linking(false, false, false, false, false), "idle panel releases the screen");
        check(ScreenHold.linking(false, false, false, true, false), "open GATT holds the screen");
        check(ScreenHold.linking(false, false, false, false, true), "retry wait holds the screen");
        check(ScreenHold.linking(false, false, true, false, false), "LAN handshake holds the screen");
        check(!ScreenHold.linking(true, true, true, true, true), "a closed panel never holds the screen");

        // Waiting for the subscription: on as soon as connectGatt returns, still on at 14999 ms, on once subscribed.
        Panel p = new Panel();
        p.startConnection();
        check(p.flags == KEEP_SCREEN_ON, "screen on right after connectGatt");
        p.advance(14999);
        check(p.gattOpen && p.flags == KEEP_SCREEN_ON, "screen still on while waiting for the subscription at 14999 ms");
        p.subscribed();
        check(p.flags == KEEP_SCREEN_ON, "screen on once subscribed");
        p.disconnectDevice(); p.state("idle");
        check(p.flags == 0, "screen released after disconnect");

        // Transient timeout at 15 s: the 800 ms retry wait keeps the screen on, then the second attempt does.
        p = new Panel();
        p.startConnection();
        p.advance(15000);
        check(!p.gattOpen && p.bleRetryWait && p.flags == KEEP_SCREEN_ON, "screen on during the retry wait");
        p.advance(15799);
        check(p.flags == KEEP_SCREEN_ON, "screen still on just before the retry");
        p.advance(15800);
        check(p.gattOpen && !p.bleRetryWait && p.flags == KEEP_SCREEN_ON, "screen on for the second attempt");
        // The first "connecting" runs before connectGatt, when nothing held the screen yet (the user just tapped);
        // every state change after that, including the retry's, keeps the screen on.
        check(p.log.get(0).equals("connecting@0:0"), "first attempt starts from an idle screen");
        for (String entry : p.log.subList(1, p.log.size())) check(entry.endsWith(":" + KEEP_SCREEN_ON), "no state change released the screen mid-link: " + entry);
        p.advance(30799);
        check(p.flags == KEEP_SCREEN_ON, "second attempt still holds at 14999 ms");
        p.subscribed();
        check(p.flags == KEEP_SCREEN_ON, "subscribed after the retry");

        // Second timeout: no more retries, the link fails and the screen is released.
        p = new Panel();
        p.startConnection();
        p.advance(15800);
        p.advance(30800);
        check(!p.gattOpen && !p.bleRetryWait && p.flags == 0, "screen released after the final timeout");
        check(p.log.get(p.log.size() - 1).startsWith("idle@30800"), "the final timeout reports idle");

        // connectGatt returns null on the retry: failure releases the screen.
        p = new Panel();
        p.startConnection();
        p.advance(15000);
        p.gattFails = true;
        p.advance(15800);
        check(!p.gattOpen && !p.bleRetryWait && p.flags == 0, "screen released when the retry cannot open a GATT");

        // Disconnecting during the retry wait voids the retry and releases the screen.
        p = new Panel();
        p.startConnection();
        p.advance(15000);
        p.disconnectDevice(); p.state("idle");
        check(p.flags == 0, "screen released when the user disconnects during the retry wait");
        p.advance(20000);
        check(!p.gattOpen && p.flags == 0, "the voided retry does not reconnect or hold the screen");

        // A closed panel's retry wait does not hold the screen either.
        p = new Panel();
        p.startConnection();
        p.advance(15000);
        p.closed = true; p.updateScreenHold();
        check(p.flags == 0, "closing the tab during the retry wait releases the screen");
        p.advance(20000);
        check(p.flags == 0 && !p.bleRetryWait, "the closed panel's retry clears its wait");

        System.out.println("PASS: the screen stays on from connectGatt to the subscription, across the BLE retry, and off on failure or disconnect.");
    }
}
