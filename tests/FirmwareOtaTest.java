package dev.qianmo.canview;
import javax.net.ssl.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;

/** Phone Wi-Fi OTA against a local TLS peer that follows firmware_ota.c. */
public class FirmwareOtaTest {
 static void check(boolean b,String what){if(!b)throw new AssertionError(what);}
 static byte[] ascii(String s){return s.getBytes(StandardCharsets.US_ASCII);}

 static byte[] image(int size,String version,int buildSeed)throws Exception{
  byte[] b=new byte[size];new Random(buildSeed).nextBytes(b);
  b[0]=(byte)0xE9;b[12]=0x17;b[13]=0;b[23]=1;
  b[32]=0x32;b[33]=0x54;b[34]=(byte)0xCD;b[35]=(byte)0xAB;
  Arrays.fill(b,48,80,(byte)0);byte[] v=ascii(version);System.arraycopy(v,0,b,48,v.length);
  Arrays.fill(b,80,112,(byte)0);byte[] p=ascii("can_scope_v2mini");System.arraycopy(p,0,b,80,p.length);
  byte[] digest=MessageDigest.getInstance("SHA-256").digest(Arrays.copyOf(b,size-32));
  System.arraycopy(digest,0,b,size-32,32);return b;
 }

 /** What the peer does after GOOD: the receipt it sends before restarting. */
 enum Receipt{FULL,PARTIAL,NONE,FAIL}

 static final class Peer implements AutoCloseable{
  final SSLServerSocket server;final Thread thread;final List<Throwable> errors=new CopyOnWriteArrayList<>();
  volatile byte[] running;final byte[] installed;volatile int sessions;volatile boolean received;
  Peer(SSLContext ctx,byte[] running,byte[] target,Receipt receipt,String prefixReply,boolean switches)throws IOException{
   this.running=running;this.installed=target;
   server=(SSLServerSocket)ctx.getServerSocketFactory().createServerSocket(0);server.setSoTimeout(200);
   thread=new Thread(()->{
    while(!server.isClosed()){
     try(SSLSocket sock=(SSLSocket)server.accept()){
      sessions++;sock.setSoTimeout(5000);
      DataInputStream in=new DataInputStream(sock.getInputStream());OutputStream out=sock.getOutputStream();
      byte[] auth=new byte[36];in.readFully(auth);
      check(Arrays.equals(Arrays.copyOf(auth,4),ascii("OTA1")),"greeting");
      check(Arrays.equals(Arrays.copyOfRange(auth,4,36),new byte[32]),"no token");
      out.write(ascii("OTA1"));out.write(this.running);out.flush();
      byte[] header=new byte[36];
      try{in.readFully(header);}catch(EOFException probe){continue;}
      int length=(header[0]&0xff)|(header[1]&0xff)<<8|(header[2]&0xff)<<16|(header[3]&0xff)<<24;
      byte[] body=new byte[length];in.readFully(body,0,288);
      if(!prefixReply.equals("SEND")){out.write(ascii(prefixReply));out.flush();continue;}
      out.write(ascii("SEND"));out.flush();
      in.readFully(body,288,length-288);
      check(Arrays.equals(MessageDigest.getInstance("SHA-256").digest(body),Arrays.copyOfRange(header,4,36)),"transfer hash");
      check(Arrays.equals(body,target),"image bytes");
      out.write(ascii("GOOD"));out.flush();
      byte[] boot=new byte[4];in.readFully(boot);check(Arrays.equals(boot,ascii("BOOT")),"BOOT");received=true;
      if(switches)this.running=Arrays.copyOfRange(target,176,208);
      if(receipt==Receipt.FULL)out.write(ascii("BOOT"));
      else if(receipt==Receipt.PARTIAL)out.write(ascii("BO"));
      else if(receipt==Receipt.FAIL)out.write(ascii("FAIL"));
      out.flush();
      // esp_restart(): the connection drops without close_notify.
      sock.getInputStream();
     }catch(java.net.SocketTimeoutException idle){
     }catch(IOException closed){
      if(!server.isClosed()&&!(closed instanceof SSLException))errors.add(closed);
     }catch(Throwable e){errors.add(e);}
    }
   },"ota-peer");thread.start();
  }
  int port(){return server.getLocalPort();}
  public void close()throws Exception{server.close();thread.join(5000);if(!errors.isEmpty())throw new AssertionError(errors.toString());}
 }

 static FirmwareOta.Result run(SSLContext ctx,byte[] running,byte[] target,Receipt receipt,String prefixReply,boolean switches,List<String> phases,long verifyMillis)throws Exception{
  try(Peer peer=new Peer(ctx,running,target,receipt,prefixReply,switches)){
   FirmwareOta ota=new FirmwareOta(ip->new java.net.Socket(),peer.port(),verifyMillis,50,5000);
   return ota.install("127.0.0.1",FirmwareOta.validate(target),(phase,message,percent)->{if(phases.isEmpty()||!phases.get(phases.size()-1).equals(phase))phases.add(phase);});
  }
 }

