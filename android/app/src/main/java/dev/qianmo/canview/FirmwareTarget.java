package dev.qianmo.canview;

/**
 * The single phone OTA reservation. It pins the panel and the device IP from
 * the moment the file picker opens until the result is shown, because the
 * picker can stop the Activity and close the data session in between.
 * While held, the owner cannot connect or switch modes, no panel can connect
 * to the pinned IP (the C5 serves one TLS client, and the post-reboot check
 * must reach it), and configuration import cannot replace the panels.
 */
final class FirmwareTarget<P> {
 enum Phase{PICKING,CHECKING,CONFIRMING,RUNNING}
 private P owner;private String ip="";private Phase phase;private int operation;

 /** Returns a non-zero operation id, or 0 when another upgrade holds the reservation. */
 synchronized int reserve(P panel,String targetIp){
  if(owner!=null||panel==null||targetIp==null||targetIp.isEmpty())return 0;
  String canonical=canonical(targetIp);if(canonical==null)return 0;
  owner=panel;ip=canonical;phase=Phase.PICKING;
  if(++operation==0)operation=1;
  return operation;
 }
 synchronized boolean current(int op){return owner!=null&&op!=0&&op==operation;}
 synchronized boolean current(int op,Phase expected){return current(op)&&phase==expected;}
 synchronized boolean advance(int op,Phase from,Phase to){if(!current(op,from))return false;phase=to;return true;}
 synchronized boolean release(int op){if(!current(op))return false;owner=null;ip="";phase=null;return true;}
 synchronized boolean busy(){return owner!=null;}
 synchronized P owner(){return owner;}
 synchronized String ip(){return ip;}
 synchronized Phase phase(){return phase;}
 synchronized boolean owns(P panel){return owner!=null&&owner==panel;}
 /** A connection from this panel to this IP would disturb the upgrade. */
 synchronized boolean blocks(P panel,String targetIp){
  if(owner==null)return false;if(owner==panel)return true;
  String canonical=canonical(targetIp);
  // An address that cannot be parsed cannot be connected either; hold it anyway.
  return canonical==null||ip.equals(canonical);
 }
 private static String canonical(String ip){try{return LanTransport.canonicalIp(ip);}catch(RuntimeException e){return null;}}
}
