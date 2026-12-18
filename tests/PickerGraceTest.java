package dev.qianmo.canview;
public class PickerGraceTest {
 static void check(boolean b){if(!b)throw new AssertionError();}
 public static void main(String[] args){
  PickerGrace g=new PickerGrace();
  // Leaving without a picker: no grace, links close at once.
  check(g.leave()==-1);check(!g.open());
  // Timeout: the picker stays in front past the grace period.
  g.opened();int t=g.leave();check(t>=0&&g.holds(t));
  // Normal return: picking a file (or cancelling) voids the timer.
  g.closed();g.returned();check(!g.holds(t));
  // Second export: open at 0 s, cancel and return at 5 s, export again at 115 s.
  // The first timer fires at 120 s and must not end the second export.
  g.opened();int first=g.leave();g.closed();g.returned();
  g.opened();int second=g.leave();
  check(!g.holds(first));check(g.holds(second));
  // Coming back with the picker still open (e.g. via recents) also voids it.
  g.returned();check(!g.holds(second));
  int third=g.leave();check(third!=second&&g.holds(third));
  g.closed();check(!g.holds(third));
  System.out.println("PASS: picker grace tickets survive only for the export that issued them.");
 }
}
