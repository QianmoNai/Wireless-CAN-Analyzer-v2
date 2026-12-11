package dev.qianmo.canview;

import java.io.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.regex.*;

/** Plain-Java rules for the manual app update: release asset choice, versions and SHA-256. */
final class AppUpdate {
    static final String REPOSITORY="QianmoNai/Wireless-CAN-Analyzer-v2";
    static final String RELEASE_API="https://api.github.com/repos/"+REPOSITORY+"/releases/latest";
    static final String RELEASE_PAGE="https://github.com/"+REPOSITORY+"/releases/latest";
    static final String DOWNLOAD_PREFIX="https://github.com/"+REPOSITORY+"/releases/download/";
    static final long MAX_APK=200L*1024*1024,MAX_METADATA=2L*1024*1024;
    private static final Pattern APK=Pattern.compile("^CAN-Scope-v2-(\\d+\\.\\d+\\.\\d+)\\.apk$");
    private static final Pattern VERSION=Pattern.compile("^v?(\\d+)\\.(\\d+)\\.(\\d+)$");
    private static final Pattern SUM=Pattern.compile("^\\s*([0-9a-fA-F]{64})\\s+\\*?(\\S.*?)\\s*$");

    private AppUpdate(){}

    static final class Asset{
        final String name,url;final long size;
        Asset(String name,String url,long size){this.name=name;this.url=url;this.size=size;}
    }
    static final class Choice{
        final String version,name,url,checksumUrl;final long size;final boolean newer;
        Choice(String version,Asset apk,Asset checksum,boolean newer){this.version=version;name=apk.name;url=apk.url;size=apk.size;checksumUrl=checksum.url;this.newer=newer;}
    }
    static final class UpdateException extends Exception{UpdateException(String message){super(message);}}

    /** {major,minor,patch} or null. */
    static int[] parseVersion(String text){
        if(text==null)return null;
        Matcher m=VERSION.matcher(text.trim());
        if(!m.matches())return null;
        try{return new int[]{Integer.parseInt(m.group(1)),Integer.parseInt(m.group(2)),Integer.parseInt(m.group(3))};}
        catch(NumberFormatException e){return null;}
    }
    static int compare(String a,String b){
        int[] x=parseVersion(a),y=parseVersion(b);
        if(x==null||y==null)throw new IllegalArgumentException("version");
        for(int i=0;i<3;i++)if(x[i]!=y[i])return Integer.compare(x[i],y[i]);
        return 0;
    }
    /** Version in a release APK name (CAN-Scope-v2-x.y.z.apk), else null. */
    static String apkVersion(String name){Matcher m=APK.matcher(name==null?"":name);return m.matches()?m.group(1):null;}

    static Map<String,String> parseChecksums(String text){
        Map<String,String> sums=new HashMap<>();
        for(String line:text.split("\\r?\\n")){Matcher m=SUM.matcher(line);if(m.matches())sums.put(m.group(2),m.group(1).toLowerCase(Locale.ROOT));}
        return sums;
    }

    /** Newest APK in the release plus its checksum file; throws with a user-facing reason. */
    static Choice choose(List<Asset> assets,String current,boolean draft,boolean prerelease)throws UpdateException{
        if(draft||prerelease)throw new UpdateException("没有找到已发布的正式版本");
        Map<String,Asset> byName=new HashMap<>();
        Asset apk=null;String version=null;
        for(Asset a:assets){
            if(a==null||a.name==null)continue;
            byName.put(a.name,a);
            String v=apkVersion(a.name);
            if(v!=null&&(version==null||compare(v,version)>0)){apk=a;version=v;}
        }
        if(apk==null)throw new UpdateException("最新版本没有 Android 安装包");
        Asset checksum=byName.get(apk.name+".sha256");
        if(checksum==null)checksum=byName.get("SHA256SUMS");
        if(checksum==null)checksum=byName.get("SHA256SUMS.txt");
        if(checksum==null)throw new UpdateException("该版本没有发布 SHA-256 校验文件，为安全起见不自动下载");
        if(!trusted(apk.url)||!trusted(checksum.url))throw new UpdateException("发布附件地址不是本项目的 GitHub Release");
        if(apk.size>MAX_APK)throw new UpdateException("安装包超过 200 MB，已拒绝下载");
        boolean newer=parseVersion(current)==null||compare(version,current)>0;
        return new Choice(version,apk,checksum,newer);
    }
    static boolean trusted(String url){return url!=null&&url.startsWith(DOWNLOAD_PREFIX)&&!url.contains("..");}

    static String hex(byte[] bytes){StringBuilder out=new StringBuilder();for(byte b:bytes)out.append(String.format(Locale.ROOT,"%02x",b&0xff));return out.toString();}

    /** Copy at most limit bytes, returning the SHA-256 of what was written. */
    static String copy(InputStream in,OutputStream out,long limit,Progress progress)throws IOException{
        MessageDigest digest;
        try{digest=MessageDigest.getInstance("SHA-256");}catch(Exception e){throw new IOException(e);}
        byte[] buffer=new byte[64*1024];long done=0;int count;
        while((count=in.read(buffer))!=-1){
            if(progress!=null&&progress.cancelled())throw new InterruptedIOException("已取消");
            done+=count;if(done>limit)throw new IOException("文件超过 "+(limit/1048576)+" MB");
            digest.update(buffer,0,count);out.write(buffer,0,count);
            if(progress!=null)progress.update(done);
        }
        return hex(digest.digest());
    }
    interface Progress{void update(long done);boolean cancelled();}
}
