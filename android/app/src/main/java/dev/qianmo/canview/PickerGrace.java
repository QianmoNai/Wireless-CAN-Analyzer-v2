package dev.qianmo.canview;

/** Tracks each time the app goes to the background, for delayed disconnects.
 * Every leave and every return starts a new visit; a delayed disconnect keeps
 * the visit number it was scheduled with and only fires while that same
 * absence is still going on. The export file picker gets its own grace: it
 * holds only while that picker is still open. Coming back, closing the picker
 * or leaving again voids every older timer, so a disconnect scheduled for an
 * earlier absence (an export, or Wi-Fi setup) can never end a later one early. */
final class PickerGrace {
    private boolean open;
    private int visit;
    void opened() { open = true; visit++; }
    void closed() { open = false; visit++; }
    boolean open() { return open; }
    /** On leaving the app: the visit number delayed work must still match. */
    int leave() { return ++visit; }
    void returned() { visit++; }
    /** True while the app is still away in the absence that issued this visit number. */
    boolean away(int visit) { return visit > 0 && visit == this.visit; }
    /** True while the app is still away for the same open picker that issued this visit number. */
    boolean holds(int visit) { return open && away(visit); }
}
