package dev.qianmo.canview;

/** UI-thread-only ownership of a WebView confirmation. */
final class WebConfirm<T> {
    private T pending;
    static boolean allowed(String expected, String url, String currentUrl, boolean active) {
        return active && expected.equals(url) && expected.equals(currentUrl);
    }
    void begin(T result) { pending = result; }
    T pending() { return pending; }
    boolean take(T result) {
        if (result == null || pending != result) return false;
        pending = null;
        return true;
    }
}
