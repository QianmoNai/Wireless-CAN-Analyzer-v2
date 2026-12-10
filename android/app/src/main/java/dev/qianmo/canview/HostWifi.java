package dev.qianmo.canview;
import java.nio.charset.StandardCharsets;
import java.util.*;
/**
 * Pure helpers for listing the phone's own Wi-Fi scan results. The device no
 * longer scans; the phone lists networks and only the chosen SSID/password
 * are sent to the device through the existing APPLY sequence.
 */
final class HostWifi {
 static final int MAX_ROWS=64;
 static final class Row {
  final String ssid;final int rssi;final boolean secure;final int channel;
  Row(String ssid,int rssi,boolean secure,int channel){this.ssid=ssid;this.rssi=rssi;this.secure=secure;this.channel=channel;}
 }
 private HostWifi(){}
 /** 2.4 / 5 GHz channel, or 0 for 6 GHz and unknown values (devices join 2.4 / 5 GHz only). */
 static int channelFromMhz(int mhz){
  if(mhz==2484)return 14;
  if(mhz>=2412&&mhz<=2472&&(mhz-2407)%5==0)return (mhz-2407)/5;
  if(mhz>=5160&&mhz<=5885&&mhz%5==0)return (mhz-5000)/5;
  return 0;
 }
 /** ScanResult.capabilities, e.g. "[WPA2-PSK-CCMP][ESS]". OWE needs no password. */
 static boolean secure(String capabilities){
  if(capabilities==null)return true;
  String c=capabilities.toUpperCase(Locale.ROOT);
  return c.contains("WEP")||c.contains("PSK")||c.contains("SAE")||c.contains("EAP");
 }
 static boolean validSsid(String ssid){
  if(ssid==null||ssid.isEmpty()||ssid.indexOf('\0')>=0)return false;
  return ssid.getBytes(StandardCharsets.UTF_8).length<=32;
 }
 /** Strongest entry per SSID, strongest first; hidden and over-long SSIDs are dropped. */
 static List<Row> merge(Collection<Row> rows){
  Map<String,Row> best=new HashMap<>();
  for(Row row:rows){
   if(row==null||!validSsid(row.ssid)||row.channel<=0)continue;
   Row current=best.get(row.ssid);
   if(current==null||row.rssi>current.rssi)best.put(row.ssid,row);
  }
  List<Row> out=new ArrayList<>(best.values());
  out.sort((a,b)->a.rssi!=b.rssi?Integer.compare(b.rssi,a.rssi):a.ssid.compareTo(b.ssid));
  return out.size()>MAX_ROWS?new ArrayList<>(out.subList(0,MAX_ROWS)):out;
 }
}
