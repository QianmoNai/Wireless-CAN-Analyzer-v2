package dev.qianmo.canview;
public class PickerGraceTest {
 static void check(boolean b){if(!b)throw new AssertionError();}
 public static void main(String[] args){
  PickerGrace g=new PickerGrace();
  // Leaving without a picker: no export grace.
  int plain=g.leave();check(!g.open()&&!g.holds(plain)&&g.away(plain));g.returned();check(!g.away(plain));
  // Timeout: the picker stays in front past the grace period.
  g.opened();int t=g.leave();check(g.holds(t));
  // Normal return: picking a file (or cancelling) voids the timer.
  g.closed();g.returned();check(!g.holds(t)&&!g.away(t));
  // Second export: open at 0 s, cancel and return at 5 s, export again at 115 s.
  // The first timer fires at 120 s and must not end the second export.
  g.opened();int first=g.leave();g.closed();g.returned();
  g.opened();int second=g.leave();
  check(!g.holds(first));check(g.holds(second));
  // Coming back with the picker still open (e.g. via recents) also voids it.
  g.returned();check(!g.holds(second));
  int third=g.leave();check(third!=second&&g.holds(third));
  g.closed();g.returned();check(!g.holds(third));
  // Wi-Fi setup, then export: leave during setup at 0 s (65 s timer), setup
  // ends and the app returns at 5 s, export on the same link at 60 s.
  // The setup timer firing at 65 s must not end the export.
  int setup=g.leave();check(g.away(setup));g.returned();
  g.opened();int export=g.leave();
  check(!g.away(setup));check(g.holds(export));
  g.closed();g.returned();
  // Leaving twice during setup: only the newest absence may disconnect.
  int a=g.leave();g.returned();int b=g.leave();check(!g.away(a)&&g.away(b));
  System.out.println("PASS: delayed disconnects only fire for the absence (and picker) that scheduled them.");
 }
}
