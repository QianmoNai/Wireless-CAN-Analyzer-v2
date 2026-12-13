package dev.qianmo.canview;

import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import org.json.*;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * Manual app update from the home page: check the latest GitHub Release, or
 * pick a local APK. Every APK is staged in cache/updates/update.apk, checked
 * (package name, version, signer) and handed to the system installer, which
 * shows its own confirmation.
 */
final class AppUpdater {
    static final int PICK_APK=RequestCodes.PICK_APK,UNKNOWN_SOURCES=RequestCodes.UNKNOWN_SOURCES;
    private final MainActivity activity;
    private int generation;
    private boolean busy,closed;
    private String message="";
    private PackageInfo staged;

    // Release notes are shown as published; only the surrounding text follows the interface language.
    private CharSequence updateMessage(String text,String notes){
        if(notes.isEmpty())return text;
        String heading="发布说明：";
        return new android.text.SpannableString(activity.tr(text)+"\n\n"+activity.tr(heading)+"\n"+notes);
    }
    AppUpdater(MainActivity activity){this.activity=activity;message="当前版本 "+currentVersion()+" · 可从 GitHub 检查新版本，或选择已下载的 APK";}

    String currentVersion(){
        try{return activity.getPackageManager().getPackageInfo(activity.getPackageName(),0).versionName;}
        catch(PackageManager.NameNotFoundException e){return "";}
    }
    void republish(){activity.appUpdateNotice(message,busy);}
    private void notice(String text,boolean working){message=text;busy=working;republish();}
    void close(){closed=true;generation++;}
    private boolean current(int operation){return !closed&&operation==generation;}

