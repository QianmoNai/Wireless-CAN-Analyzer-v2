package dev.qianmo.canview;
import javax.net.ssl.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.X509Certificate;
import java.util.Arrays;

/**
 * Wi-Fi OTA for the C5 v2mini, the same wire protocol as the desktop
 * firmware_update.py: OTA1 greeting, length + SHA-256 + prefix, SEND, image,
 * GOOD, BOOT. A missing or partial BOOT receipt is not a failure: the device
 * may already have switched and restarted, so the result is decided by
 * reconnecting and comparing the full ELF build ID.
 */
final class FirmwareOta {
 static final int SLOT_SIZE=0x1f0000,PREFIX_SIZE=288,CHUNK_SIZE=4096,PORT=32323;
 static final String PROJECT="can_scope_v2mini";
 static final String REJECTED="设备拒绝镜像或写入失败，请检查分区和固件文件";
 interface Sockets{Socket open(String ip)throws IOException;}
 interface Progress{void update(String phase,String message,int percent);}

 static final class Image{
  final byte[] bytes;final String version,build;
  private Image(byte[] bytes,String version,String build){this.bytes=bytes;this.version=version;this.build=build;}
  byte[] buildId(){return Arrays.copyOfRange(bytes,176,208);}
 }

 static final class Result{
  final String outcome,message,oldBuild,targetBuild,observedBuild;final boolean commitAttempted,commitAcknowledged;
  Result(String outcome,String message,String oldBuild,String targetBuild,String observedBuild,boolean attempted,boolean acknowledged){
   this.outcome=outcome;this.message=message;this.oldBuild=oldBuild;this.targetBuild=targetBuild;this.observedBuild=observedBuild;this.commitAttempted=attempted;this.commitAcknowledged=acknowledged;
  }
  boolean ok(){return outcome.equals("verified")||outcome.equals("already_current");}
 }

 /** The device refused the image (FAIL / unexpected reply / old approval firmware). */
 static final class Rejected extends IOException{Rejected(String message){super(message);}}

 static Image validate(byte[] image){
  if(image==null||image.length<PREFIX_SIZE+32||image.length>SLOT_SIZE)throw new IllegalArgumentException("镜像长度超出 v2mini 应用分区范围");
  byte[] project=Arrays.copyOf(PROJECT.getBytes(StandardCharsets.US_ASCII),32);
  if((image[0]&0xff)!=0xE9||image[12]!=0x17||image[13]!=0||image[23]!=1||
     image[32]!=0x32||image[33]!=0x54||(image[34]&0xff)!=0xCD||(image[35]&0xff)!=0xAB||
     !Arrays.equals(Arrays.copyOfRange(image,80,112),project))
   throw new IllegalArgumentException("请选择支持 OTA 的 ESP32-C5 v2mini 应用镜像 can_scope_v2mini.bin");
  if(!MessageDigest.isEqual(sha256(image,0,image.length-32),Arrays.copyOfRange(image,image.length-32,image.length)))
   throw new IllegalArgumentException("应用镜像 SHA-256 校验失败");
  int end=48;while(end<80&&image[end]!=0)end++;
  return new Image(image,new String(image,48,end-48,StandardCharsets.UTF_8),hex(Arrays.copyOfRange(image,176,208)));
 }

 /** Read at most one byte past the slot so an oversized file is rejected without loading it all. */
 static byte[] readLimited(InputStream in)throws IOException{
  ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buffer=new byte[8192];int n;
  while(out.size()<=SLOT_SIZE&&(n=in.read(buffer,0,Math.min(buffer.length,SLOT_SIZE+1-out.size())))!=-1)out.write(buffer,0,n);
  return out.toByteArray();
 }

