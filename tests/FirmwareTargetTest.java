package dev.qianmo.canview;
import java.lang.reflect.*;
import java.util.*;

/** Phone OTA reservation across picker, check, confirm and transfer; request-code isolation. */
public class FirmwareTargetTest {
 static void check(boolean b,String what){if(!b)throw new AssertionError(what);}
 public static void main(String[] args)throws Exception{
  // Every result code is unique, so AppUpdater can never consume the firmware pick.
  Map<Integer,String> seen=new HashMap<>();
  for(Field f:RequestCodes.class.getDeclaredFields()){
   if(f.getType()!=int.class||!Modifier.isStatic(f.getModifiers()))continue;
   f.setAccessible(true);int code=f.getInt(null);String previous=seen.put(code,f.getName());
   check(previous==null,"request code "+code+" shared by "+previous+" and "+f.getName());
   check(code>=0&&code<=0xffff,"request code range "+f.getName());
  }
  check(seen.size()>=10,"all request codes listed");
  check(RequestCodes.FIRMWARE_PICK!=RequestCodes.PICK_APK&&RequestCodes.FIRMWARE_PICK!=RequestCodes.UNKNOWN_SOURCES,"firmware pick is not an updater code");

  FirmwareTarget<String> target=new FirmwareTarget<>();
  // Pick, cancel, pick again: the reservation is released and re-taken.
  int first=target.reserve("panel1","192.168.1.20");
  check(first!=0&&target.busy()&&target.owns("panel1")&&target.phase()==FirmwareTarget.Phase.PICKING,"first reserve");
  check(target.reserve("panel2","192.168.1.30")==0,"one upgrade at a time");
  check(target.release(first)&&!target.busy(),"cancelled pick releases");
  check(!target.release(first),"release is once");
  int second=target.reserve("panel1","192.168.1.20");
  check(second!=0&&second!=first,"reselect gets a fresh operation");
  check(!target.current(first)&&!target.advance(first,FirmwareTarget.Phase.PICKING,FirmwareTarget.Phase.CHECKING),"stale picker result is ignored");
  // Selected file: PICKING -> CHECKING -> CONFIRMING -> RUNNING, each once.
  check(target.advance(second,FirmwareTarget.Phase.PICKING,FirmwareTarget.Phase.CHECKING),"checking");
  check(!target.advance(second,FirmwareTarget.Phase.PICKING,FirmwareTarget.Phase.CHECKING),"duplicate result ignored");
  check(target.advance(second,FirmwareTarget.Phase.CHECKING,FirmwareTarget.Phase.CONFIRMING),"confirming");
  check(target.advance(second,FirmwareTarget.Phase.CONFIRMING,FirmwareTarget.Phase.RUNNING),"running");
  check(target.ip().equals("192.168.1.20"),"pinned ip survives the session closing");
  // The pinned address is held for every panel; other analyzers stay usable.
  check(target.blocks("panel2","192.168.1.20"),"other panel cannot take the upgrading analyzer");
  check(!target.blocks("panel2","192.168.1.21"),"other analyzers stay available");
  check(target.blocks("panel1","192.168.1.21"),"owner cannot reconnect anywhere during the upgrade");
  check(target.busy(),"config import is blocked while running");
  check(target.release(second)&&!target.busy()&&!target.blocks("panel2","192.168.1.20"),"released after the result");
  // Different spellings of one IPv4 endpoint are the same analyzer.
  check(LanTransport.canonicalIp("192.168.01.122").equals("192.168.1.122")&&LanTransport.canonicalIp("010.000.001.007").equals("10.0.1.7"),"canonical ip");
  int spelled=target.reserve("panel1","192.168.001.122");
  check(spelled!=0&&target.ip().equals("192.168.1.122"),"reservation stores the canonical ip");
  for(String same:new String[]{"192.168.1.122","192.168.01.122","192.168.001.122"})check(target.blocks("panel2",same),"same endpoint blocked: "+same);
  check(!target.blocks("panel2","192.168.1.123")&&!target.blocks("panel2","192.168.11.22"),"different endpoints stay available");
  check(target.blocks("panel2","not-an-ip"),"unparsable address is held");
  check(target.release(spelled),"release spelled");
  check(target.reserve("panel1","192.168.1.256")==0,"invalid ip cannot be reserved");
  check(target.reserve("panel1","")==0&&target.reserve(null,"192.168.1.20")==0,"needs a panel and ip");
  System.out.println("FirmwareTarget: unique request codes, pick/cancel/reselect, stale results, pinned IP and import guard PASS");
 }
}
