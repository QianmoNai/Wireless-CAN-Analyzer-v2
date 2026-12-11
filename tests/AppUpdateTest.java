package dev.qianmo.canview;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class AppUpdateTest {
 static void check(boolean value){if(!value)throw new AssertionError();}
 static AppUpdate.Asset a(String name){return new AppUpdate.Asset(name,AppUpdate.DOWNLOAD_PREFIX+"v2.0.6/"+name,1000);}
 static String reason(List<AppUpdate.Asset> assets,boolean draft,boolean pre){
  try{AppUpdate.choose(assets,"2.0.4",draft,pre);return null;}catch(AppUpdate.UpdateException e){return e.getMessage();}
 }
 public static void main(String[] args)throws Exception{
  check(Arrays.equals(AppUpdate.parseVersion("v2.0.10"),new int[]{2,0,10})&&AppUpdate.parseVersion("2.0")==null&&AppUpdate.parseVersion(null)==null&&AppUpdate.parseVersion("2.0.5-rc1")==null);
  check(AppUpdate.compare("2.0.10","2.0.9")>0&&AppUpdate.compare("2.0.4","2.0.4")==0&&AppUpdate.compare("1.9.9","2.0.0")<0);
  check("2.0.6".equals(AppUpdate.apkVersion("CAN-Scope-v2-2.0.6.apk"))&&AppUpdate.apkVersion("CAN-Scope-v2-debug.apk")==null&&AppUpdate.apkVersion("CAN-Scope-Desktop-2.0.6-Windows-x64.zip")==null);
  Map<String,String> sums=AppUpdate.parseChecksums(String.join("\n","AA"+"a".repeat(62)+"  CAN-Scope-v2-2.0.6.apk","b".repeat(64)+" *x.zip","junk"));
  check(sums.size()==2&&sums.get("CAN-Scope-v2-2.0.6.apk").equals("aa"+"a".repeat(62))&&sums.containsKey("x.zip"));

  List<AppUpdate.Asset> assets=Arrays.asList(a("CAN-Scope-v2-2.0.5.apk"),a("CAN-Scope-v2-2.0.6.apk"),a("CAN-Scope-Desktop-2.0.6-Linux-x64.tar.gz"),a("SHA256SUMS"));
  AppUpdate.Choice c=AppUpdate.choose(assets,"2.0.4",false,false);
  check(c.version.equals("2.0.6")&&c.name.equals("CAN-Scope-v2-2.0.6.apk")&&c.newer&&c.checksumUrl.endsWith("SHA256SUMS"));
  check(!AppUpdate.choose(assets,"2.0.6",false,false).newer);
  List<AppUpdate.Asset> own=Arrays.asList(a("CAN-Scope-v2-2.0.6.apk"),a("CAN-Scope-v2-2.0.6.apk.sha256"),a("SHA256SUMS"));
  check(AppUpdate.choose(own,"2.0.4",false,false).checksumUrl.endsWith(".apk.sha256"));

  check(reason(Arrays.asList(a("CAN-Scope-v2-2.0.6.apk")),false,false).contains("SHA-256"));
  check(reason(Arrays.asList(a("CAN-Scope-v2-debug.apk"),a("SHA256SUMS")),false,false).contains("Android"));
  check(reason(assets,true,false)!=null&&reason(assets,false,true)!=null);
  check(reason(Arrays.asList(new AppUpdate.Asset("CAN-Scope-v2-2.0.6.apk","https://example.com/CAN-Scope-v2-2.0.6.apk",1),a("SHA256SUMS")),false,false).contains("GitHub"));
  check(reason(Arrays.asList(new AppUpdate.Asset("CAN-Scope-v2-2.0.6.apk",AppUpdate.DOWNLOAD_PREFIX+"x.apk",AppUpdate.MAX_APK+1),a("SHA256SUMS")),false,false).contains("200 MB"));

  byte[] data="abc".getBytes(StandardCharsets.US_ASCII);
  ByteArrayOutputStream out=new ByteArrayOutputStream();long[] seen={0};
  String hash=AppUpdate.copy(new ByteArrayInputStream(data),out,10,new AppUpdate.Progress(){public void update(long d){seen[0]=d;}public boolean cancelled(){return false;}});
  check(hash.equals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")&&seen[0]==3&&Arrays.equals(out.toByteArray(),data));
  try{AppUpdate.copy(new ByteArrayInputStream(data),new ByteArrayOutputStream(),2,null);check(false);}catch(IOException expected){}
  try{AppUpdate.copy(new ByteArrayInputStream(data),new ByteArrayOutputStream(),10,new AppUpdate.Progress(){public void update(long d){}public boolean cancelled(){return true;}});check(false);}catch(InterruptedIOException expected){}
  System.out.println("App update: versions, APK asset choice, checksum rules, trusted URLs and size-limited SHA-256 copy PASS");
 }
}