    // ---- check ---------------------------------------------------------
    void check(){
        if(busy||closed)return;
        int operation=++generation;String version=currentVersion();
        notice("正在检查 GitHub 上的最新版本…",true);
        new Thread(()->{
            try{
                JSONObject release=new JSONObject(readText(AppUpdate.RELEASE_API,"application/vnd.github+json"));
                List<AppUpdate.Asset> assets=new ArrayList<>();JSONArray list=release.optJSONArray("assets");
                if(list!=null)for(int i=0;i<list.length();i++){JSONObject a=list.optJSONObject(i);if(a!=null)assets.add(new AppUpdate.Asset(a.optString("name",null),a.optString("browser_download_url",null),a.optLong("size",0)));}
                AppUpdate.Choice choice=AppUpdate.choose(assets,version,release.optBoolean("draft"),release.optBoolean("prerelease"));
                String tag=release.optString("tag_name",choice.version),notes=release.optString("body","").trim();
                activity.runOnUiThread(()->{if(current(operation))checked(choice,version,tag,notes);});
            }catch(Exception e){String reason=reason(e);activity.runOnUiThread(()->{if(current(operation))notice("检查失败："+reason,false);});}
        },"app-update-check").start();
    }
    private void checked(AppUpdate.Choice choice,String version,String tag,String notes){
        if(!choice.newer){notice("当前版本 "+version+" 已是最新（最新发布 "+tag+"）",false);return;}
        notice("发现新版本 "+choice.version,false);
        if(notes.length()>600)notes=notes.substring(0,600)+"…";
        String size=choice.size>0?String.format(Locale.ROOT,"%.1f MB",choice.size/1048576.0):"未知大小";
        activity.showThemed(activity.dialogBuilder().setTitle("发现新版本 "+choice.version)
            .setMessage(updateMessage("当前版本 "+version+"\n安装包："+I18n.raw(choice.name)+"，"+size+"\n下载后核对发布的 SHA-256，再交给系统安装。",notes))
            .setPositiveButton("下载",(d,w)->download(choice))
            .setNeutralButton("打开发布页",(d,w)->openPage())
            .setNegativeButton("以后再说",null),false);
    }
    private void openPage(){
        try{activity.startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(AppUpdate.RELEASE_PAGE)));}
        catch(Exception e){notice("无法打开浏览器："+AppUpdate.RELEASE_PAGE,false);}
    }

    // ---- download ------------------------------------------------------
    private void download(AppUpdate.Choice choice){
        if(busy||closed)return;
        int operation=++generation;
        notice("正在下载 "+choice.name+"…",true);
        new Thread(()->{
            File part=new File(UpdateApkProvider.folder(activity),"download.part");
            try{
                String expected=AppUpdate.parseChecksums(readText(choice.checksumUrl,null)).get(choice.name);
                if(expected==null)throw new AppUpdate.UpdateException("校验文件中没有该安装包的 SHA-256");
                prepareFolder();
                HttpURLConnection connection=open(choice.url,null);
                String actual;long total=connection.getContentLengthLong();
                long[] last={0};
                try(InputStream in=connection.getInputStream();OutputStream out=new FileOutputStream(part)){
                    actual=AppUpdate.copy(in,out,AppUpdate.MAX_APK,new AppUpdate.Progress(){
                        public void update(long done){
                            if(done-last[0]<512*1024)return;last[0]=done;
                            String text=total>0?String.format(Locale.ROOT,"正在下载… %d%%",done*100/total):String.format(Locale.ROOT,"正在下载… %.1f MB",done/1048576.0);
                            activity.runOnUiThread(()->{if(current(operation))notice(text,true);});
                        }
                        public boolean cancelled(){return !current(operation);}
                    });
                }finally{connection.disconnect();}
                if(!actual.equals(expected))throw new AppUpdate.UpdateException("下载的安装包 SHA-256 与发布的不一致，已删除，请重试");
                File target=UpdateApkProvider.file(activity);
                if(!part.renameTo(target))throw new IOException("无法保存安装包");
                activity.runOnUiThread(()->{if(current(operation))verify(choice.version);});
            }catch(Exception e){
                part.delete();String reason=reason(e);
                activity.runOnUiThread(()->{if(current(operation))notice("下载失败："+reason,false);});
            }
        },"app-update-download").start();
    }

    // ---- local APK -----------------------------------------------------
    void pickLocal(){
        if(busy||closed)return;
        try{
            Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
            intent.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{UpdateApkProvider.MIME,"application/octet-stream"});
            generation++;notice("请选择 CAN Scope v2 的 APK 安装包",true);
            activity.startActivityForResult(intent,PICK_APK);
        }catch(Exception e){notice("无法打开文件选择器："+e.getMessage(),false);}
    }
    /** True when the request belonged to the updater. */
    boolean onActivityResult(int request,int result,Intent data){
        if(request==UNKNOWN_SOURCES){
            if(closed)return true;
            if(staged!=null&&canInstall())launchInstaller();
            else{staged=null;notice("未允许 CAN Scope v2 安装应用，已取消。可随时重试",false);}
            return true;
        }
        if(request!=PICK_APK)return false;
        if(result!=android.app.Activity.RESULT_OK||data==null||data.getData()==null){notice("已取消选择安装包",false);return true;}
        Uri uri=data.getData();int operation=++generation;
        notice("正在读取安装包…",true);
        new Thread(()->{
            File part=new File(UpdateApkProvider.folder(activity),"download.part");
            try{
                prepareFolder();
                try(InputStream in=activity.getContentResolver().openInputStream(uri);OutputStream out=new FileOutputStream(part)){
                    if(in==null)throw new IOException("无法读取文件");
                    AppUpdate.copy(in,out,AppUpdate.MAX_APK,null);
                }
                if(!part.renameTo(UpdateApkProvider.file(activity)))throw new IOException("无法保存安装包");
                activity.runOnUiThread(()->{if(current(operation))verify(null);});
            }catch(Exception e){part.delete();String reason=reason(e);activity.runOnUiThread(()->{if(current(operation))notice("读取失败："+reason,false);});}
        },"app-update-local").start();
        return true;
    }

    // ---- verify and install --------------------------------------------
    @SuppressWarnings("deprecation")
    private static int signatureFlags(){
        // Android 9's getPackageArchiveInfo reads an APK's certificates only
        // when GET_SIGNATURES is set; ask for both on every newer version.
        return Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES|PackageManager.GET_SIGNATURES:PackageManager.GET_SIGNATURES;
    }
    @SuppressWarnings("deprecation")
    private static Set<String> signers(PackageInfo info){
        Set<String> out=new HashSet<>();Signature[] list=null;
        if(Build.VERSION.SDK_INT>=28&&info.signingInfo!=null)list=info.signingInfo.hasMultipleSigners()?info.signingInfo.getApkContentsSigners():info.signingInfo.getSigningCertificateHistory();
        if(list!=null)for(Signature s:list)out.add(s.toCharsString());
        if(info.signatures!=null)for(Signature s:info.signatures)out.add(s.toCharsString());
        return out;
    }
    @SuppressWarnings("deprecation")
    private static long code(PackageInfo info){return Build.VERSION.SDK_INT>=28?info.getLongVersionCode():info.versionCode;}

    private void verify(String expectedVersion){
        File file=UpdateApkProvider.file(activity);PackageManager pm=activity.getPackageManager();
        PackageInfo archive=pm.getPackageArchiveInfo(file.getPath(),signatureFlags()),installed;
        try{installed=pm.getPackageInfo(activity.getPackageName(),signatureFlags());}
        catch(PackageManager.NameNotFoundException e){reject("无法读取当前 App 信息");return;}
        if(archive==null){reject("这不是有效的 Android 安装包");return;}
        if(!activity.getPackageName().equals(archive.packageName)){reject("这不是 CAN Scope v2 的安装包（包名 "+archive.packageName+"）");return;}
        if(expectedVersion!=null&&!expectedVersion.equals(archive.versionName)){reject("安装包内的版本 "+archive.versionName+" 与发布版本 "+expectedVersion+" 不一致");return;}
        if(code(archive)<code(installed)){reject("安装包版本 "+archive.versionName+" 低于当前 "+installed.versionName+"，Android 不允许直接降级");return;}
        Set<String> mine=signers(installed),theirs=signers(archive);
        if(theirs.isEmpty()){reject("无法读取安装包的签名，可能文件不完整或未签名");return;}
        // Rotated signing keys keep the old certificate in the new APK's history.
        if(!mine.isEmpty()&&Collections.disjoint(mine,theirs)){reject("安装包的签名与当前 App 不同（例如调试版与正式版），系统不允许覆盖安装");return;}
        staged=archive;
        String relation=code(archive)==code(installed)?"与当前版本相同，将重新安装":"从 "+installed.versionName+" 升级到 "+archive.versionName;
        notice("安装包检查通过："+archive.versionName,false);
        boolean[] accepted={false};
        AlertDialog.Builder builder=activity.dialogBuilder().setTitle("安装 CAN Scope v2 "+archive.versionName)
            .setMessage(relation+"。\n\n接下来由系统安装程序确认。安装时 App 会关闭，所有设备连接会断开；设备配置会保留。")
            .setPositiveButton("安装",(d,w)->{accepted[0]=true;install();})
            .setNegativeButton("取消",null)
            .setOnDismissListener(d->{if(!accepted[0]){staged=null;notice("已取消安装",false);}});
        activity.showThemed(builder,false);
    }
    private void reject(String reason){staged=null;UpdateApkProvider.file(activity).delete();notice(reason,false);}
    private boolean canInstall(){return activity.getPackageManager().canRequestPackageInstalls();}
    private void install(){
        if(closed||staged==null)return;
        if(!canInstall()){
            notice("请在设置中允许 CAN Scope v2“安装未知应用”，返回后会继续安装",true);
            try{activity.startActivityForResult(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+activity.getPackageName())),UNKNOWN_SOURCES);}
            catch(Exception e){staged=null;notice("无法打开安装权限设置，请在系统设置中允许本 App 安装未知应用",false);}
            return;
        }
        launchInstaller();
    }
    private void launchInstaller(){
        String version=staged==null?"":staged.versionName;staged=null;
        try{
            Intent intent=new Intent(Intent.ACTION_VIEW).setDataAndType(UpdateApkProvider.uri(activity),UpdateApkProvider.MIME)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            activity.startActivity(intent);
            notice("已打开系统安装程序："+version,false);
        }catch(Exception e){notice("无法打开系统安装程序："+e.getMessage(),false);}
    }

    // ---- helpers -------------------------------------------------------
    private void prepareFolder()throws IOException{
        File folder=UpdateApkProvider.folder(activity);
        if(!folder.isDirectory()&&!folder.mkdirs())throw new IOException("无法创建缓存目录");
        File old=UpdateApkProvider.file(activity);if(old.exists()&&!old.delete())throw new IOException("无法清理旧安装包");
    }
    private HttpURLConnection open(String url,String accept)throws IOException,AppUpdate.UpdateException{
        HttpURLConnection connection=(HttpURLConnection)new URL(url).openConnection();
        connection.setConnectTimeout(15000);connection.setReadTimeout(30000);
        connection.setRequestProperty("User-Agent","CAN-Scope-Android/"+currentVersion());
        if(accept!=null)connection.setRequestProperty("Accept",accept);
        int status=connection.getResponseCode();
        if(status==200)return connection;
        connection.disconnect();
        if(status==404&&url.equals(AppUpdate.RELEASE_API))throw new AppUpdate.UpdateException("GitHub 上还没有发布正式版本");
        if(status==403||status==429)throw new AppUpdate.UpdateException("GitHub 访问次数受限，请稍后再试，或下载 APK 后选择本地安装");
        throw new AppUpdate.UpdateException("GitHub 返回错误 "+status);
    }
    private String readText(String url,String accept)throws IOException,AppUpdate.UpdateException{
        HttpURLConnection connection=open(url,accept);
        try(InputStream in=connection.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
            AppUpdate.copy(in,out,AppUpdate.MAX_METADATA,null);
            return new String(out.toByteArray(),StandardCharsets.UTF_8);
        }finally{connection.disconnect();}
    }
    private static String reason(Exception e){
        if(e instanceof AppUpdate.UpdateException)return e.getMessage();
        if(e instanceof java.net.UnknownHostException||e instanceof java.net.ConnectException||e instanceof java.net.SocketTimeoutException)return "无法连接 GitHub，请检查网络，或下载 APK 后选择本地安装";
        if(e instanceof JSONException)return "GitHub 返回的版本信息格式错误";
        String text=e.getMessage();return text==null||text.isEmpty()?e.getClass().getSimpleName():text;
    }
}
