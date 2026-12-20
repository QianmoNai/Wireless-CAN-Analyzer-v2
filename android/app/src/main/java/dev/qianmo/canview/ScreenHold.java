package dev.qianmo.canview;

/** When one device panel keeps the screen on, so a screen timeout cannot end a link that is still being made. */
final class ScreenHold {
    private ScreenHold() {}
    /**
     * From the start of a link to its end: linked, a LAN handshake, an open BLE GATT
     * (connecting, discovering or waiting for the subscription), or the short wait
     * before retrying a transient BLE timeout, when no GATT is open.
     */
    static boolean linking(boolean closed, boolean ready, boolean lanConnecting, boolean gattOpen, boolean bleRetryWait) {
        return !closed && (ready || lanConnecting || gattOpen || bleRetryWait);
    }
}