 static String hex(byte[] bytes){StringBuilder s=new StringBuilder();for(byte b:bytes)s.append(String.format("%02x",b&0xff));return s.toString();}
 static byte[] sha256(byte[] data,int offset,int length){
  try{MessageDigest d=MessageDigest.getInstance("SHA-256");d.update(data,offset,length);return d.digest();}
  catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}
 }

 private final Sockets sockets;private final int port;private final long verifyMillis,pollMillis,stallMillis;
 private volatile boolean cancelled;private volatile Socket current;private volatile long lastProgress;
 private boolean commitAttempted,commitAcknowledged,commitRefused;
 private String oldBuild="",targetBuild="",observedBuild="";

 FirmwareOta(Sockets sockets){this(sockets,PORT,60000,1000,15000);}
 FirmwareOta(Sockets sockets,int port,long verifyMillis,long pollMillis,long stallMillis){
  this.sockets=sockets;this.port=port;this.verifyMillis=verifyMillis;this.pollMillis=pollMillis;this.stallMillis=stallMillis;
 }

 /** Abort the transfer or the verification wait. Safe from any thread. */
 void cancel(){
  cancelled=true;Socket socket=current;
  // Conscrypt close can write close_notify; keep it off the UI thread.
  if(socket!=null)new Thread(()->closeQuietly(socket),"CAN-OTA-cancel").start();
 }

 /** Read-only OTA session: returns the running build ID and closes; the device writes nothing. */
 byte[] probe(String ip)throws IOException{
  LanTransport.validateIp(ip);
  try(Socket socket=open(ip)){return greeting(new DataInputStream(socket.getInputStream()));}
 }

 /** Blocking; call off the UI thread. Never throws: every path ends in a Result. */
 Result install(String ip,Image image,Progress progress){
  targetBuild=image.build;
  Thread watchdog=new Thread(()->{
   // Socket writes have no timeout; close a stalled transfer so it fails.
   while(!cancelled&&lastProgress!=0){
    if(System.currentTimeMillis()-lastProgress>stallMillis){closeQuietly(current);lastProgress=System.currentTimeMillis();}
    try{Thread.sleep(250);}catch(InterruptedException e){return;}
   }
  },"CAN-OTA-watchdog");
  try{
   LanTransport.validateIp(ip);
   progress.update("connect","正在建立 OTA 连接…",0);
   lastProgress=System.currentTimeMillis();watchdog.setDaemon(true);watchdog.start();
   try(Socket socket=open(ip)){
    DataInputStream in=new DataInputStream(socket.getInputStream());OutputStream out=socket.getOutputStream();
    byte[] running=greeting(in);oldBuild=observedBuild=hex(running);
    if(Arrays.equals(running,image.buildId()))return finish("already_current","设备已在运行所选固件");
    byte[] bytes=image.bytes;
    progress.update("upload","正在传输固件 0%",0);
    ByteArrayOutputStream header=new ByteArrayOutputStream();
    int length=bytes.length;header.write(new byte[]{(byte)length,(byte)(length>>8),(byte)(length>>16),(byte)(length>>24)});
    header.write(sha256(bytes,0,bytes.length));header.write(bytes,0,PREFIX_SIZE);
    out.write(header.toByteArray());out.flush();tick();
    socket.setSoTimeout(15000);expect(in,"SEND");
    for(int start=PREFIX_SIZE;start<bytes.length;start+=CHUNK_SIZE){
     checkCancelled();int n=Math.min(CHUNK_SIZE,bytes.length-start);out.write(bytes,start,n);out.flush();tick();
     int percent=(int)((start+n)*100L/bytes.length);progress.update("upload","正在传输固件 "+percent+"%",percent);
    }
    progress.update("validate","传输完成，等待设备校验镜像…",100);
    expect(in,"GOOD");
    progress.update("commit","镜像已校验，正在提交启动切换",100);
    checkCancelled();
    // From here the write may reach the device even if the call fails.
    commitAttempted=true;
    try{
     out.write(ascii("BOOT"));out.flush();socket.setSoTimeout(5000);
     byte[] reply=new byte[4];in.readFully(reply);
     if(Arrays.equals(reply,ascii("BOOT")))commitAcknowledged=true;
     else if(Arrays.equals(reply,ascii("FAIL")))commitRefused=true;
    }catch(IOException incomplete){
     // The device restarts right after its receipt; a short or lost
     // receipt does not mean the switch failed. Verify below.
    }
   }
   lastProgress=0;
   return verify(ip,image,progress);
  }catch(Exception e){
   lastProgress=0;
   if(cancelled)return cancelledResult();
   String detail=e.getMessage()==null||e.getMessage().trim().isEmpty()?LanTransport.failureMessage(e):e.getMessage();
   if(commitAttempted)return finish("unknown_after_commit","启动切换结果未知，请重新扫描并核对固件构建："+detail);
   return finish(e instanceof Rejected||e instanceof IllegalArgumentException?"rejected":"failed_before_commit","本次未提交启动切换："+detail);
  }finally{lastProgress=0;watchdog.interrupt();}
 }

 private Result verify(String ip,Image image,Progress progress){
  observedBuild="";
  progress.update("verify",commitAcknowledged?"已确认启动切换，正在核对设备构建":commitRefused?"设备拒绝切换启动分区，正在核对设备构建":"已尝试启动切换但未收到完整确认，正在核对设备构建",100);
  long deadline=System.currentTimeMillis()+verifyMillis;
  while(System.currentTimeMillis()<deadline){
   try{Thread.sleep(pollMillis);}catch(InterruptedException e){cancelled=true;}
   if(cancelled)return cancelledResult();
   // Only the saved address: no discovery and no BOOT retry.
   try(Socket socket=open(ip)){
    byte[] running=greeting(new DataInputStream(socket.getInputStream()));observedBuild=hex(running);
    if(Arrays.equals(running,image.buildId()))return finish("verified","升级完成，已通过 Wi-Fi 核对重启后的完整固件构建标识");
    if(commitRefused&&observedBuild.equals(oldBuild))break;
   }catch(IOException|RuntimeException ignored){}
  }
  if(cancelled)return cancelledResult();
  if(!observedBuild.isEmpty()&&observedBuild.equals(oldBuild))
   return finish("unverified_old_build",commitRefused?"未升级：设备拒绝切换启动分区，仍运行原固件":"未确认升级：观察到旧构建，可能未切换或已回退；请重新扫描并核对固件构建");
  return finish("unknown_after_commit","启动切换后结果未知，请重新扫描并核对设备地址和完整固件构建");
 }

 private Socket open(String ip)throws IOException{
  checkCancelled();
  Socket tcp=sockets.open(ip);current=tcp;
  try{
   if(cancelled)throw new IOException("已取消");
   tcp.connect(new InetSocketAddress(ip,port),5000);tcp.setSoTimeout(5000);
   SSLContext context=SSLContext.getInstance("TLS");
   context.init(null,new TrustManager[]{new X509TrustManager(){
    public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
    public void checkClientTrusted(X509Certificate[] c,String a)throws java.security.cert.CertificateException{throw new java.security.cert.CertificateException("Unsupported");}
    public void checkServerTrusted(X509Certificate[] c,String a){}
   }},new SecureRandom());
   SSLSocket tls=(SSLSocket)context.getSocketFactory().createSocket(tcp,ip,port,true);current=tls;
   tls.setEnabledProtocols(new String[]{"TLSv1.2"});tls.startHandshake();
   if(cancelled)throw new IOException("已取消");
   OutputStream out=tls.getOutputStream();out.write(ascii("OTA1"));out.write(new byte[32]);out.flush();
   return tls;
  }catch(GeneralSecurityException e){closeQuietly(tcp);throw new IOException(e.getMessage(),e);}
  catch(IOException|RuntimeException e){closeQuietly(current);closeQuietly(tcp);throw e;}
 }

 private static byte[] greeting(DataInputStream in)throws IOException{
  byte[] reply=new byte[4];
  try{in.readFully(reply);}catch(EOFException e){throw new IOException("设备未接受 OTA 会话。旧版固件需先通过 USB 安装 OTA 版本。",e);}
  if(Arrays.equals(reply,ascii("WAIT")))throw new Rejected("设备固件仍要求连接认证，请更新无需认证固件。");
  if(!Arrays.equals(reply,ascii("OTA1")))throw new Rejected("设备未接受 OTA 握手");
  byte[] build=new byte[32];in.readFully(build);return build;
 }
 private static void expect(DataInputStream in,String code)throws IOException{
  byte[] reply=new byte[4];
  try{in.readFully(reply);}catch(EOFException e){throw new Rejected(REJECTED);}
  if(Arrays.equals(reply,ascii("WAIT")))throw new Rejected("设备固件仍要求连接认证，请更新无需认证固件。");
  if(!Arrays.equals(reply,ascii(code)))throw new Rejected(REJECTED);
 }
 private void tick(){lastProgress=System.currentTimeMillis();}
 private void checkCancelled()throws IOException{if(cancelled)throw new IOException("已取消");}
 private Result cancelledResult(){
  return commitAttempted?finish("unknown_after_commit","已取消等待；启动切换结果未知，请重新扫描并核对固件构建")
   :finish("cancelled_before_commit","已取消；本次未提交启动切换，请核对设备连接状态");
 }
 private Result finish(String outcome,String message){return new Result(outcome,message,oldBuild,targetBuild,observedBuild,commitAttempted,commitAcknowledged);}
 private static byte[] ascii(String s){return s.getBytes(StandardCharsets.US_ASCII);}
 private static void closeQuietly(Socket s){if(s!=null)try{s.close();}catch(IOException ignored){}}
}
