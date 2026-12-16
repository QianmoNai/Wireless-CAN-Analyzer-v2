package dev.qianmo.canview;
public class ThemeColorsTest {
 static void check(boolean ok,String what){if(!ok)throw new AssertionError(what);}
 public static void main(String[] args){
  check(ThemeColors.normalizeAccent("#af52de").equals("#AF52DE"),"accent upper-cased");
  check(ThemeColors.normalizeAccent("red").equals(ThemeColors.DEFAULT_ACCENT),"bad accent falls back");
  check(ThemeColors.normalizeAccent(null).equals(ThemeColors.DEFAULT_ACCENT),"null accent falls back");
  check(ThemeColors.normalizeAppearance("{\"radius\":\"round\",\"darkSurface\":\"gray\",\"x\":\"y\"}").equals("{\"darkSurface\":\"gray\",\"radius\":\"round\",\"contrast\":\"standard\",\"glass\":\"strong\",\"fontSize\":\"standard\",\"density\":\"standard\",\"motion\":\"standard\"}"),"appearance keeps known values");
  check(ThemeColors.normalizeAppearance("{\"radius\":\"</script>\"}").equals("{\"darkSurface\":\"black\",\"radius\":\"standard\",\"contrast\":\"standard\",\"glass\":\"strong\",\"fontSize\":\"standard\",\"density\":\"standard\",\"motion\":\"standard\"}"),"unknown values dropped");
  check(ThemeColors.normalizeAppearance(null).contains("\"darkSurface\":\"black\""),"null appearance defaults");
  // Same results as accentTokens() in monitor.js.
  check(ThemeColors.ink("#65E6CB",0xFFFFFF,4.5)==0x398172,"cyan light ink");
  int purple=ThemeColors.ink("#AF52DE",0x1C1C1E,4.5);check(ThemeColors.contrast(purple,0x1C1C1E)>=4.5&&ThemeColors.contrast(ThemeColors.mix(0xAF52DE,0xFFFFFF,0.04),0x1C1C1E)<4.5,"purple dark ink: lightest step reaching AA");
  check(ThemeColors.contrast(ThemeColors.ink("#FF9500",0xFFFFFF,4.5),0xFFFFFF)>=4.5,"orange ink reaches AA");
  String fresh=ThemeColors.normalizeAppearance("{\"glass\":\"strong\",\"fontSize\":\"large\",\"density\":\"compact\",\"motion\":\"reduced\",\"darkSurface\":\"gray\"}");
  check(fresh.equals("{\"darkSurface\":\"gray\",\"radius\":\"standard\",\"contrast\":\"standard\",\"glass\":\"strong\",\"fontSize\":\"large\",\"density\":\"compact\",\"motion\":\"reduced\"}"),"glass, text size, density and motion kept");
  check(ThemeColors.normalizeAppearance("{\"glass\":\"blur\",\"fontSize\":\"huge\"}").contains("\"glass\":\"strong\",\"fontSize\":\"standard\""),"unknown glass and text size fall back");
  check(ThemeColors.normalizeAppearance("{\"glass\":\"off\"}").contains("\"glass\":\"off\""),"glass can still be turned off");
  String gray=ThemeColors.normalizeAppearance("{\"darkSurface\":\"gray\"}"),tinted=ThemeColors.normalizeAppearance("{\"darkSurface\":\"tinted\"}");
  check(ThemeColors.darkBackground(gray,"#65E6CB")==0x1C1C1E,"gray background");
  check(ThemeColors.darkBackground(tinted,"#65E6CB")==0x050C0A,"tinted background matches CSS");
  check(ThemeColors.darkBackground(ThemeColors.normalizeAppearance("{}"),"#65E6CB")==0,"black background");
  // Native top bar under glass continues the page's accent wash (interface.css --glass-wash).
  String strong=ThemeColors.normalizeAppearance(null),light=ThemeColors.normalizeAppearance("{\"glass\":\"light\"}");
  check(ThemeColors.glassWash(strong)==0.46&&ThemeColors.glassWash(light)==0.30,"wash per glass level");
  check(ThemeColors.glassWash(ThemeColors.normalizeAppearance("{\"contrast\":\"high\"}"))==0.22,"high contrast: weaker wash");
  check(ThemeColors.glassBar(ThemeColors.normalizeAppearance("{\"glass\":\"off\"}"),"#65E6CB",0xF2F2F7).length==0,"glass off: flat bar");
  int[] bar=ThemeColors.glassBar(strong,"#65E6CB",0xF2F2F7);
  // Top row of the page measured in Chromium (light, strong, default accent): left (189,237,230), middle surface.
  int left=bar[0];check(Math.abs(((left>>16)&255)-189)<=2&&Math.abs(((left>>8)&255)-237)<=2&&Math.abs((left&255)-230)<=2,"left stop matches the page");
  check(bar.length==5&&bar[2]==0xF2F2F7&&bar[3]==0xF2F2F7,"middle of the bar is the plain surface");
  System.out.println("PASS: accent/appearance normalisation, AA ink matching the WebView, dark surface variants, glass top bar.");
 }
}
