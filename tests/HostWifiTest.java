package dev.qianmo.canview;
import java.util.*;

public class HostWifiTest {
 static void check(boolean value){if(!value)throw new AssertionError();}
 public static void main(String[] args){
  check(HostWifi.channelFromMhz(2412)==1&&HostWifi.channelFromMhz(2437)==6&&HostWifi.channelFromMhz(2472)==13&&HostWifi.channelFromMhz(2484)==14);
  check(HostWifi.channelFromMhz(5180)==36&&HostWifi.channelFromMhz(5825)==165);
  check(HostWifi.channelFromMhz(5955)==0&&HostWifi.channelFromMhz(2413)==0&&HostWifi.channelFromMhz(0)==0);
  check(HostWifi.secure("[WPA2-PSK-CCMP][RSN-PSK-CCMP][ESS]")&&HostWifi.secure("[RSN-SAE-CCMP][ESS]")&&HostWifi.secure("[WEP][ESS]")&&HostWifi.secure("[WPA2-EAP-CCMP][ESS]"));
  check(!HostWifi.secure("[ESS]")&&!HostWifi.secure("[RSN-OWE-CCMP][ESS]")&&HostWifi.secure(null));
  check(HostWifi.validSsid("中文网络")&&!HostWifi.validSsid("")&&!HostWifi.validSsid(null)&&!HostWifi.validSsid("a\0b"));
  check(HostWifi.validSsid("一二三四五六七八九十") && !HostWifi.validSsid("一二三四五六七八九十壹"));
  List<HostWifi.Row> rows=Arrays.asList(
   new HostWifi.Row("Lab",-70,true,6),new HostWifi.Row("Lab",-45,true,36),new HostWifi.Row("",-30,true,1),
   new HostWifi.Row("Open",-60,false,11),new HostWifi.Row("SixGHz",-20,true,0),new HostWifi.Row("Alpha",-60,true,1));
  List<HostWifi.Row> merged=HostWifi.merge(rows);
  check(merged.size()==3);
  check(merged.get(0).ssid.equals("Lab")&&merged.get(0).rssi==-45&&merged.get(0).channel==36);
  check(merged.get(1).ssid.equals("Alpha")&&merged.get(2).ssid.equals("Open")&&!merged.get(2).secure);
  List<HostWifi.Row> many=new ArrayList<>();for(int i=0;i<100;i++)many.add(new HostWifi.Row("N"+i,-i,true,1));
  check(HostWifi.merge(many).size()==HostWifi.MAX_ROWS);
  System.out.println("Host Wi-Fi: channels, security, SSID limits, strongest-per-SSID merge and row cap PASS");
 }
}
