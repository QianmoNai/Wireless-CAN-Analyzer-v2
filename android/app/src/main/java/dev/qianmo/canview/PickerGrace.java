package dev.qianmo.canview;

/** Grace period while the app's own export file picker covers it.
 * Each time the app leaves for the picker it takes a new ticket; coming back,
 * closing the picker or leaving again voids the old ticket, so a delayed
 * disconnect from an earlier export can never end a later one early. */
final class PickerGrace {
    private boolean open;
    private int ticket;
    void opened() { open = true; ticket++; }
    void closed() { open = false; ticket++; }
    boolean open() { return open; }
    /** On leaving the app: the ticket a delayed disconnect must still hold, or -1 when no picker is open. */
    int leave() { return open ? ++ticket : -1; }
    void returned() { ticket++; }
    /** True while the app is still away for the same picker that issued this ticket. */
    boolean holds(int ticket) { return open && ticket >= 0 && ticket == this.ticket; }
}