 public static void main(String[] args)throws Exception{
  byte[] good=image(20000,"2.0.19",7);
  FirmwareOta.Image meta=FirmwareOta.validate(good);
  check(meta.version.equals("2.0.19"),"version");
  check(meta.build.equals(FirmwareOta.hex(Arrays.copyOfRange(good,176,208))),"build");
  for(byte[] bad:new byte[][]{new byte[100],new byte[FirmwareOta.SLOT_SIZE+1]})
   try{FirmwareOta.validate(bad);throw new AssertionError("length");}catch(IllegalArgumentException expected){check(expected.getMessage().contains("长度"),"length message");}
  byte[] wrongChip=good.clone();wrongChip[12]=0x09;
  try{FirmwareOta.validate(wrongChip);throw new AssertionError("chip");}catch(IllegalArgumentException expected){check(expected.getMessage().contains("v2mini"),"chip message");}
  byte[] wrongProject=image(20000,"x",7);wrongProject[80]='X';
  try{FirmwareOta.validate(wrongProject);throw new AssertionError("project");}catch(IllegalArgumentException expected){check(expected.getMessage().contains("v2mini"),"project message");}
  byte[] corrupt=good.clone();corrupt[5000]^=1;
  try{FirmwareOta.validate(corrupt);throw new AssertionError("hash");}catch(IllegalArgumentException expected){check(expected.getMessage().contains("SHA-256"),"hash message");}
  check(FirmwareOta.readLimited(new ByteArrayInputStream(new byte[FirmwareOta.SLOT_SIZE+5000])).length==FirmwareOta.SLOT_SIZE+1,"bounded read");

  KeyStore keys=KeyStore.getInstance("PKCS12");try(InputStream in=new FileInputStream(args[0])){keys.load(in,"testpass".toCharArray());}
  KeyManagerFactory km=KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());km.init(keys,"testpass".toCharArray());
  SSLContext ctx=SSLContext.getInstance("TLS");ctx.init(km.getKeyManagers(),null,null);
  byte[] old=new byte[32];Arrays.fill(old,(byte)0x11);

  List<String> phases=new ArrayList<>();
  FirmwareOta.Result r=run(ctx,old,good,Receipt.FULL,"SEND",true,phases,5000);
  check(r.outcome.equals("verified")&&r.ok()&&r.commitAcknowledged,"full receipt: "+r.outcome+" "+r.message);
  check(phases.equals(Arrays.asList("connect","upload","validate","commit","verify")),"phases "+phases);
  check(r.oldBuild.equals(FirmwareOta.hex(old))&&r.observedBuild.equals(meta.build),"builds");

  // Review finding: the device switched but its BOOT receipt was cut short.
  r=run(ctx,old,good,Receipt.PARTIAL,"SEND",true,new ArrayList<>(),5000);
  check(r.outcome.equals("verified")&&r.ok()&&r.commitAttempted&&!r.commitAcknowledged,"partial receipt: "+r.outcome+" "+r.message);
  r=run(ctx,old,good,Receipt.NONE,"SEND",true,new ArrayList<>(),5000);
  check(r.outcome.equals("verified")&&!r.commitAcknowledged,"no receipt: "+r.outcome);

  // The receipt is lost and the old build keeps running: never claim success.
  r=run(ctx,old,good,Receipt.NONE,"SEND",false,new ArrayList<>(),600);
  check(r.outcome.equals("unverified_old_build")&&!r.ok(),"old build: "+r.outcome);
  r=run(ctx,old,good,Receipt.FAIL,"SEND",false,new ArrayList<>(),5000);
  check(r.outcome.equals("unverified_old_build")&&r.message.contains("拒绝切换"),"refused switch: "+r.outcome+" "+r.message);

  r=run(ctx,Arrays.copyOfRange(good,176,208),good,Receipt.FULL,"SEND",true,new ArrayList<>(),5000);
  check(r.outcome.equals("already_current")&&r.ok()&&!r.commitAttempted,"already current");

  // Read-only probe used after the picker: returns the running build, writes nothing.
  try(Peer peer=new Peer(ctx,old,good,Receipt.FULL,"SEND",true)){
   byte[] build=new FirmwareOta(ip->new java.net.Socket(),peer.port(),500,50,5000).probe("127.0.0.1");
   check(Arrays.equals(build,old)&&!peer.received,"probe");
  }
  r=run(ctx,old,good,Receipt.FULL,"FAIL",true,new ArrayList<>(),5000);
  check(r.outcome.equals("rejected")&&!r.commitAttempted&&r.message.contains("未提交启动切换"),"rejected: "+r.outcome+" "+r.message);

  // Nobody listening: fails before commit with the boot partition untouched.
  java.net.ServerSocket closed=new java.net.ServerSocket(0);int deadPort=closed.getLocalPort();closed.close();
  r=new FirmwareOta(ip->new java.net.Socket(),deadPort,500,50,5000).install("127.0.0.1",meta,(p,m,v)->{});
  check(r.outcome.equals("failed_before_commit")&&!r.commitAttempted,"unreachable: "+r.outcome);

  // Cancel during verification after the commit: the result stays unknown.
  try(Peer peer=new Peer(ctx,old,good,Receipt.NONE,"SEND",false)){
   FirmwareOta ota=new FirmwareOta(ip->new java.net.Socket(),peer.port(),30000,50,5000);
   CountDownLatch verifying=new CountDownLatch(1);
   FirmwareOta.Result[] out=new FirmwareOta.Result[1];
   Thread t=new Thread(()->out[0]=ota.install("127.0.0.1",meta,(p,m,v)->{if(p.equals("verify"))verifying.countDown();}));t.start();
   check(verifying.await(10,TimeUnit.SECONDS),"reached verify");ota.cancel();t.join(5000);
   check(!t.isAlive()&&out[0].outcome.equals("unknown_after_commit")&&out[0].commitAttempted,"cancel after commit");
  }
  System.out.println("FirmwareOtaTest OK");
 }
}
