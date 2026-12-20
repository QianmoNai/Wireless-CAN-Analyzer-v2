package dev.qianmo.canview;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.content.res.ColorStateList;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.InsetDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.Color;
import android.location.LocationManager;
import android.net.wifi.WifiManager;
import android.os.*;
import android.provider.Settings;
import android.webkit.*;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import org.json.*;
import java.util.*;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.atomic.AtomicBoolean;
import java.io.*;
import java.nio.charset.StandardCharsets;
import android.net.Uri;

/** Each channel owns an independent GATT, write queue, callbacks and WebView state. */
public class MainActivity extends Activity {
    private static final int MAX_CHANNELS = 4;
    private static final int SURFACE = Color.rgb(242, 242, 247);
    private static final String THEME_PREFERENCE = "app_theme";
    private static final String ACCENT_PREFERENCE = "app_accent";
    private static final String APPEARANCE_PREFERENCE = "app_appearance";
    private static final String LANGUAGE_PREFERENCE = "app_language";
    // Interface language: "auto" follows the system (Chinese system -> Chinese, otherwise English).
    private volatile String languagePreference = I18n.AUTO;
    private I18n i18n;
    private volatile String themeMode = "auto";
    // One accent and appearance for the whole app: every channel WebView reads and receives these.
    private volatile String themeAccent = ThemeColors.DEFAULT_ACCENT;
    private volatile String themeAppearance = ThemeColors.normalizeAppearance(null);

    private boolean darkTheme() {
        int night = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        return "dark".equals(themeMode) || ("auto".equals(themeMode) && night == Configuration.UI_MODE_NIGHT_YES);
    }
    /** MIUI and other skins recolor views in system dark mode; the app draws its own themes, so opt out everywhere. */
    @SuppressWarnings("deprecation")
    static void keepOwnColors(View view){
        if(Build.VERSION.SDK_INT>=29)view.setForceDarkAllowed(false);
        if(view instanceof WebView){
            WebSettings settings=((WebView)view).getSettings();
            if(Build.VERSION.SDK_INT>=33)settings.setAlgorithmicDarkeningAllowed(false);
            else if(Build.VERSION.SDK_INT>=29)settings.setForceDark(WebSettings.FORCE_DARK_OFF);
        }
    }
    private int surfaceColor() { return darkTheme() ? 0xFF000000 | ThemeColors.darkBackground(themeAppearance, themeAccent) : SURFACE; }
    private int raisedColor() { return darkTheme() ? 0xFF000000 | ThemeColors.darkRaised(themeAppearance, themeAccent) : Color.WHITE; }
    private int accentColor() { return 0xFF000000 | ThemeColors.ink(themeAccent, darkTheme() ? 0x1C1C1E : 0xFFFFFF, 4.5); }
    // Glass: the native top chrome (status bar and device tabs) continues the accent wash
    // that the WebView paints at the top of the page, instead of a flat surface colour.
    // The system 降低透明度 switch as the home page sees it (HomeBridge.reducedTransparency):
    // glass is off in the native bars meanwhile, and the saved choice is kept.
    private volatile boolean systemReducedTransparency;
    private int[] glassBarColors() {
        if (systemReducedTransparency) return new int[0];
        int[] colors = ThemeColors.glassBar(themeAppearance, themeAccent, surfaceColor() & 0xFFFFFF);
        for (int i = 0; i < colors.length; i++) colors[i] |= 0xFF000000;
        return colors;
    }
    // A left-to-right gradient is the same at every height, so the status bar (drawn
    // from the window background) and the tab strip below it line up exactly.
    private android.graphics.drawable.Drawable chromeBackground() {
        int[] colors = glassBarColors();
        return colors.length == 0 ? new android.graphics.drawable.ColorDrawable(surfaceColor())
            : new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, colors);
    }
    private void applyBarColors() {
        int surface = surfaceColor();
        Window window = getWindow();
        boolean glass = glassBarColors().length > 0;
        window.setBackgroundDrawable(chromeBackground());
        window.setStatusBarColor(glass ? Color.TRANSPARENT : surface);
        window.setNavigationBarColor(surface);
        View decor = window.getDecorView();
        int lightBars = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        int flags = decor.getSystemUiVisibility();
        decor.setSystemUiVisibility(darkTheme() ? flags & ~lightBars : flags | lightBars);
    }
    private void applyWebTheme(WebView view) {
        view.setBackgroundColor(surfaceColor());
        view.evaluateJavascript("window.applyAppTheme && window.applyAppTheme(" +
            JSONObject.quote(themeMode) + ",{force:true})", null);
        applyWebLook(view);
    }
    // Accent is a validated #RRGGBB and appearance is canonical JSON of known words, so both are safe to inline.
    private void applyWebLook(WebView view) {
        view.evaluateJavascript("window.applyAppAccent && window.applyAppAccent(" + JSONObject.quote(themeAccent) +
            ",{persist:false});window.applyAppAppearance && window.applyAppAppearance(" + themeAppearance + ",{persist:false})", null);
    }
    private void refreshChrome() {
        applyBarColors();
        rootLayout.setBackground(chromeBackground());
        renderTabs();
    }
    private void refreshTheme() {
        applyBarColors();
        rootLayout.setBackground(chromeBackground());
        if (home != null) applyWebTheme(home);
        for (DevicePanel panel : panels) applyWebTheme(panel.web);
        renderTabs();
    }
    private String systemLanguage() {
        Configuration configuration = getResources().getConfiguration();
        return I18n.systemLanguage(Build.VERSION.SDK_INT >= 24 ? configuration.getLocales().get(0) : configuration.locale);
    }
    private boolean english() { return I18n.EN.equals(I18n.resolve(languagePreference, systemLanguage())); }
    private synchronized I18n translator() {
        if (i18n == null) {
            String script = "";
            try (InputStream in = getAssets().open("i18n_en.js")) {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buffer = new byte[16384];
                for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
                script = new String(out.toByteArray(), StandardCharsets.UTF_8);
            } catch (IOException ignored) {}
            i18n = I18n.fromScript(script);
        }
        return i18n;
    }
    /** Native text (toasts, dialogs, tabs) in the interface language; Chinese is the source text. */
    String tr(String text) { return I18n.stripRaw(text == null || !english() ? text : translator().t(text)); }
    // Translate one piece of a longer message, keeping raw() values marked for the final tr().
    String trLine(String text) { return text == null || !english() ? text : translator().t(text); }
    private CharSequence trText(CharSequence text) { return text instanceof String ? tr((String) text) : text; }
    private String languageJson() {
        try { return new JSONObject().put("pref", languagePreference).put("system", systemLanguage()).toString(); }
        catch (JSONException e) { return "{}"; }
    }
    private void applyWebLanguage(WebView view) {
        try {
            JSONObject language = new JSONObject(languageJson());
            view.evaluateJavascript("window.applyAppLanguage && window.applyAppLanguage(" + JSONObject.quote(language.optString("pref")) +
                "," + JSONObject.quote(language.optString("system")) + ")", null);
        } catch (JSONException ignored) {}
    }
    private String lastSystemLanguage = "";
    /** Open while the app's own config export picker is in front: links stay open, motor control is released. */
    private final PickerGrace exportPicker = new PickerGrace();
    private static final long EXPORT_PICKER_GRACE_MS = 120000;
    /** Keep the screen on while a device is linked or a firmware update runs, so a screen timeout does not end a capture. */
    void updateScreenHold() {
        boolean hold = firmwareOta != null;
        for (DevicePanel p : panels) if (ScreenHold.linking(p.closed, p.ready, p.lanConnecting, p.gatt != null, p.bleRetryWait)) hold = true;
        if (hold) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    private void refreshLanguage() {
        if (home != null) applyWebLanguage(home);
        for (DevicePanel panel : panels) applyWebLanguage(panel.web);
        renderTabs();
    }
    private class ThemeBridge {
        // The system 降低透明度 switch as the visible page (home or device) sees it, at load,
        // when shown again and on change: the native bars follow it without a page switch.
        @JavascriptInterface public void reducedTransparency(boolean reduced){
            runOnUiThread(()->{if(reduced==systemReducedTransparency)return;systemReducedTransparency=reduced;refreshChrome();});
        }
        @JavascriptInterface public String getLanguage() { return languageJson(); }
        @JavascriptInterface public void setLanguage(String value) {
            String next = I18n.normalizePreference(value);
            runOnUiThread(() -> {
                if (next.equals(languagePreference)) return;
                languagePreference = next;
                getPreferences(MODE_PRIVATE).edit().putString(LANGUAGE_PREFERENCE, next).apply();
                refreshLanguage();
            });
        }
        @JavascriptInterface public String getTheme() { return themeMode; }
        @JavascriptInterface public void setTheme(String mode) {
            String next = "dark".equals(mode) || "light".equals(mode) ? mode : "auto";
            runOnUiThread(() -> {
                if (next.equals(themeMode)) return;
                themeMode = next;
                getPreferences(MODE_PRIVATE).edit().putString(THEME_PREFERENCE, next).apply();
                refreshTheme();
            });
        }
        @JavascriptInterface public String getThemeAccent() { return themeAccent; }
        @JavascriptInterface public void setThemeAccent(String value) {
            String next = ThemeColors.normalizeAccent(value);
            runOnUiThread(() -> {
                if (next.equals(themeAccent)) return;
                themeAccent = next;
                getPreferences(MODE_PRIVATE).edit().putString(ACCENT_PREFERENCE, next).apply();
                refreshTheme();
            });
        }
        @JavascriptInterface public String getThemeAppearance() { return themeAppearance; }
        @JavascriptInterface public void setThemeAppearance(String json) {
            String next = ThemeColors.normalizeAppearance(json);
            runOnUiThread(() -> {
                if (next.equals(themeAppearance)) return;
                themeAppearance = next;
                getPreferences(MODE_PRIVATE).edit().putString(APPEARANCE_PREFERENCE, next).apply();
                refreshTheme();
            });
        }
    }
    private final ArrayList<DevicePanel> panels = new ArrayList<>();
    private DevicePanel selected, permissionPanel,manualResumePanel;
    private LinearLayout tabs,rootLayout;
    private HorizontalScrollView channelBar;
    private DevicePanel chartPanel;
    private String chartMotorKey="";
    private boolean chartFullscreen,previousFullscreenFlag,previousActionBarShowing;
    private int chartSession,previousOrientation,previousUiFlags,previousCutoutMode,previousBarBehavior,previousVisibleBars,previousChannelVisibility;
    private Object modernBackCallback;
    // Isolate Android 13 platform types so API 26–32 do not resolve them.
    private static final class ModernBack {
        static Object register(Activity activity,Runnable action){android.window.OnBackInvokedCallback callback=action::run;activity.getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,callback);return callback;}
        static void unregister(Activity activity,Object callback){activity.getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback((android.window.OnBackInvokedCallback)callback);}
    }
    private FrameLayout content;
    private Button add;
    private WebView home;
    private int backNavigationRequest;
    private boolean homeReady;
    private boolean homeUpdatePending;
    private final Runnable homeUpdate=()->{homeUpdatePending=false;updateHome();};
    private void scheduleHomeUpdate(){if(!homeReady||selected!=null||homeUpdatePending)return;homeUpdatePending=true;ui.postDelayed(homeUpdate,75);}
    private volatile boolean configBusy;
    private AppUpdater appUpdater;
    // Developer mode (motor control) is never persisted: every launch starts
    // with it off, and enabling it always goes through the native risk dialog.
    private volatile boolean developerMode;
    private boolean restoring;
    private String exportText, configMessage="";
    private final Handler ui=new Handler(Looper.getMainLooper());
    private int configGeneration;
    private volatile int connectionEpoch;
    private boolean foreground,reconnectLaunching,manualPermissionWaiting,manualEnableWaiting;
    private final ReconnectHistory.Gate reconnectGate=new ReconnectHistory.Gate();
    private final Set<DevicePanel> reconnectAttempts=new HashSet<>();
    private final LinkedHashMap<Integer,String> reconnectResults=new LinkedHashMap<>();
    private String reconnectMessage="";
    private int reconnectSucceeded,reconnectFailed;
    private static final int RECONNECT_PERMISSION=RequestCodes.RECONNECT_PERMISSION,RECONNECT_ENABLE=RequestCodes.RECONNECT_ENABLE,HOST_WIFI_PERMISSION=RequestCodes.HOST_WIFI_PERMISSION;
    // The phone scans Wi-Fi with its own radio for device provisioning; the
    // device itself no longer scans. One scan serves every panel that asked.
    private final Set<DevicePanel> hostWifiPanels=new LinkedHashSet<>();
    private BroadcastReceiver hostWifiReceiver;
    private boolean hostWifiPermissionWaiting;
    private int hostWifiGeneration;
    private static final int EXPORT_CONFIG=RequestCodes.EXPORT_CONFIG,IMPORT_CONFIG=RequestCodes.IMPORT_CONFIG,MAX_CONFIG_BYTES=1048576;
    // Phone Wi-Fi OTA: one picker and one transfer at a time, across all panels.
    private static final int FIRMWARE_PICK=RequestCodes.FIRMWARE_PICK;
    private final FirmwareTarget<DevicePanel> firmwareTarget=new FirmwareTarget<>();
    private int firmwarePickOperation;
    private FirmwareOta firmwareOta;
    @Override public void dump(String prefix,FileDescriptor fd,PrintWriter writer,String[] args){
        if(args!=null&&Arrays.asList(args).contains("can-ble-stats")){
            for(DevicePanel panel:panels){
                BleNotifications.Counters stats=panel.bleCounters;
                if(panel.ready&&stats!=null)
                    writer.println(prefix+"can-ble-stats slot="+panel.slot+" session="+panel.generation+" "+stats.snapshot());
            }
            return;
        }
        super.dump(prefix,fd,writer,args);
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        themeMode = getPreferences(MODE_PRIVATE).getString(THEME_PREFERENCE, "auto");
        themeAccent = ThemeColors.normalizeAccent(getPreferences(MODE_PRIVATE).getString(ACCENT_PREFERENCE, ThemeColors.DEFAULT_ACCENT));
        themeAppearance = ThemeColors.normalizeAppearance(getPreferences(MODE_PRIVATE).getString(APPEARANCE_PREFERENCE, null));
        languagePreference = I18n.normalizePreference(getPreferences(MODE_PRIVATE).getString(LANGUAGE_PREFERENCE, I18n.AUTO));
        lastSystemLanguage = systemLanguage();
        applyBarColors();
        rootLayout=new LinearLayout(this);rootLayout.setOrientation(LinearLayout.VERTICAL);keepOwnColors(rootLayout);keepOwnColors(getWindow().getDecorView());
        rootLayout.setBackground(chromeBackground());
        rootLayout.setOnApplyWindowInsetsListener((view,insets)->{
            if(Build.VERSION.SDK_INT>=30){
                int types=chartFullscreen?WindowInsets.Type.displayCutout():WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout();
                android.graphics.Insets edges=insets.getInsets(types);view.setPadding(edges.left,edges.top,edges.right,edges.bottom);
            }else if(chartFullscreen){
                DisplayCutout cutout=Build.VERSION.SDK_INT>=28?insets.getDisplayCutout():null;
                view.setPadding(cutout==null?0:cutout.getSafeInsetLeft(),cutout==null?0:cutout.getSafeInsetTop(),cutout==null?0:cutout.getSafeInsetRight(),cutout==null?0:cutout.getSafeInsetBottom());
            }else view.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        channelBar=new HorizontalScrollView(this);
        tabs=new LinearLayout(this);tabs.setOrientation(LinearLayout.HORIZONTAL);
        tabs.setBaselineAligned(false);
        tabs.setGravity(Gravity.CENTER_VERTICAL);
        channelBar.setHorizontalScrollBarEnabled(false);
        tabs.setPadding(dp(12),dp(3),dp(12),dp(3));
        channelBar.addView(tabs);rootLayout.addView(channelBar,new LinearLayout.LayoutParams(-1,-2));
        content=new FrameLayout(this);rootLayout.addView(content,new LinearLayout.LayoutParams(-1,0,1));
        setContentView(rootLayout);
        if(Build.VERSION.SDK_INT>=33)modernBackCallback=ModernBack.register(this,()->onBackPressed());
        appUpdater=new AppUpdater(this);
        createHome();
        String slots=getPreferences(MODE_PRIVATE).getString("channels","1");
        for(String part:slots.split(","))try{int slot=Integer.parseInt(part);if(slot>=1&&slot<=MAX_CHANNELS&&panels.stream().noneMatch(p->p.slot==slot))createChannel(slot);}catch(NumberFormatException ignored){}
        if(panels.isEmpty())createChannel(1);
        showHome();
    }
    private void addChannel() {
        if(configBusy){Toast.makeText(this,tr("请等待配置操作结束"),Toast.LENGTH_SHORT).show();return;}
        if (panels.size() >= MAX_CHANNELS) return;
        int slot=1;
        while (true) { boolean used=false; for(DevicePanel p:panels) if(p.slot==slot) used=true; if(!used)break; slot++; }
        DevicePanel panel=createChannel(slot);saveChannels();select(panel);
    }
    private DevicePanel createChannel(int slot) {
        DevicePanel panel=new DevicePanel(slot);panels.add(panel);panels.sort(Comparator.comparingInt(p->p.slot));
        content.addView(panel.web,new FrameLayout.LayoutParams(-1,-1));panel.web.setVisibility(View.GONE);return panel;
    }
    private void saveChannels(){
        StringJoiner slots=new StringJoiner(",");for(DevicePanel p:panels)slots.add(String.valueOf(p.slot));
        getPreferences(MODE_PRIVATE).edit().putString("channels",slots.toString()).apply();
    }
    private static String assetType(String asset) {
        if (asset.endsWith(".css")) return "text/css";
        if (asset.endsWith(".js")) return "application/javascript";
        return "text/html";
    }
    private void createHome(){
        home=new WebView(this);home.setBackgroundColor(surfaceColor());keepOwnColors(home);
        home.getSettings().setJavaScriptEnabled(true);home.getSettings().setDomStorageEnabled(true);home.getSettings().setAllowFileAccess(false);home.getSettings().setAllowContentAccess(false);
        home.addJavascriptInterface(new HomeBridge(),"HomeAndroid");
        home.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){
                String url=r.getUrl().toString();String asset=r.getUrl().getLastPathSegment();
                if(url.equals("https://home.local/home.html")||url.equals("https://home.local/interface.css")||url.equals("https://home.local/home.js")||url.equals("https://home.local/home_settings.js")||url.equals("https://home.local/select_sheet.js")||url.equals("https://home.local/config_io.js")||url.equals("https://home.local/motors.js")||url.equals("https://home.local/i18n.js")||url.equals("https://home.local/i18n_en.js"))try{return new WebResourceResponse(assetType(asset),"UTF-8",getAssets().open(asset));}catch(Exception ignored){}
                return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",null,null);
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){return true;}
            @Override public void onPageFinished(WebView v,String url){homeReady=true;applyWebTheme(v);applyWebLanguage(v);publishHomeDeveloperMode();updateHome();configNotice(configMessage,configBusy);appUpdater.republish();}
        });
        content.addView(home,new FrameLayout.LayoutParams(-1,-1));home.loadUrl("https://home.local/home.html");
    }
    @Override public void onBackPressed(){
        int request=++backNavigationRequest;
        if(chartFullscreen){exitChartFullscreen(true);return;}
        DevicePanel panel=selected;
        if(panel!=null){
            if(panel.closed||!panel.pageReady){showHome();return;}
            int session=panel.generation;
            panel.web.evaluateJavascript("typeof consumeChannelBack==='function'&&consumeChannelBack()",result->{
                if(request!=backNavigationRequest||selected!=panel||panel.closed||panel.generation!=session||!foreground)return;
                if(!"true".equals(result))showHome();
            });
            return;
        }
        // The home page's 应用设置 closes first; back from the device overview leaves the app.
        if(!homeReady){leaveApp();return;}
        home.evaluateJavascript("typeof consumeHomeBack==='function'&&consumeHomeBack()",result->{
            if(request!=backNavigationRequest||selected!=null||!foreground||isFinishing()||isDestroyed())return;
            if(!"true".equals(result))leaveApp();
        });
    }
    private void leaveApp(){if(Build.VERSION.SDK_INT>=33)finish();else super.onBackPressed();}
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused&&chartFullscreen){if(chartOwnerCurrent())applyChartImmersive();else exitChartFullscreen(true);}}
    // Split screen, folding/unfolding, freeform resize and a system language change
    // arrive here instead of recreating the Activity, which would drop every
    // device link and the in-memory monitor history (see configChanges).
    @Override public void onConfigurationChanged(Configuration configuration){super.onConfigurationChanged(configuration);if(rootLayout!=null && "auto".equals(themeMode))refreshTheme();String language=systemLanguage();if(!language.equals(lastSystemLanguage)){lastSystemLanguage=language;if(rootLayout!=null)refreshLanguage();}else if(rootLayout!=null)renderTabs();if(chartFullscreen){if(chartOwnerCurrent())applyChartImmersive();else exitChartFullscreen(true);}if(rootLayout!=null)rootLayout.requestApplyInsets();}
    private boolean chartOwnerCurrent(){return chartPanel!=null&&!chartPanel.closed&&selected==chartPanel&&chartSession==chartPanel.generation&&!chartMotorKey.isEmpty()&&chartMotorKey.equals(chartPanel.detailKey);}
    private void enterChartFullscreen(DevicePanel panel,int session,String motorKey){
        if(panel.closed||!panel.pageReady||selected!=panel||motorKey.isEmpty()||!motorKey.equals(panel.detailKey)||session!=panel.generation)return;
        if(chartFullscreen){if(chartPanel==panel&&chartMotorKey.equals(motorKey)&&chartSession==session){applyChartImmersive();return;}exitChartFullscreen(true);}
        Window window=getWindow();View decor=window.getDecorView();
        previousOrientation=getRequestedOrientation();previousUiFlags=decor.getSystemUiVisibility();
        previousFullscreenFlag=(window.getAttributes().flags&WindowManager.LayoutParams.FLAG_FULLSCREEN)!=0;
        previousChannelVisibility=channelBar.getVisibility();previousActionBarShowing=getActionBar()!=null&&getActionBar().isShowing();
        previousBarBehavior=-1;previousVisibleBars=0;
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController controller=window.getInsetsController();if(controller!=null)previousBarBehavior=controller.getSystemBarsBehavior();
            WindowInsets insets=decor.getRootWindowInsets();int[] types={WindowInsets.Type.statusBars(),WindowInsets.Type.navigationBars(),WindowInsets.Type.captionBar()};
            for(int type:types)if(insets==null||insets.isVisible(type))previousVisibleBars|=type;
        }
        if(Build.VERSION.SDK_INT>=28){WindowManager.LayoutParams attributes=window.getAttributes();previousCutoutMode=attributes.layoutInDisplayCutoutMode;attributes.layoutInDisplayCutoutMode=Build.VERSION.SDK_INT>=30?WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS:WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;window.setAttributes(attributes);}
        chartPanel=panel;chartMotorKey=motorKey;chartSession=session;chartFullscreen=true;
        channelBar.setVisibility(View.GONE);if(getActionBar()!=null)getActionBar().hide();
        View focused=getCurrentFocus();if(focused!=null)focused.clearFocus();
        InputMethodManager input=(InputMethodManager)getSystemService(INPUT_METHOD_SERVICE);if(input!=null)input.hideSoftInputFromWindow(decor.getWindowToken(),0);
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);applyChartImmersive();rootLayout.requestApplyInsets();
    }
    private void applyChartImmersive(){
        if(!chartFullscreen)return;
        Window window=getWindow();window.addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        if(Build.VERSION.SDK_INT>=30){WindowInsetsController controller=window.getInsetsController();if(controller!=null){controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);controller.hide(WindowInsets.Type.systemBars()|WindowInsets.Type.ime());}}
        else window.getDecorView().setSystemUiVisibility(previousUiFlags|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }
    private void exitChartFullscreen(boolean closePage){
        if(!chartFullscreen)return;
        DevicePanel owner=chartPanel;chartFullscreen=false;chartPanel=null;chartMotorKey="";
        if(closePage&&owner!=null&&!owner.closed&&owner.pageReady)owner.web.evaluateJavascript("window.closeDetailChartFullscreen&&closeDetailChartFullscreen(false)",null);
        Window window=getWindow();
        if(previousFullscreenFlag)window.addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);else window.clearFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        if(Build.VERSION.SDK_INT>=28){WindowManager.LayoutParams attributes=window.getAttributes();attributes.layoutInDisplayCutoutMode=previousCutoutMode;window.setAttributes(attributes);}
        if(Build.VERSION.SDK_INT>=30){WindowInsetsController controller=window.getInsetsController();if(controller!=null){if(previousBarBehavior>=0)controller.setSystemBarsBehavior(previousBarBehavior);int hidden=WindowInsets.Type.systemBars()&~previousVisibleBars;if(previousVisibleBars!=0)controller.show(previousVisibleBars);if(hidden!=0)controller.hide(hidden);}}
        else window.getDecorView().setSystemUiVisibility(previousUiFlags);
        applyBarColors();
        if(getActionBar()!=null&&previousActionBarShowing)getActionBar().show();
        channelBar.setVisibility(previousChannelVisibility);setRequestedOrientation(previousOrientation);rootLayout.requestApplyInsets();
    }
    private void closeChartForDisconnectedPanel(DevicePanel panel){
        if(Looper.myLooper()!=Looper.getMainLooper()){ui.post(()->closeChartForDisconnectedPanel(panel));return;}
        if(chartFullscreen&&chartPanel==panel&&(panel.closed||chartSession!=panel.generation))exitChartFullscreen(true);
    }
    private void showHome(){backNavigationRequest++;exitChartFullscreen(true);selected=null;for(DevicePanel p:panels){p.cancelConfirm();p.detailKey="";p.web.evaluateJavascript("window.closeMotorDetail&&closeMotorDetail(false)",null);p.web.setVisibility(View.GONE);p.configureTelemetry();}home.setVisibility(View.VISIBLE);renderTabs();updateHome();}
    private void updateHome(){
        ui.removeCallbacks(homeUpdate);homeUpdatePending=false;
        if(!homeReady||selected!=null)return;
        JSONArray channels=new JSONArray();
        for(DevicePanel p:panels)try{
            JSONObject data=new JSONObject();data.put("slot",p.slot);data.put("name",p.deviceName);data.put("address",p.address);data.put("connected",p.ready);data.put("connecting",(p.gatt!=null||p.lanConnecting)&&!p.ready);data.put("canReconnect",(p.connectionMode.equals("wifi")?!p.networkIp.isEmpty():p.history.known())&&!p.ready&&p.gatt==null&&!p.lanConnecting&&!p.scanning&&p.pageReady);data.put("connectionMessage",p.connectionMessage);data.put("label",p.label);data.put("motors",p.snapshot);data.put("imuSupported",p.imuSupported);data.put("age",SystemClock.elapsedRealtime()-p.snapshotTime);channels.put(data);
        }catch(JSONException ignored){}
        home.evaluateJavascript("window.updateHome("+channels.toString()+")",null);
        publishReconnectStatus();
    }
    private class HomeBridge extends ThemeBridge {
        @JavascriptInterface public void exportConfig(){runOnUiThread(()->beginExport());}
        @JavascriptInterface public void importConfig(){runOnUiThread(()->beginImport());}
        @JavascriptInterface public void checkAppUpdate(){runOnUiThread(()->appUpdater.check());}
        @JavascriptInterface public void installLocalApk(){runOnUiThread(()->appUpdater.pickLocal());}
        @JavascriptInterface public void addChannel(){runOnUiThread(()->MainActivity.this.addChannel());}
        // 首页「应用设置」里的开发者模式：同样先弹风险确认，没有设备也能开关。
        @JavascriptInterface public boolean getDeveloperMode(){return developerMode;}
        @JavascriptInterface public void setDeveloperMode(boolean enabled){runOnUiThread(()->requestDeveloperMode(null,enabled));}
        @JavascriptInterface public void connectAll(){int epoch=connectionEpoch;runOnUiThread(()->{if(epoch!=connectionEpoch){publishReconnectStatus();return;}connectAllChannels();});}
        @JavascriptInterface public void openChannel(int slot){runOnUiThread(()->{for(DevicePanel p:panels)if(p.slot==slot){p.detailKey="";select(p);p.web.evaluateJavascript("showTab('motor');$('rosterPanel').scrollIntoView()",null);break;}});}
        @JavascriptInterface public void deleteMotor(int slot,String key){runOnUiThread(()->{
            if(configBusy){Toast.makeText(MainActivity.this,tr("请等待配置操作结束"),Toast.LENGTH_SHORT).show();return;}
            for(DevicePanel p:panels)if(p.slot==slot){
                JSONObject motor=null;
                for(int i=0;i<p.snapshot.length();i++){JSONObject candidate=p.snapshot.optJSONObject(i);if(candidate!=null&&key.equals(candidate.optString("key"))){motor=candidate;break;}}
                if(motor==null)return;
                int epoch=connectionEpoch;
                showThemed(dialogBuilder().setTitle("删除电机？")
                    .setMessage("设备 "+slot+" · "+I18n.raw(motor.optString("name"))+"\n电机 ID "+motor.optString("id")+" · 反馈 "+motor.optString("feedbackId")+"\n\n删除此电机的监控配置并停止持续查询。不会发送电机停机或失能指令。")
                    .setNegativeButton("取消",null).setPositiveButton("删除",(dialog,which)->{
                        if(configBusy||epoch!=connectionEpoch||!panels.contains(p)){Toast.makeText(MainActivity.this,tr("设备配置已变化，请重试"),Toast.LENGTH_SHORT).show();return;}
                        p.web.evaluateJavascript("window.dashboardDelete("+JSONObject.quote(key)+")",result->{
                            String message="删除未完成，请重试";
                            try{message=new JSONArray("["+result+"]").getString(0);}catch(JSONException ignored){}
                            Toast.makeText(MainActivity.this,tr(message),Toast.LENGTH_SHORT).show();
                        });
                    }),true);break;
            }
        });}
        @JavascriptInterface public void editMotor(int slot,String key){runOnUiThread(()->{
            if(configBusy){Toast.makeText(MainActivity.this,tr("请等待配置操作结束"),Toast.LENGTH_SHORT).show();return;}
            for(DevicePanel p:panels)if(p.slot==slot){p.detailKey="";select(p);p.web.evaluateJavascript("window.dashboardEdit("+JSONObject.quote(key)+")",null);break;}
        });}
        @JavascriptInterface public void openMotor(int slot,String key){runOnUiThread(()->{for(DevicePanel p:panels)if(p.slot==slot){p.detailKey=key;select(p);p.web.evaluateJavascript("window.dashboardOpen("+JSONObject.quote(key)+")",null);break;}});}
    }
    private void select(DevicePanel panel) {
        backNavigationRequest++;
        if(chartFullscreen&&(chartPanel!=panel||!chartMotorKey.equals(panel.detailKey)||chartSession!=panel.generation))exitChartFullscreen(true);
        for(DevicePanel p:panels)if(p!=panel)p.cancelConfirm();
        selected=panel;home.setVisibility(View.GONE);
        for(DevicePanel p:panels){p.web.setVisibility(p==panel?View.VISIBLE:View.GONE);p.configureTelemetry();}
        renderTabs();
    }
    // Native confirmation dialogs follow the app theme (light/dark, dark surface, accent, corner radius)
    // instead of the system's white Material dialog.
    // Titles, messages and button labels given as plain strings follow the interface language;
    // pass another CharSequence (for example a SpannableString) to show text exactly as given.
    AlertDialog.Builder dialogBuilder() {
        return new AlertDialog.Builder(this, darkTheme() ? android.R.style.Theme_Material_Dialog_Alert : android.R.style.Theme_Material_Light_Dialog_Alert) {
            @Override public AlertDialog.Builder setTitle(CharSequence text) { return super.setTitle(trText(text)); }
            @Override public AlertDialog.Builder setMessage(CharSequence text) { return super.setMessage(trText(text)); }
            @Override public AlertDialog.Builder setPositiveButton(CharSequence text, DialogInterface.OnClickListener listener) { return super.setPositiveButton(trText(text), listener); }
            @Override public AlertDialog.Builder setNegativeButton(CharSequence text, DialogInterface.OnClickListener listener) { return super.setNegativeButton(trText(text), listener); }
            @Override public AlertDialog.Builder setNeutralButton(CharSequence text, DialogInterface.OnClickListener listener) { return super.setNeutralButton(trText(text), listener); }
        };
    }
    AlertDialog showThemed(AlertDialog.Builder builder, boolean destructive) {
        AlertDialog dialog = builder.create();
        dialog.setOnShowListener(d -> styleDialog(dialog, destructive));
        dialog.show();
        return dialog;
    }
    private void styleDialog(AlertDialog dialog, boolean destructive) {
        boolean dark = darkTheme();
        String radius = ThemeColors.appearanceValue(themeAppearance, "radius");
        int corner = "compact".equals(radius) ? 12 : "round".equals(radius) ? 28 : 20;
        GradientDrawable background = new GradientDrawable();
        background.setColor(dark ? 0xFF000000 | ThemeColors.darkRaised(themeAppearance, themeAccent) : Color.WHITE);
        background.setCornerRadius(dp(corner));
        Window window = dialog.getWindow();
        if (window != null) window.setBackgroundDrawable(new InsetDrawable(background, dp(24), dp(16), dp(24), dp(16)));
        int ink = dark ? Color.WHITE : Color.rgb(28, 28, 30);
        int muted = dark ? Color.rgb(174, 174, 178) : Color.rgb(80, 80, 91);
        int titleId = getResources().getIdentifier("alertTitle", "id", "android");
        View title = titleId != 0 ? dialog.findViewById(titleId) : null;
        if (title instanceof TextView) ((TextView) title).setTextColor(ink);
        View message = dialog.findViewById(android.R.id.message);
        if (message instanceof TextView) ((TextView) message).setTextColor(muted);
        int danger = dark ? Color.rgb(255, 69, 58) : Color.rgb(215, 0, 21);
        Button positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        if (positive != null) { positive.setTextColor(destructive ? danger : accentColor()); positive.setAllCaps(false); }
        Button negative = dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
        if (negative != null) { negative.setTextColor(accentColor()); negative.setAllCaps(false); }
    }
    private int dp(int value) {
        return Math.round(getResources().getDisplayMetrics().density * value);
    }
    private Button channelButton(String label, boolean active) {
        Button button = new Button(this);
        button.setText(tr(label));
        button.setAllCaps(false);
        button.setTextSize(13);
        button.setGravity(Gravity.CENTER);
        button.setIncludeFontPadding(false);
        button.setMinWidth(dp(56));
        button.setMinimumWidth(dp(56));
        button.setMinHeight(dp(44));
        button.setMinimumHeight(dp(44));
        button.setPadding(dp(12), dp(4), dp(12), dp(4));
        button.setStateListAnimator(null);
        button.setSelected(active);
        int secondary = darkTheme() ? Color.rgb(174,174,178) : Color.rgb(80,80,91);
        button.setTextColor(active ? accentColor() : secondary);
        GradientDrawable shape = new GradientDrawable();
        int selectedColor = raisedColor();
        // Under glass the tabs sit on translucent plates over the tinted strip, only as clear
        // as their text colours allow (as readable as on the plain bar, up to 4.5:1).
        int[] bar = glassBarColors();
        int fill = active ? selectedColor : surfaceColor();
        if (bar.length > 0) {
            int[] colors = new int[bar.length];
            for (int i = 0; i < bar.length; i++) colors[i] = bar[i] & 0xFFFFFF;
            double alpha = ThemeColors.plateAlpha(new int[]{secondary & 0xFFFFFF, accentColor() & 0xFFFFFF}, fill & 0xFFFFFF, colors, active ? 0.6 : 0.3);
            fill = (fill & 0xFFFFFF) | ((int) Math.round(alpha * 255) << 24);
        }
        shape.setColor(fill);
        shape.setCornerRadius(dp(13));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x19000000 | (accentColor() & 0xFFFFFF)), shape, null));
        return button;
    }
    private void renderTabs() {
        if(tabs==null)return;
        if(chartFullscreen)channelBar.setVisibility(View.GONE);
        tabs.setVisibility(selected!=null&&!selected.detailKey.isEmpty()?View.GONE:View.VISIBLE);
        tabs.removeAllViews();
        Button overview=channelButton("首页",selected==null);overview.setOnClickListener(v->showHome());tabs.addView(overview);
        for(DevicePanel p:panels) {
            String suffix=p.address.isEmpty()?"": " · " + p.address.substring(Math.max(0,p.address.length()-5));
            Button tab=channelButton("设备 "+p.slot+suffix+"\n"+p.label,p==selected);
            tab.setOnClickListener(v->select(p));
            tab.setOnLongClickListener(v->{
                if(configBusy){Toast.makeText(this,tr("请等待配置操作结束"),Toast.LENGTH_SHORT).show();return true;}
                if(firmwareTarget.owns(p)){Toast.makeText(this,tr("该设备正在升级固件，请等待结果"),Toast.LENGTH_SHORT).show();return true;}
                showThemed(dialogBuilder().setTitle("关闭设备 "+p.slot).setMessage("断开该设备并清除本次监控记录？其他设备继续连接。")
                    .setPositiveButton("关闭",(d,w)->{
                        if(permissionPanel==p)permissionPanel=null;
                        if(manualResumePanel==p)manualResumePanel=null;
                        finishReconnectAttempt(p,false,"设备已移除");p.clearReconnectHistory();
                        p.shutdown();content.removeView(p.web);panels.remove(p);
                        if(panels.isEmpty())createChannel(1);saveChannels();updateScreenHold();showHome();
                    }).setNegativeButton("取消",null),true);return true;
            });
            tabs.addView(tab,new LinearLayout.LayoutParams(-2,-2));
        }
        add=channelButton("＋ 添加设备",false);add.setTextColor(accentColor());
        add.setEnabled(panels.size()<MAX_CHANNELS);add.setAlpha(add.isEnabled()?1f:.45f);add.setOnClickListener(v->addChannel());if(selected!=null)tabs.addView(add);updateHome();
    }
    private boolean reconnectBusy(){return reconnectGate.pending()||reconnectLaunching||!reconnectAttempts.isEmpty();}
    private void publishReconnectStatus(){
        if(!homeReady)return;
        try{JSONObject status=new JSONObject().put("busy",reconnectBusy()).put("message",reconnectMessage);home.evaluateJavascript("window.reconnectStatus&&window.reconnectStatus("+status+")",null);}catch(JSONException ignored){}
    }
    private List<ReconnectHistory.Channel> reconnectChannels(){
        List<ReconnectHistory.Channel> result=new ArrayList<>();
        for(DevicePanel p:panels)result.add(new ReconnectHistory.Channel(p.slot,p.connectionMode.equals("wifi")?(!p.networkIp.isEmpty()?p.networkAddress:""):p.history.address(),p.gatt==null&&p.lan==null?"":p.address,p.ready,p.gatt!=null||p.lanConnecting||p.scanning,p.pageReady,p.closed));
        return result;
    }
    private boolean connectionPermission(){return Build.VERSION.SDK_INT<31||checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)==PackageManager.PERMISSION_GRANTED;}
    private BluetoothAdapter bluetoothAdapter(){BluetoothManager manager=(BluetoothManager)getSystemService(BLUETOOTH_SERVICE);return manager==null?null:manager.getAdapter();}
    private void connectAllChannels(){
        if(!foreground||selected!=null){reconnectMessage="请在首页连接设备";publishReconnectStatus();return;}
        if(configBusy){reconnectMessage="配置处理中，请稍后连接";publishReconnectStatus();return;}
        if(reconnectBusy()){publishReconnectStatus();return;}
        if(permissionPanel!=null||manualResumePanel!=null||manualPermissionWaiting||manualEnableWaiting||reconnectGate.prompting()){reconnectMessage="请先完成当前的蓝牙权限操作";publishReconnectStatus();return;}
        reconnectResults.clear();reconnectSucceeded=reconnectFailed=0;
        boolean eligible=false;
        for(ReconnectHistory.Choice choice:ReconnectHistory.plan(reconnectChannels()))if(choice.kind==ReconnectHistory.CONNECT)eligible=true;
        if(!eligible){summarizeReconnectPlan();return;}
        if(!reconnectGate.begin()){publishReconnectStatus();return;}
        reconnectMessage="正在准备连接各设备上次成功连接的分析仪…";publishReconnectStatus();resumeReconnect();
    }
    private void resumeReconnect(){
        if(!reconnectGate.canStart())return;
        if(configBusy||selected!=null){cancelReconnect("连接已取消，请返回首页后重试");return;}
        boolean needsBle=false;
        for(ReconnectHistory.Choice choice:ReconnectHistory.plan(reconnectChannels()))if(choice.kind==ReconnectHistory.CONNECT)
            for(DevicePanel p:panels)if(p.slot==choice.channel.slot&&p.connectionMode.equals("ble"))needsBle=true;
        BluetoothAdapter adapter=null;
        if(needsBle){
            if(!connectionPermission()){
                reconnectGate.prompt(ReconnectHistory.Gate.PERMISSION);reconnectMessage="请允许附近设备权限，以连接已保存的设备";publishReconnectStatus();
                try{requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT},RECONNECT_PERMISSION);}catch(Exception e){reconnectGate.result(ReconnectHistory.Gate.PERMISSION,false);cancelReconnect("无法申请蓝牙权限，请在系统设置允许");}return;
            }
            adapter=bluetoothAdapter();if(adapter==null){cancelReconnect("这台手机不支持蓝牙");return;}
            try{if(!adapter.isEnabled()){
                reconnectGate.prompt(ReconnectHistory.Gate.ENABLE);reconnectMessage="请开启蓝牙，开启后将继续连接";publishReconnectStatus();
                try{startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE),RECONNECT_ENABLE);}catch(Exception e){reconnectGate.result(ReconnectHistory.Gate.ENABLE,false);cancelReconnect("无法开启蓝牙，请在系统设置开启后重试");}return;
            }}catch(SecurityException e){cancelReconnect("蓝牙权限已失效，请重新授权后连接");return;}
        }
        reconnectLaunching=true;reconnectGate.finish();
        for(ReconnectHistory.Choice choice:ReconnectHistory.plan(reconnectChannels())){
            DevicePanel p=null;for(DevicePanel candidate:panels)if(candidate.slot==choice.channel.slot){p=candidate;break;}
            if(p==null)continue;
            if(choice.kind!=ReconnectHistory.CONNECT){recordReconnectSkip(p,choice);continue;}
            if(p.connectionMode.equals("wifi")){p.connectLan(p.networkIp);if(p.lanConnecting)reconnectAttempts.add(p);else{reconnectFailed++;reconnectResults.put(p.slot,"局域网连接未发起，请检查配网信息");}continue;}
            try{BluetoothDevice device=adapter.getRemoteDevice(choice.channel.successAddress);p.startConnection(device,choice.channel.successAddress,p.history.name(),true);}
            catch(Exception e){reconnectFailed++;p.connectionMessage="无法连接保存的设备："+e.getMessage();reconnectResults.put(p.slot,p.connectionMessage);}
        }
        reconnectLaunching=false;finishReconnectSummary();updateHome();
    }
    private void summarizeReconnectPlan(){
        for(ReconnectHistory.Choice choice:ReconnectHistory.plan(reconnectChannels()))for(DevicePanel p:panels)if(p.slot==choice.channel.slot)recordReconnectSkip(p,choice);
        finishReconnectSummary();updateHome();
    }
    private void recordReconnectSkip(DevicePanel p,ReconnectHistory.Choice choice){
        String reason=choice.kind==ReconnectHistory.READY?"已连接":choice.kind==ReconnectHistory.ACTIVE?"正在连接或扫描，已跳过":choice.kind==ReconnectHistory.LOADING?"页面载入中，请稍后重试":choice.kind==ReconnectHistory.DUPLICATE?"分析仪已由设备 "+choice.owner+" 连接，本设备已跳过":choice.kind==ReconnectHistory.NO_HISTORY?"无成功连接记录，请手动连接一次":"设备已关闭";
        reconnectResults.put(p.slot,reason);
        // A batch skip must not reset an existing connection or its query UI.
        if(choice.kind!=ReconnectHistory.READY&&choice.kind!=ReconnectHistory.ACTIVE)p.connectionMessage=reason;
    }
    private void finishReconnectAttempt(DevicePanel p,boolean success,String reason){
        if(!reconnectAttempts.remove(p))return;
        if(success)reconnectSucceeded++;else reconnectFailed++;
        reconnectResults.put(p.slot,reason);finishReconnectSummary();publishReconnectStatus();
    }
    private void finishReconnectSummary(){
        StringBuilder result=new StringBuilder();
        if(!reconnectAttempts.isEmpty())result.append("正在连接 ").append(reconnectAttempts.size()).append(" 个设备…");
        else result.append("连接完成：成功 ").append(reconnectSucceeded).append("，失败 ").append(reconnectFailed);
        for(Map.Entry<Integer,String> row:reconnectResults.entrySet())result.append("；设备 ").append(row.getKey()).append("：").append(row.getValue());
        reconnectMessage=result.toString();publishReconnectStatus();
    }
    private void cancelReconnect(String reason){reconnectGate.cancel();reconnectLaunching=false;reconnectAttempts.clear();reconnectMessage=reason;publishReconnectStatus();}
    @Override protected void onStart(){super.onStart();foreground=true;exportPicker.returned();reconnectGate.foreground();}
    @Override protected void onResume(){super.onResume();if(foreground){DevicePanel p=manualResumePanel;manualResumePanel=null;if(p!=null&&panels.contains(p)&&!p.closed)p.beginScan();resumeReconnect();}}
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results){
        super.onRequestPermissionsResult(request,permissions,results);
        if(request==RECONNECT_PERMISSION){if(!reconnectGate.waiting(ReconnectHistory.Gate.PERMISSION)){publishReconnectStatus();return;}boolean accepted=connectionPermission();if(reconnectGate.result(ReconnectHistory.Gate.PERMISSION,accepted)){if(foreground)resumeReconnect();}else cancelReconnect(accepted?"连接请求已取消，请点击连接重试":"未获得蓝牙连接权限，请在系统设置允许后重试");return;}
        if(request==HOST_WIFI_PERMISSION){
            hostWifiPermissionWaiting=false;
            if(hostWifiPanels.isEmpty())return;
            if(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED)startHostWifiScan();
            else finishHostWifi(null,"需要“精确位置”权限才能用手机扫描 Wi-Fi；可在系统设置允许，或在下方手动输入 Wi-Fi 名称");
            return;
        }
        if(request!=RequestCodes.BLE_PERMISSION)return;
        manualPermissionWaiting=false;
        DevicePanel p=permissionPanel;permissionPanel=null;
        if(p!=null&&panels.contains(p)){if(p.permissions()){if(foreground)p.beginScan();else manualResumePanel=p;}else p.error("需要附近设备权限，请在系统设置允许");}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(appUpdater.onActivityResult(request,result,data))return;
        if(request==RECONNECT_ENABLE){if(!reconnectGate.waiting(ReconnectHistory.Gate.ENABLE)){publishReconnectStatus();return;}if(reconnectGate.result(ReconnectHistory.Gate.ENABLE,result==RESULT_OK)){if(foreground)resumeReconnect();}else cancelReconnect("已取消开启蓝牙或连接请求，点击连接可重试");return;}
        if(request==FIRMWARE_PICK){int operation=firmwarePickOperation;firmwarePickOperation=0;firmwarePicked(operation,result==RESULT_OK&&data!=null?data.getData():null);return;}
        if(request==EXPORT_CONFIG)exportPicker.closed();
        if(request==EXPORT_CONFIG||request==IMPORT_CONFIG){
            if(result!=RESULT_OK||data==null||data.getData()==null){configGeneration++;exportText=null;configNotice("已取消，当前配置未改变",false);return;}
            if(request==EXPORT_CONFIG)writeExport(data.getData());else readImport(data.getData());return;
        }
        if(request!=RequestCodes.BLE_ENABLE)return;
        manualEnableWaiting=false;DevicePanel p=permissionPanel;permissionPanel=null;
        if(result==RESULT_OK&&p!=null&&panels.contains(p)){if(foreground)p.beginScan();else manualResumePanel=p;}
    }
    @Override protected void onStop(){
        for(DevicePanel p:panels)p.cancelConfirm();
        if(developerDialog!=null)developerDialog.dismiss();
        exitChartFullscreen(true);
        foreground=false;connectionEpoch++;reconnectGate.background();
        if(!reconnectGate.pending())cancelReconnect("App 已进入后台，请点击连接重试");
        if(!manualPermissionWaiting&&!manualEnableWaiting){permissionPanel=null;manualResumePanel=null;}
        if(!hostWifiPermissionWaiting)finishHostWifi(null,"App 已进入后台，Wi-Fi 扫描已取消");
        super.onStop();
        // Every timer below keeps this absence's number; coming back voids it.
        final int away=exportPicker.leave();final boolean picker=exportPicker.open();
        for(DevicePanel p:panels){
            // Saving an exported config opens the system file picker over this
            // Activity; keep the links (motor control is released) unless the
            // user leaves the picker for somewhere else. Export is refused
            // during Wi-Fi setup, and this grace takes priority over it.
            if(picker){int session=p.generation;p.releaseMotor("正在保存配置，已退出接管");ui.postDelayed(()->{if(!foreground&&session==p.generation&&exportPicker.holds(away)){p.disconnectDevice();p.state("idle","App 已进入后台，请重新连接");}},EXPORT_PICKER_GRACE_MS);}
            else if(p.networkBusy()){int session=p.generation;ui.postDelayed(()->{if(!foreground&&session==p.generation&&exportPicker.away(away)){p.disconnectDevice();p.state("idle","配网界面已关闭，请重新连接");}},65000);}
            else{p.disconnectDevice();p.state("idle","App 已进入后台，请重新连接");}
        }
        updateScreenHold();
    }
    @Override protected void onDestroy(){
        exitChartFullscreen(false);
        foreground=false;cancelReconnect("连接已取消");permissionPanel=manualResumePanel=null;
        hostWifiPermissionWaiting=false;finishHostWifi(null,"Wi-Fi 扫描已取消");
        if(Build.VERSION.SDK_INT>=33&&modernBackCallback!=null){ModernBack.unregister(this,modernBackCallback);modernBackCallback=null;}
        for(DevicePanel p:panels)p.shutdown();panels.clear();configGeneration++;ui.removeCallbacksAndMessages(null);homeReady=false;appUpdater.close();home.removeJavascriptInterface("HomeAndroid");home.destroy();FirmwareOta ota=firmwareOta;if(ota!=null)ota.cancel();super.onDestroy();
    }
    private void requestHostWifiScan(DevicePanel panel){
        if(!panels.contains(panel)||panel.closed)return;
        hostWifiPanels.add(panel);panel.emit("hostWifiScan",panel.obj("scanning",true));
        if(hostWifiReceiver!=null||hostWifiPermissionWaiting)return; // the running scan answers this panel too
        // getScanResults()/startScan() still need precise location on Android 13+;
        // Android 12+ ignores a FINE request that does not also ask for COARSE.
        if(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)!=PackageManager.PERMISSION_GRANTED){
            hostWifiPermissionWaiting=true;
            try{requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION},HOST_WIFI_PERMISSION);}
            catch(Exception e){hostWifiPermissionWaiting=false;finishHostWifi(null,"无法申请位置权限；请在系统设置允许，或手动输入 Wi-Fi 名称");}
            return;
        }
        startHostWifiScan();
    }
    private void startHostWifiScan(){
        WifiManager wifi=(WifiManager)getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        if(wifi==null){finishHostWifi(null,"这台手机不支持 Wi-Fi；请手动输入 Wi-Fi 名称");return;}
        if(!wifi.isWifiEnabled()&&!wifi.isScanAlwaysAvailable()){finishHostWifi(null,"请先打开手机 Wi-Fi，再扫描附近网络");return;}
        LocationManager lm=(LocationManager)getSystemService(LOCATION_SERVICE);
        boolean located=lm==null||(Build.VERSION.SDK_INT>=28?lm.isLocationEnabled():lm.isProviderEnabled(LocationManager.GPS_PROVIDER)||lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER));
        if(!located){
            finishHostWifi(null,"Android 扫描 Wi-Fi 需要开启系统定位；开启后请重新扫描");
            try{startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS));}catch(Exception ignored){}
            return;
        }
        int token=++hostWifiGeneration;
        hostWifiReceiver=new BroadcastReceiver(){@Override public void onReceive(Context context,Intent intent){if(token==hostWifiGeneration)deliverHostWifi(wifi);}};
        // SCAN_RESULTS_AVAILABLE_ACTION is a protected system broadcast.
        registerReceiver(hostWifiReceiver,new IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION));
        boolean started;
        try{started=wifi.startScan();}catch(SecurityException e){started=false;}
        // Android throttles foreground scans to 4 per 2 minutes; when refused,
        // the most recent system scan results are still listed.
        if(!started){deliverHostWifi(wifi);return;}
        ui.postDelayed(()->{if(token==hostWifiGeneration&&hostWifiReceiver!=null)deliverHostWifi(wifi);},10000);
    }
    private void deliverHostWifi(WifiManager wifi){
        List<android.net.wifi.ScanResult> results;
        try{results=wifi.getScanResults();}
        catch(SecurityException e){finishHostWifi(null,"需要“精确位置”权限才能用手机扫描 Wi-Fi；请在系统设置允许");return;}
        List<HostWifi.Row> rows=new ArrayList<>();
        if(results!=null)for(android.net.wifi.ScanResult r:results)rows.add(new HostWifi.Row(r.SSID,r.level,HostWifi.secure(r.capabilities),HostWifi.channelFromMhz(r.frequency)));
        JSONArray out=new JSONArray();
        try{for(HostWifi.Row row:HostWifi.merge(rows)){JSONObject item=new JSONObject();item.put("ssid",row.ssid);item.put("rssi",row.rssi);item.put("secure",row.secure);item.put("channel",row.channel);out.put(item);}}
        catch(JSONException e){finishHostWifi(null,"Wi-Fi 列表格式错误，请重试");return;}
        finishHostWifi(out,null);
    }
    private void finishHostWifi(JSONArray rows,String error){
        hostWifiGeneration++;
        if(hostWifiReceiver!=null){try{unregisterReceiver(hostWifiReceiver);}catch(Exception ignored){}hostWifiReceiver=null;}
        List<DevicePanel> waiting=new ArrayList<>(hostWifiPanels);hostWifiPanels.clear();
        for(DevicePanel p:waiting)if(panels.contains(p)&&!p.closed)p.emit("hostWifiScan",error==null?p.obj("scanning",false,"rows",rows):p.obj("scanning",false,"error",error));
    }
    private static final String DEVELOPER_WARNING=
        "开发者模式允许通过无线 CAN 分析仪向电机发送使能、位置 / 速度 / 力矩 / 电流给定等控制指令，电机可能突然转动。\n\n"+
        "· 请先固定好电机和负载，远离人员，并确保可以随时切断电机电源。\n"+
        "· 错误的型号、ID、量程或给定值可能损坏电机、驱动器或机械结构。\n"+
        "· 断开连接、App 进入后台或页面无响应时，App 会发送停止 / 失能指令；设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。"+
        "无线链路和 CAN 总线故障仍可能导致停止指令延迟或无法送达，不能替代急停开关。\n"+
        "· 大疆电机按 4 个一组发送，同组其他电机的给定会被置零。\n\n"+
        "确认已了解以上风险并自行承担责任后再开启。App 每次启动时开发者模式都会自动关闭。";
    private AlertDialog developerDialog;
    private void requestDeveloperMode(DevicePanel from,boolean enabled){
        if(!enabled||developerMode){setDeveloperMode(enabled);return;}
        if(developerDialog!=null)return;
        if(!foreground||isFinishing()||isDestroyed()||selected!=from||(from!=null&&from.closed)){setDeveloperMode(false);return;}
        boolean[] accepted={false};
        AlertDialog dialog=dialogBuilder().setTitle("开启开发者模式").setMessage(DEVELOPER_WARNING)
            .setPositiveButton("我已了解风险，开启",(d,w)->accepted[0]=true)
            .setNegativeButton("取消",null).create();
        dialog.setOnDismissListener(d->{if(developerDialog==dialog)developerDialog=null;setDeveloperMode(accepted[0]&&foreground);});
        developerDialog=dialog;
        try{dialog.show();styleDialog(dialog,true);}catch(RuntimeException e){developerDialog=null;setDeveloperMode(false);}
    }
    private void setDeveloperMode(boolean enabled){
        developerMode=enabled;
        for(DevicePanel p:panels)p.developerModeChanged(enabled);
        publishHomeDeveloperMode();
        if(enabled)Toast.makeText(this,tr("开发者模式已开启：可在电机详情页「开发者模式」标签控制电机"),Toast.LENGTH_SHORT).show();
    }
    private void publishHomeDeveloperMode(){if(homeReady)home.evaluateJavascript("window.homeDeveloperMode&&homeDeveloperMode("+developerMode+")",null);}
    void appUpdateNotice(String message,boolean busy){
        if(homeReady)home.evaluateJavascript("window.appUpdateStatus&&window.appUpdateStatus("+JSONObject.quote(message)+","+busy+")",null);
    }
    private void configNotice(String message,boolean busy){
        configMessage=message;configBusy=busy;
        if(homeReady)home.evaluateJavascript("window.configStatus("+JSONObject.quote(message)+","+busy+")",null);
    }
    private boolean devicesDisconnected(){for(DevicePanel p:panels)if(p.gatt!=null||p.lan!=null||p.lanConnecting||p.ready)return false;return true;}
    private void beginExport(){
        if(configBusy)return;
        for(DevicePanel p:panels)if(!p.pageReady){configNotice("设备仍在载入，请稍后重试",false);return;}
        // Wi-Fi setup keeps its own background timer; an export picker on top
        // of it would race that timer, so finish the setup first.
        for(DevicePanel p:panels)if(p.networkBusy()){configNotice("请先完成 Wi-Fi 配置",false);return;}
        configNotice("正在收集所有设备配置…",true);final int operation=++configGeneration;
        ui.postDelayed(()->{if(operation==configGeneration&&configBusy&&exportText==null){configGeneration++;configNotice("读取配置超时，请重试",false);}},10000);
        collectExport(new ArrayList<>(panels),0,new JSONArray(),operation);
    }
    private void collectExport(ArrayList<DevicePanel> source,int index,JSONArray configs,int operation){
        if(operation!=configGeneration)return;
        if(index==source.size()){
            try{
                JSONObject backup=new JSONObject();backup.put("format","can-scope-config");backup.put("version",1);backup.put("exportedAt",java.time.Instant.now().toString());backup.put("channels",configs);exportText=backup.toString(2);
                Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/json");
                intent.putExtra(Intent.EXTRA_TITLE,"CAN-Scope-config-"+java.time.LocalDate.now()+".json");exportPicker.opened();startActivityForResult(intent,EXPORT_CONFIG);configNotice("请选择配置文件保存位置",true);
            }catch(Exception e){exportText=null;exportPicker.closed();configNotice("无法导出："+e.getMessage(),false);}return;
        }
        DevicePanel p=source.get(index);
        // Selected metadata may describe a failed attempt. Only the separate
        // confirmed/imported history can become the portable reconnect target.
        String success=p.history.known()?","+p.obj("address",p.history.address(),"name",p.history.name()).toString():"";
        String expression="JSON.stringify((()=>{try{return {ok:true,data:ConfigIO.exportChannel("+p.slot+","+JSONObject.quote(p.deviceName)+","+JSONObject.quote(p.address)+success+")}}catch(e){return {ok:false,error:e.message}}})())";
        p.web.evaluateJavascript(expression,result->{
            if(operation!=configGeneration)return;
            try{JSONObject reply=jsResult(result);if(!reply.getBoolean("ok"))throw new IOException(reply.optString("error"));configs.put(reply.getJSONObject("data"));collectExport(source,index+1,configs,operation);}
            catch(Exception e){configGeneration++;configNotice("导出失败："+e.getMessage(),false);}
        });
    }
    private static JSONObject jsResult(String result)throws JSONException{
        Object value=new JSONTokener(result==null?"null":result).nextValue();
        if(!(value instanceof String))throw new JSONException("页面未返回有效配置");return new JSONObject((String)value);
    }
    private void writeExport(Uri uri){
        final String text=exportText;exportText=null;final int operation=++configGeneration;
        if(text==null){configNotice("导出操作已中断，请重新导出",false);return;}
        configNotice("正在保存配置文件…",true);
        new Thread(()->{String message;
            try(OutputStream out=getContentResolver().openOutputStream(uri,"wt")){
                if(out==null)throw new IOException("无法打开保存位置");out.write(text.getBytes(StandardCharsets.UTF_8));out.flush();message="配置已导出。可将 JSON 文件复制到其他手机导入。";
            }catch(Exception e){message="保存失败，目标文件可能不完整，请重新导出："+e.getMessage();}
            final String status=message;runOnUiThread(()->{if(operation==configGeneration)configNotice(status,false);});
        },"config-export").start();
    }
    private String firmwareBlocker(DevicePanel p){
        if(firmwareTarget.busy()){DevicePanel owner=firmwareTarget.owner();return owner==p?"该设备正在升级固件，请等待结果":"设备 "+(owner==null?"":owner.slot)+" 正在升级固件，请等待结果";}
        if(configBusy)return "请等待配置操作结束";
        if(!p.connectionMode.equals("wifi")||!p.ready||p.lan==null)return "请先通过 Wi-Fi 连接要升级的分析仪（蓝牙不支持固件升级）";
        return null;
    }
    private void firmwareEnd(int operation,DevicePanel p,String message){
        if(!firmwareTarget.release(operation))return;
        if(panels.contains(p))p.firmwareStatus("otaResult",message,false,false,null);
    }
    private void requestFirmware(DevicePanel p){
        if(!panels.contains(p)||!foreground)return;
        String blocked=firmwareBlocker(p);if(blocked!=null){p.firmwareStatus("otaResult",blocked,false,false,null);return;}
        // Pin the target now: the picker can stop this Activity, and onStop
        // closes the data session before the result comes back.
        int operation=firmwareTarget.reserve(p,p.networkIp);
        if(operation==0){p.firmwareStatus("otaResult","已有固件升级任务，请等待结果",false,false,null);return;}
        firmwarePickOperation=operation;
        try{
            Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
            intent.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"application/octet-stream","application/macbinary","application/x-binary","*/*"});
            startActivityForResult(intent,FIRMWARE_PICK);
            p.firmwareStatus("otaProgress","请选择 can_scope_v2mini.bin（目标 "+p.networkIp+"）",true,false,null);
        }catch(Exception e){firmwarePickOperation=0;firmwareEnd(operation,p,"无法打开文件选择器："+e.getMessage());}
    }
    private String displayName(Uri uri){
        try(android.database.Cursor c=getContentResolver().query(uri,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst()&&!c.isNull(0))return c.getString(0);
        }catch(Exception ignored){}
        String last=uri.getLastPathSegment();return last==null?"固件文件":last;
    }
    private void firmwarePicked(int operation,Uri uri){
        if(!firmwareTarget.current(operation,FirmwareTarget.Phase.PICKING))return;
        DevicePanel p=firmwareTarget.owner();String ip=firmwareTarget.ip();
        if(!panels.contains(p)){firmwareTarget.release(operation);return;}
        if(uri==null){firmwareEnd(operation,p,"已取消，未选择固件");return;}
        firmwareTarget.advance(operation,FirmwareTarget.Phase.PICKING,FirmwareTarget.Phase.CHECKING);
        // The picker may have closed the data session; if it is still open,
        // it proves the target is reachable and must not be disturbed by a probe.
        boolean linked=p.ready&&p.lan!=null&&p.connectionMode.equals("wifi")&&ip.equals(p.networkIp);
        p.firmwareStatus("otaProgress",linked?"正在检查固件文件…":"正在检查固件文件，并重新连接 "+ip+"…",true,false,null);
        new Thread(()->{
            String name=displayName(uri);FirmwareOta.Image image;
            try(InputStream in=getContentResolver().openInputStream(uri)){
                if(in==null)throw new IOException("无法读取文件");
                image=FirmwareOta.validate(FirmwareOta.readLimited(in));
            }catch(Exception e){
                String message=e instanceof IllegalArgumentException?e.getMessage():"无法读取固件："+e.getMessage();
                runOnUiThread(()->firmwareEnd(operation,p,message));return;
            }
            String running="";
            if(!linked)try{
                // Rebuild contact with the pinned target: a read-only OTA
                // session returns the running build and changes nothing.
                running=FirmwareOta.hex(new FirmwareOta(target->LanNetwork.socket(this,target)).probe(ip));
            }catch(Exception e){
                String detail=e.getMessage()==null||e.getMessage().trim().isEmpty()?LanTransport.failureMessage(e):e.getMessage();
                runOnUiThread(()->firmwareEnd(operation,p,"无法重新连接 "+ip+"，设备未改动："+detail));return;
            }
            String build=running;
            runOnUiThread(()->confirmFirmware(operation,p,ip,name,image,build));
        },"firmware-read").start();
    }
    private void confirmFirmware(int operation,DevicePanel p,String ip,String name,FirmwareOta.Image image,String running){
        if(!firmwareTarget.advance(operation,FirmwareTarget.Phase.CHECKING,FirmwareTarget.Phase.CONFIRMING))return;
        if(!panels.contains(p)){firmwareTarget.release(operation);return;}
        // Each line is translated on its own: the running build is only known after a reconnect,
        // and the file name keeps its spelling (raw) in every language.
        String current=running.isEmpty()?"":"\n"+trLine("当前构建："+running.substring(0,16)+"…")+(running.equals(image.build)?trLine("（与所选固件相同，不会重复写入）"):"");
        String message=trLine("将 "+I18n.raw(name)+" 安装到设备 "+p.slot+"（"+ip+"）？")
            +"\n\n"+trLine("版本："+(image.version.isEmpty()?"未知":image.version))
            +"\n"+trLine("构建 SHA："+image.build.substring(0,16)+"…")+current
            +"\n"+trLine("大小："+image.bytes.length+" 字节")
            +"\n\n"+trLine("采集会断开。传输期间请保持 App 在前台、手机与设备在同一 Wi-Fi；提交启动切换后会重新连接并核对完整构建标识。");
        Runnable cancel=()->firmwareEnd(operation,p,"已取消，设备未改动");
        p.firmwareStatus("otaProgress","请确认升级",true,false,null);
        showThemed(dialogBuilder().setTitle("Wi-Fi 固件升级").setMessage(message)
            .setNegativeButton("取消",(d,w)->cancel.run()).setOnCancelListener(d->cancel.run())
            .setPositiveButton("开始升级",(d,w)->{
                if(!firmwareTarget.current(operation,FirmwareTarget.Phase.CONFIRMING))return;
                if(!panels.contains(p)){firmwareTarget.release(operation);return;}
                if(configBusy){firmwareEnd(operation,p,"请等待配置操作结束");return;}
                // The owner may only still hold the pinned Wi-Fi session; anything else changed the target.
                if((p.ready||p.lanConnecting||p.gatt!=null)&&!(p.connectionMode.equals("wifi")&&ip.equals(p.networkIp))){firmwareEnd(operation,p,"设备连接已变化，请重新选择固件");return;}
                if(!firmwareTarget.advance(operation,FirmwareTarget.Phase.CONFIRMING,FirmwareTarget.Phase.RUNNING))return;
                startFirmware(operation,p,ip,image);
            }),false);
    }
    private void startFirmware(int operation,DevicePanel p,String ip,FirmwareOta.Image image){
        FirmwareOta ota=new FirmwareOta(target->LanNetwork.socket(this,target));
        firmwareOta=ota;
        updateScreenHold();
        // The OTA session replaces the data session; the device serves one at a time.
        p.disconnectDevice();p.state("idle","已暂停采集，正在通过 Wi-Fi 升级固件");
        p.firmwareStatus("otaProgress","镜像预检通过，已暂停采集",true,false,null);
        new Thread(()->{
            FirmwareOta.Result result=ota.install(ip,image,(phase,message,percent)->runOnUiThread(()->{
                if(firmwareTarget.current(operation)&&panels.contains(p))p.firmwareStatus("otaProgress",message,true,false,phase,percent);
            }));
            runOnUiThread(()->{
                if(firmwareOta==ota)firmwareOta=null;
                updateScreenHold();
                if(!firmwareTarget.release(operation))return;
                if(!panels.contains(p))return;
                p.firmwareStatus("otaResult",result.message+(result.ok()?"。可重新连接继续采集":""),false,result.ok(),result);
                p.state("idle",result.ok()?"固件升级完成，请重新连接":"固件升级未确认完成，请重新连接核对");
            });
        },"firmware-ota").start();
    }
    private void beginImport(){
        if(configBusy)return;
        if(firmwareTarget.busy()){configNotice("固件升级进行中，请等待结果后再导入配置",false);return;}
        if(!devicesDisconnected()){configNotice("请先断开所有设备连接，再导入配置",false);return;}
        try{configGeneration++;configNotice("请选择 CAN Scope JSON 配置文件",true);Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");startActivityForResult(intent,IMPORT_CONFIG);}
        catch(Exception e){configNotice("无法打开文件选择器："+e.getMessage(),false);}
    }
    private void readImport(Uri uri){
        final int operation=++configGeneration;configNotice("正在检查配置文件…",true);
        new Thread(()->{
            try(InputStream in=getContentResolver().openInputStream(uri);ByteArrayOutputStream out=new ByteArrayOutputStream()){
                if(in==null)throw new IOException("无法读取文件");byte[] buf=new byte[8192];int count;
                while((count=in.read(buf))!=-1){if(out.size()+count>MAX_CONFIG_BYTES)throw new IOException("文件不能超过 1 MB");out.write(buf,0,count);}
                String text=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(out.toByteArray())).toString();
                runOnUiThread(()->{if(operation==configGeneration)previewImport(text,operation);});
            }catch(Exception e){runOnUiThread(()->{if(operation==configGeneration)configNotice("导入失败，当前配置未改变："+e.getMessage(),false);});}
        },"config-import").start();
    }
    private void previewImport(String text,int operation){
        if(!homeReady){configNotice("首页未准备好，请重新导入",false);return;}
        home.evaluateJavascript("JSON.stringify(window.validateImport("+JSONObject.quote(text)+"))",result->{
            if(operation!=configGeneration)return;
            try{
                JSONObject reply=jsResult(result);if(!reply.getBoolean("ok"))throw new IOException(reply.optString("error"));
                JSONObject backup=reply.getJSONObject("data");JSONArray channels=backup.getJSONArray("channels");int motors=0;
                StringBuilder lines=new StringBuilder();for(int i=0;i<channels.length();i++){JSONObject c=channels.getJSONObject(i);int n=c.getJSONArray("motors").length();motors+=n;ReconnectHistory saved=importedHistory(c);lines.append("设备 ").append(c.getInt("slot")).append(" · ").append(I18n.raw(c.getString("name"))).append("：").append(n).append(" 台电机\n");if(saved==null)lines.append("  无重连目标，需手动连接一次\n");else lines.append("  重连目标：").append(I18n.raw(saved.name())).append(" · ").append(saved.address()).append("\n");}
                String message="将恢复 "+channels.length()+" 个设备、"+motors+" 台电机：\n\n"+lines+"\n将替换当前全部设备和电机列表，并清除本次报文记录。不会连接设备、发送控制指令或修改 ESP32 内部名称。建议先导出当前配置。";
                configNotice("文件检查通过，请确认导入摘要",true);
                showThemed(dialogBuilder().setTitle("确认恢复配置").setMessage(message).setNegativeButton("取消",(d,w)->configNotice("已取消，当前配置未改变",false)).setOnCancelListener(d->configNotice("已取消，当前配置未改变",false)).setPositiveButton("替换并导入",(d,w)->commitImport(backup)),true);
            }catch(Exception e){configNotice("配置检查失败，当前配置未改变："+e.getMessage(),false);}
        });
    }
    private static ReconnectHistory importedHistory(JSONObject channel)throws JSONException{
        if(!channel.has("lastSuccessfulDevice"))return null;
        Object raw=channel.get("lastSuccessfulDevice");if(!(raw instanceof JSONObject))throw new JSONException("上次成功连接设备记录格式错误");
        JSONObject saved=(JSONObject)raw;Object address=saved.get("address"),name=saved.get("name");
        if(!(address instanceof String)||!(name instanceof String))throw new JSONException("上次成功连接设备地址和名称必须为文本");
        try{return ReconnectHistory.imported((String)address,(String)name);}catch(IllegalArgumentException e){throw new JSONException(e.getMessage());}
    }
    private void commitImport(JSONObject backup){
        // An upgrade may have started while the summary was open; its panel must survive.
        if(firmwareTarget.busy()){configNotice("固件升级进行中，当前配置未改变；请等待结果后重新导入",false);return;}
        if(!devicesDisconnected()){configNotice("设备已连接，请断开后重新导入",false);return;}
        try{
            String revision=UUID.randomUUID().toString();JSONObject ledger=new JSONObject().put("revision",revision).put("backup",backup);
            SharedPreferences.Editor prefs=getPreferences(MODE_PRIVATE).edit().putString("restore_bundle",ledger.toString());
            for(int slot=1;slot<=MAX_CHANNELS;slot++){prefs.remove("name_"+slot);prefs.remove("address_"+slot);prefs.remove("last_success_address_"+slot);prefs.remove("last_success_name_"+slot);}
            JSONArray channels=backup.getJSONArray("channels");StringJoiner slots=new StringJoiner(",");
            for(int i=0;i<channels.length();i++){JSONObject c=channels.getJSONObject(i);int slot=c.getInt("slot");slots.add(String.valueOf(slot));prefs.putString("name_"+slot,c.getString("name")).putString("address_"+slot,c.getString("address"));ReconnectHistory saved=importedHistory(c);if(saved!=null)prefs.putString("last_success_address_"+slot,saved.address()).putString("last_success_name_"+slot,saved.name());}
            // One durable native commit. Each channel applies this revision once; restart retries an interrupted restore.
            if(!prefs.putString("channels",slots.toString()).commit())throw new IOException("无法保存配置");
            cancelReconnect("配置已导入，请在首页连接设备");
            restoring=true;configNotice("正在恢复各设备…",true);
            for(DevicePanel p:panels){p.clearNetworkIdentity();p.history.clear();p.shutdown();content.removeView(p.web);}panels.clear();
            for(int i=0;i<channels.length();i++)createChannel(channels.getJSONObject(i).getInt("slot"));showHome();
        }catch(Exception e){configNotice("导入未完成："+e.getMessage()+"；请重新打开 App 检查",false);}
    }
    private void applyStoredImport(DevicePanel panel){
        try{
            String saved=getPreferences(MODE_PRIVATE).getString("restore_bundle",null);JSONObject channel=null;String revision="";
            if(saved!=null){JSONObject ledger=new JSONObject(saved);revision=ledger.getString("revision");JSONArray list=ledger.getJSONObject("backup").getJSONArray("channels");for(int i=0;i<list.length();i++)if(list.getJSONObject(i).getInt("slot")==panel.slot)channel=list.getJSONObject(i);}
            if(channel==null&&saved!=null){channel=new JSONObject().put("slot",panel.slot).put("name",panel.deviceName).put("address",panel.address).put("motors",new JSONArray()).put("historyLimits",new JSONObject().put("rx",300).put("tx",300));}
            if(channel==null){panelReady(panel);return;}
            // Replay installs WebView settings only. Native reconnect history was
            // committed once with metadata; replay must preserve later successes.
            panel.web.evaluateJavascript("JSON.stringify(ConfigIO.install("+channel.toString()+","+JSONObject.quote(revision)+"))",result->{
                if(panel.closed)return;
                try{JSONObject reply=jsResult(result);if(!reply.getBoolean("ok"))throw new IOException(reply.optString("error"));if(reply.getBoolean("reload")){panel.snapshot=new JSONArray();panel.web.reload();}else panelReady(panel);}
                catch(Exception e){configNotice("设备 "+panel.slot+" 恢复失败："+e.getMessage()+"；重新打开 App 可重试",false);}
            });
        }catch(Exception e){configNotice("无法读取导入记录："+e.getMessage(),false);}
    }
    private void panelReady(DevicePanel panel){
        panel.pageReady=true;panel.state("idle","准备连接 ESP32-CAN");panel.emit("developerMode",panel.obj("enabled",developerMode));
        if(restoring){boolean done=true,hasSaved=false;for(DevicePanel p:panels){done&=p.pageReady;hasSaved|=p.history.known();}if(done){restoring=false;configNotice(hasSaved?"配置导入完成；请核对电机地址，在首页点击“连接”恢复已保存的设备；无成功记录的设备需先手动连接一次。":"配置导入完成；请核对电机地址，各设备手动连接成功一次后即可使用首页“连接”。",false);}}
    }
    private class DevicePanel {
    private final UUID SERVICE = UUID.fromString("c0de0001-1212-efde-1523-785feabcd123");
    private final UUID WRITE = UUID.fromString("c0de0002-1212-efde-1523-785feabcd123");
    private final UUID NOTIFY = BleNotifications.LEGACY;
    private volatile UUID notificationUuid=BleNotifications.LEGACY;
    private volatile BleNotifications.Counters bleCounters;
    private boolean awaitingNotificationMtu;
    private final UUID NETWORK = UUID.fromString("c0de0004-1212-efde-1523-785feabcd123");
    private final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
    private final Handler main = new Handler(Looper.getMainLooper());
    private WebView web;
    private BluetoothAdapter adapter;
    private BluetoothLeScanner scanner;
    private volatile BluetoothGatt gatt;
    private volatile BluetoothDevice bleDevice;
    private volatile boolean bleBatch;
    private boolean bleRetrying;
    /** Between a transient BLE timeout and its retry: no GATT is open, but the link is still being made. */
    private boolean bleRetryWait;
    private int bleTransientRetries;
    private volatile BluetoothGattCharacteristic writer;
    private volatile LanTransport lan;
    private volatile boolean lanConnecting,deviceWifiMode;
    private volatile WifiProvisioner provisioner;
    private String connectionMode="ble";
    private String networkId="",networkIp="",networkAddress="";
    private int discoveryGeneration;
    private void clearNetworkIdentity(){
        networkId=networkIp=networkAddress="";connectionMode="ble";
        android.content.SharedPreferences.Editor edit=getPreferences(MODE_PRIVATE).edit();
        for(String key:new String[]{"network_id_","network_ip_","network_pin_","network_token_","network_address_","connection_mode_"})edit.remove(key+slot);
        edit.apply();networkState();
    }
    private boolean networkBusy(){return provisioner!=null&&provisioner.active();}
    private void firmwareStatus(String type,String message,boolean busy,boolean ok,FirmwareOta.Result result){firmwareStatus(type,message,busy,ok,null,-1,result);}
    private void firmwareStatus(String type,String message,boolean busy,boolean ok,String phase,int percent){firmwareStatus(type,message,busy,ok,phase,percent,null);}
    private void firmwareStatus(String type,String message,boolean busy,boolean ok,String phase,int percent,FirmwareOta.Result result){
        JSONObject data=obj("message",message,"busy",busy,"ok",ok);
        try{
            if(phase!=null)data.put("phase",phase);if(percent>=0)data.put("percent",percent);
            if(result!=null){data.put("outcome",result.outcome);data.put("commitAttempted",result.commitAttempted);data.put("commitAcknowledged",result.commitAcknowledged);data.put("observedBuild",result.observedBuild);data.put("targetBuild",result.targetBuild);}
        }catch(JSONException ignored){}
        emit(type,data);
    }
    private void networkState(){emit("networkMode",obj("mode",connectionMode,"id",networkId,"ip",networkIp,"configured",!networkIp.isEmpty(),"busy",networkBusy()));}
    private void chooseConnectionMode(String mode){
        if(!mode.equals("ble")&&!mode.equals("wifi"))return;
        if(firmwareTarget.owns(this)){error("固件升级进行中，请等待结果");networkState();return;}
        if(networkBusy()){error("请先完成 Wi-Fi 配置");networkState();return;}
        if(!connectionMode.equals(mode)){disconnectDevice();connectionMode=mode;getPreferences(MODE_PRIVATE).edit().putString("connection_mode_"+slot,mode).apply();state("idle",mode.equals("wifi")?"请通过远程设置把设备切换为 Wi-Fi，再连接局域网":"请选择蓝牙设备");}
        networkState();
    }
    private void scanLan(){
        if(closed||!foreground||configBusy||ready||lanConnecting)return;
        if(firmwareTarget.owns(this)){error("固件升级进行中，请等待结果后再搜索");return;}
        int scan=++discoveryGeneration;state("scanning","正在搜索局域网设备…");emit("scanStart",obj());
        if(!networkIp.isEmpty())emit("device",obj("address","wifi:"+networkIp,"name",deviceName,"rssi",0,"transport","wifi"));
        LanTransport.discover("",new LanTransport.Discovery(){
            public void found(String ip,String id){main.post(()->{if(scan!=discoveryGeneration||closed||!foreground)return;networkIp=ip;getPreferences(MODE_PRIVATE).edit().putString("network_ip_"+slot,ip).apply();networkState();emit("device",obj("address","wifi:"+ip,"name",deviceName,"rssi",0,"transport","wifi"));});}
            public void finished(){main.post(()->{if(scan==discoveryGeneration&&!closed&&!ready&&!lanConnecting)state("idle","搜索完成；未发现时可输入设备的 IP 地址（通过 BLE 网络状态查询）");});}
        });
    }
    private void connectLan(String ip){
        if(closed||!foreground||!pageReady||configBusy||networkBusy()||ready||lanConnecting)return;
        try{ip=LanTransport.canonicalIp(ip);}catch(IllegalArgumentException e){error(e.getMessage());return;}
        // Hold the upgrading analyzer's address for the whole transfer and post-reboot check.
        if(firmwareTarget.blocks(this,ip)){error(firmwareTarget.owns(this)?"固件升级进行中，请等待结果后再连接":"分析仪 "+ip+" 正在升级固件，请等待结果后再连接");return;}
        for(DevicePanel p:panels)if(p!=this&&(p.ready||p.lanConnecting)&&ip.equals(p.networkIp)){error("分析仪已由设备 "+p.slot+" 连接");return;}
        disconnectDevice();networkIp=ip;connectionMode="wifi";getPreferences(MODE_PRIVATE).edit().putString("network_ip_"+slot,ip).putString("connection_mode_"+slot,"wifi").apply();
        lanConnecting=true;state("connecting","正在连接局域网设备…");networkState();
        final int lanSession=generation;
        LanTransport next=new LanTransport(new LanTransport.Listener(){
            public void connected(LanTransport source){main.post(()->{if(!LanWriteSlot.current(source,lanSession,lan,generation)||closed){source.close();return;}
                // Behind the export picker the link may complete; elsewhere in the background it is released fully so it can be reconnected.
                if(!foreground&&!exportPicker.open()){disconnectDevice();state("idle","App 已进入后台，请重新连接");return;}synchronized(transportLock){ready=true;lanConnecting=false;}state("ready","局域网已连接 · "+networkIp);networkState();scheduleReceiveDrain();});}
            public void packet(LanTransport source,byte[] packet){
                long arrived=SystemClock.elapsedRealtime();
                lanIngress.receive(source,lanSession,packet,arrived);
            }
            public void failed(LanTransport source,String message){main.post(()->{if(LanWriteSlot.current(source,lanSession,lan,generation))fail(message);});}
        },target->LanNetwork.socket(MainActivity.this,target));lan=next;next.connect(ip,32323);
    }
    private void configureWifi(int op,String ssid,String password){
        if(closed||configBusy||!ready||gatt==null||writing||motorInFlight||motor.active()||motor.stopping()||manualWrites.queued()>0||networkBusy()){error("请先通过蓝牙连接设备，并等待当前配置结束");return;}
        BluetoothGattService service=gatt.getService(SERVICE);BluetoothGattCharacteristic c=service==null?null:service.getCharacteristic(NETWORK);
        if(c==null){error("请将 ESP32 更新到支持 Wi-Fi 的固件");return;}
        int session=generation;
        try{
            WifiProvisioner next=new WifiProvisioner(gatt,c,main,new WifiProvisioner.Listener(){
                public void status(JSONObject data){
                    if(session!=generation)return;
                    String id=data.optString("id");
                    if(id.matches("[0-9a-f]{12}")){
                        networkId=id;networkAddress=address;
                        if(!data.optString("ip").isEmpty())networkIp=data.optString("ip");
                        getPreferences(MODE_PRIVATE).edit().putString("network_id_"+slot,networkId).putString("network_address_"+slot,networkAddress).putString("network_ip_"+slot,networkIp).remove("network_pin_"+slot).remove("network_token_"+slot).apply();
                    }
                    data.remove("token");data.remove("fp");emit("wifiStatus",data);networkState();
                }
                public void finished(String message){if(session==generation){emit("wifiResult",obj("message",message,"busy",false));}}
            },op,ssid,password);
            provisioner=next;emit("wifiResult",obj("message","正在配置 Wi-Fi…","busy",true));
            long until=SystemClock.elapsedRealtime()+6500;
            main.post(new Runnable(){public void run(){if(session!=generation||!next.active())return;if(writing){if(SystemClock.elapsedRealtime()>until){next.cancel();emit("wifiResult",obj("message","设备忙，请稍后重试","busy",false));}else main.postDelayed(this,50);return;}next.start();}});
        }catch(IllegalArgumentException e){error(e.getMessage());}
    }

    private volatile BluetoothGattDescriptor subscriptionDescriptor;
    private volatile boolean scanning, ready, writing, pageReady, closed;
    private volatile int generation = 0;
    private volatile int writeSequence = 0;
    private String deviceName = "ESP32-CAN";
    private JSONArray snapshot=new JSONArray();
    private long snapshotTime;
    private final Map<String,String> scanNames=new HashMap<>();
    private final Map<String, BluetoothDevice> devices = new HashMap<>();
    private final TelemetryInbox received=new TelemetryInbox(512,64);
    private final AtomicBoolean receiveDrainScheduled=new AtomicBoolean();
    private boolean telemetryDeliveryPending;
    private volatile int pageGeneration;
    private String registrySignature="";
    private final ConnectionPriority linkPriority=new ConnectionPriority();
    private boolean monitorVisible;
    private final Runnable priorityTask=new Runnable(){public void run(){
        if(closed||!ready||gatt==null)return;
        int requested=linkPriority.poll(SystemClock.elapsedRealtime(),true);
        if(requested>=0){boolean accepted=false;try{accepted=gatt.requestConnectionPriority(requested==1?BluetoothGatt.CONNECTION_PRIORITY_HIGH:BluetoothGatt.CONNECTION_PRIORITY_BALANCED);}catch(SecurityException ignored){}linkPriority.result(requested,accepted);}
        long delay=linkPriority.delay(SystemClock.elapsedRealtime());if(delay>=0)main.postDelayed(this,Math.max(16,delay));
    }};
    private void updatePriority(){long now=SystemClock.elapsedRealtime();linkPriority.want(selected==this&&(monitorVisible||!detailKey.isEmpty()),now);main.removeCallbacks(priorityTask);long delay=linkPriority.delay(now);if(ready&&delay>=0)main.postDelayed(priorityTask,delay);}
    private int uiDropped;
    private final FeedbackQueries queries=new FeedbackQueries();
    private volatile long settingsHoldUntil;
    private volatile int settingType,settingToken;
    private boolean queryWrite;
    private volatile boolean deviceUart,imuSupported,devicePolling,homeTelemetrySupported,detailSupported;
    private volatile boolean fdSupported;
    private boolean telemetryWrite;
    private volatile String detailKey="";
    private int detailMaxHz;
    private boolean wantsBusLoad,busLoadActive;
    private volatile boolean rawMotorView,detailDm;
    private volatile int detailPort,detailFeedback;
    private final HomeTelemetry telemetry=new HomeTelemetry();
    private final Object transportLock=new Object();
    private final HandlerThread controlThread;
    private final Handler control;
    private long writeDeadline,telemetryRetryAt;
    private FeedbackQueries.Request currentQueryWrite;
    private final ArrayBlockingQueue<ControlEvent> controlEvents=new ArrayBlockingQueue<>(128);
    private final Map<Integer,CanTxResult> manualPending=new HashMap<>();
    private final Map<Integer,FdAssembly> fdAssemblies=new HashMap<>();
    private final CanWriteQueue manualWrites;
    // Developer-mode motor control shares the single write lane with settings,
    // queries and manual sends; motorInFlight marks its one outstanding write.
    private final MotorSession motor=new MotorSession(this::motorReport,new java.util.Random().nextInt());
    private volatile boolean motorInFlight;
    private long motorDeadline;
    private final LanWriteSlot lanWrite=new LanWriteSlot();
    private final Object overflowLock=new Object();
    private Object overflowSource;
    private int overflowSession=-1;
    private final LanIngress lanIngress=new LanIngress(transportLock,
        (source,session)->!closed&&LanWriteSlot.current(source,session,lan,generation),
        new LanIngress.Sink(){
            public void control(Object source,int session,int sequence,int status,byte[] ack,long arrived){
                offerControl(new ControlEvent((LanTransport)source,session,sequence,status,ack,arrived));
            }
            public void manual(byte[] packet){receiveManual(packet);}
            public void overflow(Object source,int session){receiveOverflow(source,session);}
            public void available(){scheduleReceiveDrain();}
        },lanWrite,received);
    private final Map<String,Long> queryUiVersions=new HashMap<>();
    private long queryUiSequence;
    private int read32(byte[] data,int offset){return (data[offset]&255)|((data[offset+1]&255)<<8)|((data[offset+2]&255)<<16)|((data[offset+3]&255)<<24);}
    private boolean legacyClassicChannel;
    private static final int MAX_MANUAL_COMMANDS=16;
    private static final int MANUAL_RESULT_TIMEOUT_MS=6000;
    private final class FdAssembly {
        final byte[][] packets;
        final byte[] header;
        final long created=SystemClock.elapsedRealtime();
        int received;
        FdAssembly(byte[] data) {
            header=data;
            packets=new byte[data[9]&255][];
        }
        boolean add(byte[] data) {
            for(int i=2;i<=11;i++)if(i!=8 && data[i]!=header[i])return false;
            int index=data[8]&255;
            if(packets[index]!=null)return false;
            packets[index]=data;
            received++;
            return true;
        }
    }
    private final class ControlEvent {
        final BluetoothGatt source;final LanTransport lanSource;final int session,sequence,status;final long arrived;final byte[] ack;
        ControlEvent(BluetoothGatt source,int session,int status,byte[] ack,long arrived){this.source=source;this.lanSource=null;this.session=session;this.sequence=writeSequence;this.status=status;this.ack=ack;this.arrived=arrived;}
        ControlEvent(LanTransport source,int session,int sequence,int status,byte[] ack,long arrived){this.source=null;this.lanSource=source;this.session=session;this.sequence=sequence;this.status=status;this.ack=ack;this.arrived=arrived;}
    }
    private boolean sendLan(byte[] data){
        if(!lanWrite.reserve(lan,generation,data,writeSequence))return false;
        boolean ok=false;
        try{ok=lan.send(data);return ok;}finally{if(!ok)lanWrite.clear();}
    }
    private boolean writeManualPacket(byte[] data){
        writeSequence++;
        if(lan!=null)return sendLan(data);
        if(gatt==null||writer==null)return false;
        try{
            if(Build.VERSION.SDK_INT>=33)return gatt.writeCharacteristic(writer,data,BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT)==BluetoothStatusCodes.SUCCESS;
            writer.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);writer.setValue(data);return gatt.writeCharacteristic(writer);
        }catch(Exception ignored){return false;}
    }
    private void manualWriteFailed(CanWriteQueue.Command command,String code,String message){
        manualPending.remove(command.token);
        rejectTx(code,message,command.token,command.channel);
        if("CAN_WRITE_TIMEOUT".equals(code)){
            // ATT callbacks have no request ID. Retire this GATT before issuing
            // another write so a late callback cannot complete the next command.
            ready=false;
            int session=generation;
            main.post(()->{if(session==generation)fail("传输写入超时，请重新连接");});
        }
    }
    private void manualSubmitted(CanWriteQueue.Command command){
        CanTxResult pending=manualPending.get(command.token);
        if(pending==null)return;
        pending.submitted(SystemClock.elapsedRealtime()+MANUAL_RESULT_TIMEOUT_MS);
        emit("writePending",obj("token",Integer.toUnsignedLong(command.token),"channel",command.channel,"kind",command.kind));
        finishManual(pending);
    }
    private void finishManual(CanTxResult pending){
        CanTxResult.Outcome outcome=pending.outcome();
        if(outcome==CanTxResult.Outcome.WAITING)return;
        manualPending.remove(pending.token);
        boolean success=outcome==CanTxResult.Outcome.SENT,cancelled=outcome==CanTxResult.Outcome.CANCELLED;
        emit("writeDone",obj("success",success,"code",success?"CAN_TX_OK":cancelled?"CAN_TX_CANCELLED":"CAN_TX_FAILED",
            "message",success?"CAN 已发送并收到设备完成事件":cancelled?"设备在电机停机或切换 UART 时清空了发送队列，此帧未发送到总线":"设备报告 CAN 发送失败",
            "token",Integer.toUnsignedLong(pending.token),"channel",pending.channel));
    }
    private void rejectTx(String code,String message,int token,int channel){
        emit("writeDone",obj("success",false,"code",code,"message",message,
            "token",Integer.toUnsignedLong(token),"channel",channel));
        error(message);
    }
    private void manualTimeouts(long now){
        Iterator<CanTxResult> results=manualPending.values().iterator();
        while(results.hasNext()){
            CanTxResult p=results.next();
            if(p.deadline!=0 && now>=p.deadline){
                results.remove();rejectTx("CAN_RESULT_UNKNOWN","等待设备结果超时，未自动重发",p.token,p.channel);
            }
        }
        Iterator<FdAssembly> groups=fdAssemblies.values().iterator();
        while(groups.hasNext()){
            FdAssembly group=groups.next();
            if(now-group.created>=3000){
                groups.remove();rejectTx("CAN_FD_INCOMPLETE","CAN FD 分片未收齐",read32(group.header,16),MonitorCommands.channel(group.header));
            }
        }
    }
    private void queueManual(byte[] data){
        int token=read32(data,16),channel=MonitorCommands.channel(data);
        boolean fd=data[1]==0x1e;
        if(!ready||(lan==null&&(gatt==null||writer==null))||writing||(lan==null&&deviceWifiMode)||deviceUart||networkBusy()||configBusy){
            rejectTx("CAN_NOT_READY","请连接 CAN 设备并等待设置完成",token,channel);return;
        }
        if(fd&&!fdSupported){
            rejectTx("CAN_FD_UNSUPPORTED","设备未报告 CAN FD 能力",token,channel);return;
        }
        FdAssembly group=fdAssemblies.get(token);
        if(manualPending.containsKey(token)||(!fd&&group!=null)){
            rejectTx("CAN_TOKEN_BUSY","命令序号正在使用",token,channel);return;
        }
        if(group==null && manualPending.size()+fdAssemblies.size()>=MAX_MANUAL_COMMANDS){
            rejectTx("CAN_QUEUE_FULL","CAN 写队列已满",token,channel);return;
        }
        byte[][] packets;
        if(fd){
            if(group==null){group=new FdAssembly(data);fdAssemblies.put(token,group);}
            if(!group.add(data)){
                fdAssemblies.remove(token);rejectTx("CAN_FD_FRAGMENT_INVALID","CAN FD 分片重复或帧头不一致",token,channel);return;
            }
            if(group.received!=group.packets.length)return;
            fdAssemblies.remove(token);
            packets=group.packets;
        }else packets=new byte[][]{data};
        manualPending.put(token,new CanTxResult(packets,legacyClassicChannel));
        if(!manualWrites.enqueue(packets,token,channel,data[1],SystemClock.elapsedRealtime())){
            manualPending.remove(token);rejectTx("CAN_QUEUE_FULL","CAN 写队列暂不可用",token,channel);
        }
    }
    private void configureTelemetry(){synchronized(transportLock){
        updatePriority();
        boolean wantLoad=selected==this&&monitorVisible&&detailKey.isEmpty();
        if(wantsBusLoad!=wantLoad){wantsBusLoad=wantLoad;busLoadActive=false;emit("busLoadReset",obj());}
        try{int[][] rows=new int[snapshot.length()][3];
            for(int i=0;i<rows.length;i++){JSONObject m=snapshot.getJSONObject(i),c=new JSONObject(m.getString("key"));rows[i]=new int[]{"imu".equals(m.optString("family"))?(imuSupported?2:0):"dm".equals(m.optString("family"))?1:0,"imu".equals(m.optString("family"))&&!imuSupported?1:c.getInt("id"),"imu".equals(m.optString("family"))&&!imuSupported?0x7ff:c.getInt("feedbackId")};}
            boolean detail=selected!=null&&!selected.detailKey.isEmpty();
            boolean portFeedback=rows.length>0&&snapshot.getJSONObject(0).optBoolean("portFeedback");
            rawMotorView=portFeedback&&(!detail||selected==this);
            detailPort=0;detailDm=false;
            if(rawMotorView){
                if(detail&&!detailKey.isEmpty()){
                    JSONObject c=new JSONObject(detailKey);
                    for(int i=0;i<snapshot.length();i++){
                        JSONObject m=snapshot.getJSONObject(i);
                        if(detailKey.equals(m.getString("key")))detailDm="dm".equals(m.optString("family"));
                    }
                    detailPort=c.optInt("canPort",1);detailFeedback=c.getInt("feedbackId");
                    emit("detailSupport",obj("supported",true,"maxHz",1000,"channel","设备 "+slot+" · "+I18n.raw(deviceName)));
                }
                telemetry.configure(0,0,new int[0][]);
            }else if(detail){
                int target=-1;for(int i=0;i<snapshot.length();i++)if(snapshot.getJSONObject(i).getString("key").equals(detailKey))target=i;
                boolean supported=detailSupported&&(target<0||!"imu".equals(snapshot.getJSONObject(target).optString("family"))||imuSupported);
                if(supported)telemetry.configure(selected==this&&target>=0?2:3,0,selected==this&&target>=0?new int[][]{rows[target]}:new int[0][],selected==this&&target>=0&&detailMaxHz>0?Math.max(1,Math.min(detailMaxHz,snapshot.getJSONObject(target).optInt("sampleHz",100))):0);
                else telemetry.configure(3,0,new int[0][]);
                if(selected==this)emit("detailSupport",obj("supported",supported,"maxHz",supported?detailMaxHz:0,"channel","设备 "+slot+" · "+I18n.raw(deviceName)));
            }else telemetry.configure(selected==this&&monitorVisible?0:1,0,rows);
        }catch(JSONException ignored){}
        // Raw motor view keeps the device in full telemetry (mode 0) on every page, so
        // opening the monitor does not change the subscription and no new ACK arrives.
        // Reuse the existing confirmation instead of waiting for one that never comes.
        if(wantsBusLoad&&!busLoadActive&&telemetry.confirmed(0))busLoadActive=true;
    }}
    private String packetHex(byte[] data){char[] out=new char[data.length*2];final String digits="0123456789abcdef";for(int i=0;i<data.length;i++){out[i*2]=digits.charAt((data[i]&255)>>>4);out[i*2+1]=digits.charAt(data[i]&15);}return new String(out);}
    private void queryStatus(String key,boolean enabled,String message){
        queryStatus(key,enabled,message,false);
    }
    private void queryStatus(String key,boolean enabled,String message,boolean pending){
        int session=generation;long version=++queryUiSequence;queryUiVersions.put(key,version);
        JSONObject data=obj("key",key,"enabled",enabled,"message",message,"pending",pending);
        main.post(()->{
            boolean current;synchronized(transportLock){current=session==generation&&Objects.equals(queryUiVersions.get(key),version);}
            if(current&&!closed&&pageReady)web.evaluateJavascript("window.onNative(\"queryState\","+data.toString()+")",null);
        });
    }
    private void clearQueries(String message){synchronized(transportLock){for(String key:queries.stopAll(SystemClock.elapsedRealtime()))queryStatus(key,false,message);}}
    private void queryFailure(FeedbackQueries.Failure failure){
        if(failure==null)return;
        android.util.Log.w("CANScope","channel "+slot+" query recovery kind="+failure.kind);
        String message=failure.kind==FeedbackQueries.Failure.CONFIRMATION?"查询配置确认超时，已停止续租；监控保持连接。正在确认设备停止，等待停止确认或租约到期后可重开":failure.kind==FeedbackQueries.Failure.SUBMISSION?"查询配置连续提交失败，已停止续租；监控保持连接，正在确认设备停止": "尚未确认设备停止，已停止续租；监控保持连接，等待查询租约到期";
        for(String key:failure.keys)queryStatus(key,false,message);
    }
    private void enqueueControl(BluetoothGatt source,int status,byte[] ack,long arrived){
        int session=generation;
        if(closed||source==null||source!=gatt)return;
        offerControl(new ControlEvent(source,session,status,ack,arrived));
    }
    private void offerControl(ControlEvent event){
        // Queue receipt before the control thread takes the UI transport lock.
        if(!controlEvents.offer(event)){
            receiveOverflow(event.lanSource!=null?event.lanSource:event.source,event.session);return;
        }
        control.post(()->{synchronized(transportLock){drainControlEvents();}});
    }
    private void drainControlEvents(){
        ControlEvent event;
        while((event=controlEvents.poll())!=null){
            if(event.source!=gatt||event.lanSource!=lan||event.session!=generation||!ready)continue;
            // The guard checks reply age when it acts on it, not when the reply was queued.
            if(event.ack!=null&&(event.ack[1]&255)==MotorControl.GUARD_EVENT){motor.event(event.ack,SystemClock.elapsedRealtime());continue;}
            if(event.ack!=null){
                java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(event.ack).order(java.nio.ByteOrder.LITTLE_ENDIAN);
                int id=b.getInt(4),hz=b.getInt(8),actual=b.getInt(12),token=b.getInt(16),reason=event.ack[2]&255;
                FeedbackQueries.Result result=token==0?queries.periodic(id,reason):queries.complete(token,reason,event.arrived);
                if(result!=null)queryStatus(result.key,result.enabled,PollingStatus.message(reason,event.ack[3]&255,hz,actual));
                continue;
            }
            if(event.sequence!=writeSequence)continue;
            // Re-arbitrate after every write: pending stops and due renewals go before
            // the next manual command (its fragments still go out back to back).
            // A new motor write is released by the clock of now, not of the queued
            // callback: the first-renewal window must hold when the frame goes out.
            if(motorInFlight){motorInFlight=false;motor.written(event.status,event.arrived);pumpMotor(SystemClock.elapsedRealtime());manualWrites.resume(event.arrived);continue;}
            if(manualWrites.onWriteResult(event.status,event.arrived)){pumpMotor(SystemClock.elapsedRealtime());manualWrites.resume(event.arrived);continue;}
            if(!writing)continue;
            writing=false;
            FeedbackQueries.Request request=currentQueryWrite;currentQueryWrite=null;
            if(request!=null){
                if(event.status==0)queries.written(request,event.arrived);
                else queryFailure(queries.rejected(request,event.arrived));
            }else if(event.status!=0){if(telemetryWrite){telemetry.failed();telemetryRetryAt=event.arrived+200;}else settingsHoldUntil=0;error("设备拒绝指令（"+event.status+"），请检查参数或稍后重试");}
            telemetryWrite=false;queryWrite=false;
            if(request==null)emit("writeDone",obj("success",event.status==0));
        }
    }
    private final Runnable queryTick=new Runnable(){public void run(){
        synchronized(transportLock){
            if(closed)return;long now=SystemClock.elapsedRealtime();
            manualTimeouts(now);
            // Consume management events in arrival order before checking timeouts.
            // This runs outside the WebView/UI Looper, so per-frame drawing cannot
            // delay lease renewals or discard a confirmation already in the inbox.
            drainControlEvents();manualWrites.tick(now);manualWrites.resume(now);
            if(writing&&now>=writeDeadline){fail(LanTransport.commandTimeoutMessage(lan!=null));}
            queryFailure(queries.expire(now));
            for(String key:queries.recovered(now))queryStatus(key,false,"查询已停止，可重新开启");
            FeedbackQueries.Request request=queries.poll(now,ready&&!deviceWifiMode&&!deviceUart&&devicePolling&&!writing&&!motorInFlight&&!motor.urgent(now)&&!networkBusy()&&manualWrites.queued()==0&&now>=settingsHoldUntil);
            if(request!=null)writePacket(packetHex(request.packet),request);
            else if(ready&&!deviceWifiMode&&!deviceUart&&homeTelemetrySupported&&!writing&&!motorInFlight&&!motor.urgent(now)&&!networkBusy()&&manualWrites.queued()==0&&!queries.waiting()&&now>=settingsHoldUntil&&now>=telemetryRetryAt){byte[] packet=telemetry.poll(now,true);if(packet!=null)writePacket(packetHex(packet),null);}
        }
        control.postDelayed(this,20);
    }};

    // Developer-mode motor control. All MotorSession calls hold transportLock.
    private void motorReport(MotorSession.Report r){
        JSONObject data=obj("armed",r.armed,"key",r.key,"message",r.message,"streaming",r.streaming,"tripped",r.tripped,"info",r.info,"stopFailed",r.stopFailed,"toast",r.toast,"attempt",r.attempt);
        if(r.stopSent!=null)try{data.put("stopSent",r.stopSent.booleanValue());}catch(JSONException ignored){}
        // Bound to the page, not the connection: the result of a stop sent just
        // before a disconnect must still reach the page after generation changed.
        int page=pageGeneration;
        Runnable delivery=()->{if(!closed&&pageReady&&page==pageGeneration)web.evaluateJavascript("window.onNative(\"motorControl\","+data.toString()+")",null);};
        if(Looper.myLooper()==Looper.getMainLooper())delivery.run();else main.post(delivery);
    }
    private final Runnable motorTick=new Runnable(){public void run(){
        boolean busy;
        synchronized(transportLock){
            if(closed&&!motor.stopping())return;
            long now=SystemClock.elapsedRealtime();
            motor.tick(now);pumpMotor(now);
            busy=motor.active()||motor.stopping()||motorInFlight;
        }
        // 5 ms covers 100 Hz streaming and 100 ms renewals; idle panels poll slowly.
        control.postDelayed(this,busy?5:50);
    }};
    private void pumpMotor(long now){
        if(motorInFlight){
            if(now<motorDeadline)return;
            // ATT callbacks carry no request ID: retire the link, like a manual-send timeout.
            motorInFlight=false;motor.written(-1,now);ready=false;
            int session=generation;main.post(()->{if(session==generation)fail("传输写入超时，请重新连接");});
            return;
        }
        if(!ready||writing||manualWrites.hasActive()||networkBusy()||(lan==null&&(gatt==null||writer==null||deviceWifiMode)))return;
        byte[] packet=motor.nextPacket(now,manualWrites.queued()>0);
        if(packet==null)return;
        motorInFlight=true;motorDeadline=now+2500;
        if(!writeManualPacket(packet)){motorInFlight=false;motor.written(-1,now);manualWrites.resume(now);}
    }
    /** Intentional disconnects first try to stop the motor over the still-open link (at most 500 ms). */
    private void releaseMotorBeforeDisconnect(){
        boolean wait;
        long until;
        synchronized(transportLock){
            long now=SystemClock.elapsedRealtime();
            // A release already in progress (stop pressed just before) keeps its remaining budget.
            if(motor.active())motor.release("连接即将断开",now);
            wait=ready&&motor.stopping();
            until=motor.stopDeadline(now)+20;
        }
        // Only the UI thread may wait: write completions arrive on binder or socket
        // threads and are drained by the control thread, never by this one.
        if(!wait||Looper.myLooper()!=Looper.getMainLooper()||Thread.holdsLock(transportLock))return;
        while(SystemClock.elapsedRealtime()<until){
            synchronized(transportLock){if(!motor.stopping())return;}
            SystemClock.sleep(5);
        }
    }
    /** Stop any motor under control but keep the link open. */
    void releaseMotor(String reason){control.post(()->{synchronized(transportLock){if(motor.active())motor.release(reason,SystemClock.elapsedRealtime());}});}
    void developerModeChanged(boolean enabled){
        emit("developerMode",obj("enabled",enabled));
        if(!enabled)control.post(()->{synchronized(transportLock){motor.release("开发者模式已关闭",SystemClock.elapsedRealtime());}});
    }
    private Double motorNumber(JSONObject values,String key){
        Object value=values==null?null:values.opt(key);
        return value instanceof Number&&!(value instanceof Boolean)?((Number)value).doubleValue():null;
    }
    private MotorControl.Target motorTarget(JSONObject raw){
        if(raw==null)throw new IllegalArgumentException("控制对象无效");
        Object port=raw.has("canPort")?raw.opt("canPort"):Integer.valueOf(1),id=raw.opt("id");
        if(!(port instanceof Integer))throw new IllegalArgumentException("CAN 通道无效");
        if(!(id instanceof Integer))throw new IllegalArgumentException("电机 ID 无效");
        JSONObject limits=raw.optJSONObject("limits");
        Double p=motorNumber(limits,"p"),v=motorNumber(limits,"v"),t=motorNumber(limits,"t");
        return new MotorControl.Target(raw.optString("profile"),(Integer)port,(Integer)id,raw.optString("mode"),
            p==null?Double.NaN:p,v==null?Double.NaN:v,t==null?Double.NaN:t);
    }
    private void motorCommand(String json,int session){synchronized(transportLock){
        if(closed)return;
        long now=SystemClock.elapsedRealtime();
        String op="",attempt="";
        try{
            if(json==null||json.length()>4096)throw new IllegalArgumentException("电机控制参数无效");
            JSONObject request=new JSONObject(json);op=request.optString("op");if("arm".equals(op))attempt=request.optString("key");
            switch(op){
                case "keepalive":motor.keepalive(now);return;
                case "stop":
                    if(motor.active())motor.release("已停止",now);
                    else if(!motor.stopping())emit("motorControl",obj("armed",false,"key","","idle",true,"message","当前没有接管的电机"));
                    return;
                case "arm":{
                    if(session!=generation)throw new IllegalStateException("连接已变化，请重试");
                    if(!developerMode)throw new IllegalStateException("请先在应用设置中开启开发者模式");
                    if(!ready||(lan==null&&(gatt==null||writer==null)))throw new IllegalStateException("请先连接设备");
                    if(lan==null&&deviceWifiMode)throw new IllegalStateException("设备当前为 Wi-Fi 模式，请切换 App 通信方式后再接管");
                    if(deviceUart)throw new IllegalStateException("当前为 UART 数据，请在设备设置切回 CAN");
                    if(networkBusy()||configBusy)throw new IllegalStateException("设备正在执行其他操作，请稍后再试");
                    motor.arm(motorTarget(request.optJSONObject("target")),request.optString("key"),now);
                    emit("motorControl",obj("armed",false,"key","","pending",true,"message","正在启用设备端看门狗…"));
                    pumpMotor(now);
                    return;
                }
                case "readMode":{
                    if(session!=generation)throw new IllegalStateException("连接已变化，请重试");
                    if(!developerMode)throw new IllegalStateException("请先在应用设置中开启开发者模式");
                    if(!ready||(lan==null&&(gatt==null||writer==null)))throw new IllegalStateException("请先连接设备");
                    if(deviceUart)throw new IllegalStateException("当前为 UART 数据，请在设备设置切回 CAN");
                    JSONObject raw=request.optJSONObject("target");
                    if(raw==null)throw new IllegalArgumentException("控制对象无效");
                    Object port=raw.has("canPort")?raw.opt("canPort"):Integer.valueOf(1),id=raw.opt("id");
                    if(!(port instanceof Integer)||!(id instanceof Integer))throw new IllegalArgumentException("控制对象无效");
                    String refused=motor.probe(MotorControl.dmReadMode(raw.optString("profile"),(Integer)port,(Integer)id));
                    if(refused!=null)throw new IllegalArgumentException(refused);
                    pumpMotor(now);
                    return;
                }
                case "setpoint":{
                    Object hz=request.has("hz")?request.opt("hz"):Integer.valueOf(0);
                    if(!(hz instanceof Integer))throw new IllegalArgumentException("持续发送频率须为 1–100 Hz");
                    Object ttl=request.has("ttl")?request.opt("ttl"):Integer.valueOf(0);
                    if(!(ttl instanceof Integer))throw new IllegalArgumentException("给定有效期须为 50–2000 ms");
                    JSONObject values=request.optJSONObject("values");
                    Map<String,Double> numbers=new HashMap<>();
                    if(values!=null)for(String key:new String[]{"raw","p","v","kp","kd","t","i"})if(values.has(key)){
                        Double value=motorNumber(values,key);
                        if(value==null)throw new IllegalArgumentException("请输入有效数字");
                        numbers.put(key,value);
                    }
                    String refused=motor.setpoint(numbers,(Integer)hz,now,request.optBoolean("quiet"),(Integer)ttl);
                    if(refused!=null)throw new IllegalArgumentException(refused);
                    pumpMotor(now);
                    return;
                }
                case "action":{
                    String refused=motor.action(request.optString("action"),now);
                    if(refused!=null)throw new IllegalArgumentException(refused);
                    pumpMotor(now);
                    return;
                }
                default:throw new IllegalArgumentException("未知的电机控制操作");
            }
        }catch(JSONException|RuntimeException e){
            String message=e.getMessage()==null||e instanceof JSONException?"电机控制参数无效":e.getMessage();
            error(message);
            if("arm".equals(op)&&!motor.active())emit("motorControl",obj("armed",false,"key","","attempt",attempt,"message","未接管："+message));
        }
    }}

    private final WebConfirm<JsResult> webConfirm=new WebConfirm<>();
    private AlertDialog confirmDialog;
    private void settleConfirm(JsResult result,boolean accepted){
        if(!webConfirm.take(result))return;
        AlertDialog dialog=confirmDialog;confirmDialog=null;
        if(accepted)result.confirm();else result.cancel();
        if(dialog!=null)dialog.dismiss();
    }
    private void cancelConfirm(){settleConfirm(webConfirm.pending(),false);}

    final int slot;
    final String origin;
    final ReconnectHistory history;
    String address = "", label = "未连接";
    String connectionMessage="";
    DevicePanel(int slot) {
        this.slot = slot;
        controlThread=new HandlerThread("CAN-BLE-"+slot);controlThread.start();control=new Handler(controlThread.getLooper());
        manualWrites=new CanWriteQueue(this::writeManualPacket,new CanWriteQueue.Listener(){
            public void submitted(CanWriteQueue.Command command){manualSubmitted(command);}
            public void failed(CanWriteQueue.Command command,String code,String message){manualWriteFailed(command,code,message);}
        },2500,()->!motorInFlight&&!motor.urgent(SystemClock.elapsedRealtime()));
        connectionMode=getPreferences(MODE_PRIVATE).getString("connection_mode_"+slot,"ble");
        networkAddress=getPreferences(MODE_PRIVATE).getString("network_address_"+slot,"");
        networkId=getPreferences(MODE_PRIVATE).getString("network_id_"+slot,"");networkIp=getPreferences(MODE_PRIVATE).getString("network_ip_"+slot,"");
        deviceName=getPreferences(MODE_PRIVATE).getString("name_"+slot,"ESP32-CAN");
        address=getPreferences(MODE_PRIVATE).getString("address_"+slot,"");
        history=new ReconnectHistory(getPreferences(MODE_PRIVATE).getString("last_success_address_"+slot,""),getPreferences(MODE_PRIVATE).getString("last_success_name_"+slot,"ESP32-CAN"));
        origin = slot == 1 ? "https://app.local/" : "https://channel-" + slot + ".local/";
        web = new WebView(MainActivity.this);
        keepOwnColors(web);
        web.setBackgroundColor(surfaceColor());
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.addJavascriptInterface(new Bridge(), "CanAndroid");
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onJsConfirm(WebView view,String url,String message,JsResult result){
                if(!WebConfirm.allowed(origin+"index.html",url,view==null?null:view.getUrl(),
                        !closed&&foreground&&!isFinishing()&&!isDestroyed()&&selected==DevicePanel.this&&view==web)){
                    result.cancel();return true;
                }
                cancelConfirm();webConfirm.begin(result);
                AlertDialog dialog=dialogBuilder().setTitle("确认操作").setMessage(message)
                    .setPositiveButton("确定",(d,w)->settleConfirm(result,true))
                    .setNegativeButton("取消",(d,w)->settleConfirm(result,false)).create();
                confirmDialog=dialog;
                dialog.setOnCancelListener(d->settleConfirm(result,false));
                dialog.setOnDismissListener(d->settleConfirm(result,false));
                try{dialog.show();styleDialog(dialog,true);}catch(RuntimeException e){settleConfirm(result,false);}
                return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                if (url.equals(origin + "interface.css") || url.equals(origin + "uart.js") || url.equals(origin + "zdt_uart.js") || url.equals(origin + "uart_motor.js") || url.equals(origin + "uart_waveform.js") || url.equals(origin + "index.html") || url.equals(origin + "motors.js") || url.equals(origin + "history.js") || url.equals(origin + "monitor.js") || url.equals(origin + "select_sheet.js") || url.equals(origin + "motor_roster.js") || url.equals(origin + "motor_detail.js") || url.equals(origin + "device_settings.js") || url.equals(origin + "network_settings.js") || url.equals(origin + "firmware_ota.js") || url.equals(origin + "config_io.js") || url.equals(origin + "developer_mode.js") || url.equals(origin + "motor_visual_control.js") || url.equals(origin + "i18n.js") || url.equals(origin + "i18n_en.js")) {
                    String asset = request.getUrl().getLastPathSegment();
                    try { return new WebResourceResponse(assetType(asset), "UTF-8", getAssets().open(asset)); }
                    catch (Exception e) { return new WebResourceResponse("text/plain", "UTF-8", 500, "Error", null, null); }
                }
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked", null, null);
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) { cancelConfirm();return true; }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap favicon) {
                cancelConfirm();pageReady=false;pageGeneration++;telemetryDeliveryPending=false;
                control.post(()->{synchronized(transportLock){motor.release("页面已重新加载",SystemClock.elapsedRealtime());}});
            }
            @Override public void onPageFinished(WebView view, String url) {
                if (closed) return;
                applyWebTheme(view);
                String version="";
                try { version=getPackageManager().getPackageInfo(getPackageName(),0).versionName; }
                catch (PackageManager.NameNotFoundException ignored) {}
                String about="CAN Scope v2 · "+version+" · 本地运行，无云端服务 · 退出到后台时断开监控连接，返回后可重新连接。";
                view.evaluateJavascript("document.querySelectorAll('.protocol').forEach(p=>p.textContent="+JSONObject.quote(about)+")",null);
                applyStoredImport(DevicePanel.this);
            }
        });

        BluetoothManager manager = (BluetoothManager)getSystemService(BLUETOOTH_SERVICE);
        adapter = manager == null ? null : manager.getAdapter();
        web.loadUrl(origin + "index.html");

        control.postDelayed(queryTick,50);
        control.postDelayed(motorTick,50);
    }

    private void scheduleReceiveDrain(){if(!closed&&receiveDrainScheduled.compareAndSet(false,true))main.postDelayed(drainReceived,16);}
    private final Runnable drainReceived=new Runnable(){public void run(){
        if(closed){receiveDrainScheduled.set(false);return;}
        int session=generation,page=pageGeneration;JSONArray raw=new JSONArray(),samples=new JSONArray();String key=detailKey;
        for(TelemetryInbox.Frame frame:received.drain(128,!telemetryDeliveryPending,ready)){
            if(!currentReceipt(frame.source,frame.session)||!ready)continue;
            processReceived(frame,raw,samples,key);
        }
        uiDropped=received.dropped();
        if(pageReady&&(raw.length()>0||samples.length()>0)){
            String type=samples.length()>0?"motorSamples":"packets";
            JSONArray batch=samples.length()>0?samples:raw;
            JSONObject data=obj("items",batch,"dropped",uiDropped,"key",key,"packets",samples.length()>0?raw:new JSONArray(),"sentAt",System.currentTimeMillis());
            telemetryDeliveryPending=true;
            web.evaluateJavascript("window.onNative("+JSONObject.quote(type)+","+data+")",value->{if(session!=generation||page!=pageGeneration||closed)return;telemetryDeliveryPending=false;if(received.pending(true,ready))scheduleReceiveDrain();});
        }
        receiveDrainScheduled.set(false);
        if(received.pending(!telemetryDeliveryPending,ready))scheduleReceiveDrain();
    }};
    private JSONObject obj(Object... pairs) {
        JSONObject out = new JSONObject();
        try { for (int i = 0; i < pairs.length; i += 2) out.put((String)pairs[i], pairs[i + 1]); }
        catch (JSONException e) { throw new IllegalArgumentException(e); }
        return out;
    }
    private void emit(String type, JSONObject data) {
        int session=generation;if(data.has("age"))try{data.put("sentAt",System.currentTimeMillis());}catch(JSONException ignored){}
        Runnable delivery=()->{if(!closed&&pageReady&&session==generation)web.evaluateJavascript("window.onNative("+JSONObject.quote(type)+","+data.toString()+")",null);};
        if(Looper.myLooper()==Looper.getMainLooper())delivery.run();else main.post(delivery);
    }
    private void state(String value, String message) {
        if(Looper.myLooper()!=Looper.getMainLooper()){int session=generation;main.post(()->{if(session==generation)state(value,message);});return;}
        if (closed) return;
        connectionMessage=message;
        label = value.equals("ready") ? "已连接" : value.equals("connecting") ? "连接中" : value.equals("scanning") ? "扫描中" : "未连接";
        if(value.equals("ready")||value.equals("idle"))finishReconnectAttempt(this,value.equals("ready"),message);
        renderTabs();updateScreenHold();
        emit("state", obj("value", value, "message", message, "transport",connectionMode,"name", deviceName + (connectionMode.equals("wifi")?" · "+networkIp:address.isEmpty()?"":" · "+address)));
    }
    private void error(String message) { emit("error", obj("message", message)); }
    private void manualRejected(String code,String message) {
        emit("writeDone",obj("success",false,"code",code,"message",message));
        error(message);
    }
    private class Bridge extends ThemeBridge {
        @JavascriptInterface public void connectionMode(String mode){main.post(()->chooseConnectionMode(mode));}
        @JavascriptInterface public void networkState(){main.post(()->DevicePanel.this.networkState());}
        @JavascriptInterface public void wifiConfigure(int operation,String ssid,String password){main.post(()->configureWifi(operation,ssid,password));}
        @JavascriptInterface public void hostWifiScan(){main.post(()->requestHostWifiScan(DevicePanel.this));}
        @JavascriptInterface public void connectLan(String ip){main.post(()->DevicePanel.this.connectLan(ip));}
        @JavascriptInterface public void firmwareUpdate(){main.post(()->requestFirmware(DevicePanel.this));}

        @JavascriptInterface public void showDetail(String key){int session=generation;main.post(()->{if(closed||session!=generation)return;boolean found=false;for(int i=0;i<snapshot.length();i++)if(key.equals(snapshot.optJSONObject(i).optString("key")))found=true;if(!found)return;detailKey=key;select(DevicePanel.this);});}
        @JavascriptInterface public void setChartFullscreen(boolean enabled){int session=generation;String motorKey=detailKey;main.post(()->{if(closed||session!=generation||!motorKey.equals(detailKey))return;if(enabled)enterChartFullscreen(DevicePanel.this,session,motorKey);else if(chartPanel==DevicePanel.this&&chartMotorKey.equals(motorKey))exitChartFullscreen(false);});}
        @JavascriptInterface public void leaveDetail(){int session=generation;main.post(()->{if(closed||session!=generation)return;if(chartPanel==DevicePanel.this)exitChartFullscreen(true);detailKey="";for(DevicePanel p:panels)p.configureTelemetry();renderTabs();});}
        @JavascriptInterface public void home(){main.post(()->showHome());}
        @JavascriptInterface public void setDeveloperMode(boolean enabled){main.post(()->{if(!closed)requestDeveloperMode(DevicePanel.this,enabled);});}
        @JavascriptInterface public void motorControl(String json){int session=generation;control.post(()->motorCommand(json,session));}
        @JavascriptInterface public void setMonitorVisible(boolean visible){int session=generation;main.post(()->{if(closed||session!=generation||monitorVisible==visible)return;monitorVisible=visible;configureTelemetry();});}
        @JavascriptInterface public void dashboard(String json) { main.post(()->{
            if(closed||!pageReady||json==null||json.length()>65536)return;
            try{JSONArray list=new JSONArray(json);if(list.length()<=32){JSONArray rules=new JSONArray();for(int i=0;i<list.length();i++){JSONObject motor=list.getJSONObject(i);rules.put(motor.getString("key")+"|"+motor.optInt("sampleHz",100)+"|"+motor.optBoolean("portFeedback"));}String signature=rules.toString();snapshot=list;snapshotTime=SystemClock.elapsedRealtime();if(!registrySignature.equals(signature)){registrySignature=signature;configureTelemetry();}scheduleHomeUpdate();}}catch(JSONException ignored){}
        }); }
        @JavascriptInterface public void scan() { int epoch=connectionEpoch;main.post(() -> {if(epoch==connectionEpoch){if(connectionMode.equals("wifi"))scanLan();else beginScan();}}); }
        @JavascriptInterface public void connect(String address) { int epoch=connectionEpoch;main.post(() -> {if(epoch==connectionEpoch){if(address.startsWith("wifi:"))connectLan(address.substring(5));else connectDevice(address);}}); }
        @JavascriptInterface public void disconnect() { main.post(() -> { disconnectDevice(); state("idle", "已断开连接"); }); }
        @JavascriptInterface public void setPolling(String key,int motorId,boolean enabled,int hz){int session=generation;control.post(()->{synchronized(transportLock){
            if(closed||session!=generation)return;
            long now=SystemClock.elapsedRealtime();
            if(!enabled){boolean pending=queries.disable(key);queryStatus(key,false,pending?"正在关闭查询，等待设备确认…":queries.canEnable(now)?"查询未开启":"等待已有停止确认或租约到期后再开启",pending);return;}
            if(!ready||!pageReady){queryStatus(key,false,"请先连接 ESP32");return;}
            if(configBusy||now<settingsHoldUntil){queryStatus(key,false,"请等待设备设置完成");return;}
            if(!devicePolling){queryStatus(key,false,"请先更新 ESP32 固件，才能使用可调频率查询");return;}
            if(!queries.canEnable(now)){queryStatus(key,false,"正在停止查询，请等待停止确认或查询租约到期后重开");return;}
            if(!queries.enable(key,motorId,hz,now)){queryStatus(key,false,"无法开启：电机 ID 重复、无效或超过数量限制");return;}
            queryStatus(key,false,"正在应用 "+hz+" Hz…",true);
        }});}
        @JavascriptInterface public void send(String hex) { int session=generation;control.post(() -> {synchronized(transportLock){
            if(closed||session!=generation)return;
            if(hex!=null&&hex.matches("(?i)0118[0-9a-f]{36}")){writePacket(hex,null);return;}
            if(hex==null||!hex.matches("[0-9a-fA-F]{40}")){
                manualRejected("CAN_COMMAND_INVALID","指令格式错误");return;
            }
            byte[] candidate=new byte[20];
            for(int i=0;i<20;i++)candidate[i]=(byte)Integer.parseInt(hex.substring(i*2,i*2+2),16);
            String rejection=MonitorCommands.manualRejection(candidate);
            if(rejection!=null){
                rejectTx(rejection,"CAN 命令字段无效",read32(candidate,16),MonitorCommands.channel(candidate));
                return;
            }
            if(candidate[1]==0x10||candidate[1]==0x1e){
                queueManual(candidate);
                return;
            }
            if(motor.active()||motor.stopping()){error("电机控制中，请先停止电机再修改设备设置");return;}
            clearQueries("设备设置变化，已停止续租；正在确认设备停止，完成后可重新开启");settingsHoldUntil=SystemClock.elapsedRealtime()+7000;
            settingType=0;settingToken=0;
            if(hex!=null&&hex.matches("[0-9a-fA-F]{40}")){settingType=Integer.parseInt(hex.substring(2,4),16);for(int i=0;i<4;i++)settingToken|=Integer.parseInt(hex.substring(32+i*2,34+i*2),16)<<(8*i);}
            writePacket(hex,null);
        }}); }

    }
    private boolean permissions() {
        if (Build.VERSION.SDK_INT >= 31)
            return checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }
    private void beginScan() {
        if (closed||!foreground) return;
        if(!pageReady||configBusy){error("配置处理中，请稍后连接");return;}
        if(reconnectGate.pending()||reconnectGate.prompting()){error("请先完成首页的连接操作");return;}
        if(manualPermissionWaiting||manualEnableWaiting){error("请先完成当前的蓝牙权限操作");return;}
        if(permissionPanel!=null&&permissionPanel!=this){error("请先完成其他设备的蓝牙权限操作");return;}
        if (adapter == null) { error("这台手机不支持蓝牙"); return; }
        if (!permissions()) {
            permissionPanel = this;
            manualPermissionWaiting=true;
            try{requestPermissions(Build.VERSION.SDK_INT >= 31 ? new String[]{Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT} : new String[]{Manifest.permission.ACCESS_FINE_LOCATION}, RequestCodes.BLE_PERMISSION);}catch(Exception e){manualPermissionWaiting=false;permissionPanel=null;error("无法申请蓝牙权限，请在系统设置允许");}
            return;
        }
        try {
            if (!adapter.isEnabled()) { permissionPanel = this;manualEnableWaiting=true; startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), RequestCodes.BLE_ENABLE); return; }
            if (Build.VERSION.SDK_INT < 31) {
                LocationManager lm = (LocationManager)getSystemService(LOCATION_SERVICE);
                if (lm != null && !lm.isProviderEnabled(LocationManager.GPS_PROVIDER) && !lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                    error("Android 8–11 扫描 BLE 需要开启系统定位；开启后请重新扫描");
                    startActivity(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)); return;
                }
            }
            for (DevicePanel panel : panels) if (panel != this && panel.scanning) {
                panel.stopScan(); panel.state("idle", "扫描已停止，可重新扫描");
            }
            finishReconnectAttempt(this,false,"已改为手动扫描");disconnectDevice();
            devices.clear();scanNames.clear();
            emit("scanStart", obj());
            scanner = adapter.getBluetoothLeScanner();
            if (scanner == null) { error("蓝牙扫描器不可用，请重新开启蓝牙"); return; }
            scanning = true;
            state("scanning", "正在寻找附近的 CAN 设备…");
            ScanFilter filter = new ScanFilter.Builder().setServiceUuid(new ParcelUuid(SERVICE)).build();
            scanner.startScan(Collections.singletonList(filter), new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(), scanCallback);
            int token = generation;
            main.postDelayed(() -> { if (token == generation && scanning) { stopScan(); state("idle", devices.isEmpty() ? "未发现设备，请确认 ESP32 已上电" : "扫描完成，请选择设备"); } }, 12000);
        } catch (Exception e) {if(permissionPanel==this){permissionPanel=null;manualPermissionWaiting=manualEnableWaiting=false;}stopScan(); state("idle", "扫描失败"); error("扫描失败：" + e.getMessage()); }
    }
    private void stopScan() {
        if (scanning && scanner != null) try { scanner.stopScan(scanCallback); } catch (Exception ignored) {}
        scanning = false;
    }
    private final ScanCallback scanCallback = new ScanCallback() {
        @Override public void onScanResult(int type, ScanResult result) { main.post(() -> {
            if (!scanning) return;
            BluetoothDevice device = result.getDevice();
            String address = device.getAddress();
            devices.put(address, device);
            String name = result.getScanRecord() == null ? null : result.getScanRecord().getDeviceName();
            scanNames.put(address,name==null?"ESP32-CAN":name);
            emit("device", obj("address", address, "name", name == null ? "ESP32-CAN" : name, "rssi", result.getRssi()));
        }); }
        @Override public void onScanFailed(int code) { main.post(() -> { scanning = false; state("idle", "扫描失败，错误码 " + code); }); }
    };
    private void connectDevice(String address) {
        if (closed||!foreground) return;
        if(firmwareTarget.owns(this)){error("固件升级进行中，请等待结果后再连接");return;}
        if(!pageReady||configBusy){error("配置处理中，请稍后连接");return;}
        if(reconnectGate.pending()||reconnectGate.prompting()){error("请先完成首页的连接操作");return;}
        address=ReconnectHistory.normalize(address);
        BluetoothDevice device = devices.get(address);
        if (device == null) { error("请先扫描并选择设备"); return; }
        startConnection(device,address,scanNames.getOrDefault(address,"ESP32-CAN"),false);
    }
    private void startConnection(BluetoothDevice device,String address,String name,boolean batch) {
        if(closed||!foreground||!pageReady||configBusy){if(batch){reconnectFailed++;reconnectResults.put(slot,"页面或配置处理中，请稍后重试");}return;}
        if(ready||gatt!=null||lanConnecting){if(batch)reconnectResults.put(slot,"已连接或正在连接，已跳过");return;}
        if(!connectionPermission()){if(batch){reconnectFailed++;reconnectResults.put(slot,"蓝牙连接权限已失效");}else error("需要附近设备权限，请先扫描授权");return;}
        int owner=ReconnectHistory.claimingSlot(reconnectChannels(),address,slot);
        if(owner!=0){String message="该分析仪已在设备 "+owner+" 连接，请切换到设备 "+owner+" 操作";if(batch)reconnectResults.put(slot,message);else error(message);return;}
        boolean preserveRetry=bleRetrying,retryWait=bleRetryWait;
        disconnectDevice();
        bleRetryWait=retryWait;
        bleDevice=device;bleBatch=batch;if(!preserveRetry)bleTransientRetries=0;bleRetrying=false;
        if(!networkAddress.isEmpty()&&!networkAddress.equals(address))clearNetworkIdentity();
        connectionMode="ble";
        this.address = address;
        deviceName = name;
        history.begin(address);
        getPreferences(MODE_PRIVATE).edit().putString("name_"+slot,deviceName).putString("address_"+slot,address).apply();
        if(batch)reconnectAttempts.add(this);
        state("connecting", "正在连接并订阅 CAN 数据…");
        try {
            gatt = device.connectGatt(MainActivity.this, false, callback, BluetoothDevice.TRANSPORT_LE);
            if(gatt==null){fail("蓝牙无法创建连接，请重新开启蓝牙后重试");return;}
            bleRetryWait=false;updateScreenHold();
            int token = generation;
            main.postDelayed(() -> {
                if (token == generation && !ready && gatt != null && !retryTransientBle(8))
                    fail("连接超时，请靠近设备重试");
            }, 15000);
        } catch (Exception e) { fail("连接失败：" + e.getMessage()); }
    }
    private boolean retryTransientBle(int status) {
        if(status!=8||closed||!foreground||!pageReady||configBusy||bleDevice==null||bleTransientRetries>=1||gatt==null)return false;
        bleTransientRetries++;
        BluetoothDevice device=bleDevice;String target=address,name=deviceName;boolean batch=bleBatch;
        disconnectDevice();
        bleRetryWait=true;
        state("connecting","蓝牙连接短暂超时，正在重试（2/2）…");
        int token=generation;
        main.postDelayed(()->{
            if(token!=generation)return;
            if(!closed&&foreground&&!ready&&gatt==null){
                bleRetrying=true;
                startConnection(device,target,name,batch);
            }
            if(gatt==null)bleRetryWait=false;
            updateScreenHold();
        },800);
        return true;
    }
    private void disconnectDevice() {
        releaseMotorBeforeDisconnect();
        deviceUart=false;
        bleRetrying=false;bleRetryWait=false;
        discoveryGeneration++;
        WifiProvisioner pending=provisioner;if(pending!=null)pending.cancel();provisioner=null;
        LanTransport oldLan=lan;lan=null;lanConnecting=false;if(oldLan!=null)oldLan.close();
        BluetoothGatt old;
        synchronized(transportLock){
            imuSupported=false;devicePolling=false;homeTelemetrySupported=false;detailSupported=false;detailMaxHz=0;busLoadActive=false;telemetry.reset();
            generation++;lanWrite.clear();legacyClassicChannel=false;fdSupported=false;manualWrites.clear("CAN_WRITE_CANCELLED","连接已断开，CAN 发送结果未知");
            for(CanTxResult tx:manualPending.values())rejectTx("CAN_RESULT_UNKNOWN","连接已断开，命令结果未知",tx.token,tx.channel);
            for(FdAssembly group:fdAssemblies.values())rejectTx("CAN_FD_INCOMPLETE","连接已断开，分片未提交",read32(group.header,16),MonitorCommands.channel(group.header));
            manualPending.clear();fdAssemblies.clear();
            motorInFlight=false;motor.reset();
            for(String key:queries.keys())queryStatus(key,false,"连接已断开，查询已停止");queries.reset();queryUiVersions.clear();controlEvents.clear();settingsHoldUntil=0;
            ready=false;deviceWifiMode=false;writing=false;writer=null;subscriptionDescriptor=null;awaitingNotificationMtu=false;notificationUuid=NOTIFY;currentQueryWrite=null;telemetryWrite=queryWrite=false;telemetryRetryAt=0;history.failed();
            old=gatt;gatt=null;bleCounters=null;
            emit("busLoadReset",obj());
        }
        closeChartForDisconnectedPanel(this);
        stopScan();
        int session=generation;Runnable cleanup=()->{if(session==generation){received.clear();telemetryDeliveryPending=false;receiveDrainScheduled.set(false);main.removeCallbacks(drainReceived);main.removeCallbacks(priorityTask);linkPriority.reset();}};if(Looper.myLooper()==Looper.getMainLooper())cleanup.run();else main.post(cleanup);
        if(old!=null){try{old.disconnect();}catch(Exception ignored){}old.close();}
    }
    private void fail(String message) { disconnectDevice(); state("idle", message); error(message); }
    private void subscribeNotifications(BluetoothGatt g){
        if(g!=gatt||closed||ready)return;
        BluetoothGattService service=g.getService(SERVICE);
        BluetoothGattCharacteristic notifier=service==null?null:service.getCharacteristic(notificationUuid);
        if(notifier==null||!g.setCharacteristicNotification(notifier,true)){fail("CAN 特征配置失败");return;}
        BluetoothGattDescriptor descriptor=notifier.getDescriptor(CCCD);
        if(descriptor==null){fail("设备缺少通知订阅描述符");return;}
        subscriptionDescriptor=descriptor;
        boolean ok;
        if(Build.VERSION.SDK_INT>=33)ok=g.writeDescriptor(descriptor,BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)==BluetoothStatusCodes.SUCCESS;
        else {descriptor.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);ok=g.writeDescriptor(descriptor);}
        if(!ok)fail("无法订阅 CAN 数据");
    }
    private final BluetoothGattCallback callback = new BluetoothGattCallback() {
        @Override public void onConnectionStateChange(BluetoothGatt g, int status, int newState) { main.post(() -> {
            if (g != gatt) return;
            if (status != BluetoothGatt.GATT_SUCCESS || newState == BluetoothProfile.STATE_DISCONNECTED) {
                if(retryTransientBle(status))return;
                disconnectDevice(); state("idle", "连接已断开（" + status + "），可重新扫描连接"); return;
            }
            if (newState == BluetoothProfile.STATE_CONNECTED && !g.discoverServices()) fail("无法发现 BLE 服务");
        }); }
        @Override public void onServicesDiscovered(BluetoothGatt g, int status) { main.post(() -> {
            if (g != gatt) return;
            BluetoothGattService service = g.getService(SERVICE);
            if (status != 0 || service == null) { fail("设备没有 CAN Scope 服务，请检查固件"); return; }
            writer = service.getCharacteristic(WRITE);
            if(writer==null){fail("CAN 特征配置失败");return;}
            notificationUuid=BleNotifications.select(service.getCharacteristic(BleNotifications.COMPACT)!=null,service.getCharacteristic(BleNotifications.BATCH)!=null);
            bleCounters=new BleNotifications.Counters(notificationUuid,service.getCharacteristic(BleNotifications.DIAGNOSTICS)!=null);
            if(!notificationUuid.equals(BleNotifications.LEGACY)){
                // Serialize MTU and CCCD operations. Never overlap a pending
                // negotiation with a descriptor write or any CAN command.
                awaitingNotificationMtu=true;
                if(g.requestMtu(247)){
                    main.postDelayed(()->{if(g==gatt&&awaitingNotificationMtu){awaitingNotificationMtu=false;fail("蓝牙 MTU 协商超时，请重新连接");}},5000);
                    return;
                }
                awaitingNotificationMtu=false;
            }
            subscribeNotifications(g);
        }); }
        @Override public void onMtuChanged(BluetoothGatt g,int mtu,int status){main.post(()->{
            if(g!=gatt)return;
            if(status==BluetoothGatt.GATT_SUCCESS&&bleCounters!=null)bleCounters.mtu=mtu;
            if(!awaitingNotificationMtu)return;
            awaitingNotificationMtu=false;
            // Failed negotiation keeps MTU23 valid: firmware emits one frame.
            subscribeNotifications(g);
        });}
        @Override public void onDescriptorWrite(BluetoothGatt g, BluetoothGattDescriptor descriptor, int status) { main.post(() -> {
            if (g != gatt||descriptor!=subscriptionDescriptor||!CCCD.equals(descriptor.getUuid())||descriptor.getCharacteristic()==null||!notificationUuid.equals(descriptor.getCharacteristic().getUuid())) return;
            if (status != 0) { fail("订阅失败：" + status); return; }
            synchronized(transportLock){if(g!=gatt||ready)return;ready=true;subscriptionDescriptor=null;if(history.subscribed(address,deviceName))saveReconnectHistory();}
            updatePriority();
            state("ready", "已连接 · 正在接收实时数据");
            scheduleReceiveDrain();
        }); }
        @Override public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic characteristic, byte[] value) {
            receiveNotification(g,characteristic,value);
        }
        @Override public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic characteristic) {
            if(Build.VERSION.SDK_INT<33)receiveNotification(g,characteristic,characteristic.getValue());
        }
        @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,byte[] value,int status){networkRead(g,c,value,status);}
        @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int status){if(Build.VERSION.SDK_INT<33)networkRead(g,c,c.getValue(),status);}
        private void networkRead(BluetoothGatt g,BluetoothGattCharacteristic c,byte[] value,int status){if(NETWORK.equals(c.getUuid()))main.post(()->{WifiProvisioner p=provisioner;if(g==gatt&&p!=null&&p.gatt==g)p.readResult(status,value);});}
        @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic characteristic,int status){
            if(NETWORK.equals(characteristic.getUuid())){main.post(()->{WifiProvisioner p=provisioner;if(g==gatt&&p!=null&&p.gatt==g)p.written(status);});return;}
            if(WRITE.equals(characteristic.getUuid())){
                enqueueControl(g,status,null,SystemClock.elapsedRealtime());
            }
        }

    };
    private void receiveNotification(BluetoothGatt g,BluetoothGattCharacteristic characteristic,byte[] value){
        BleNotifications.Counters stats=bleCounters;
        if(stats==null||g!=gatt||!notificationUuid.equals(characteristic.getUuid()))return;
        int decoded=BleNotifications.dispatch(value,stats.characteristic,p->receive(g,p));
        stats.record(decoded,BleNotifications.compactHeader(value));
    }
    private boolean currentReceipt(Object source,int session){
        return !closed&&session==generation&&source!=null&&(source==lan||source==gatt);
    }
    private void receiveOverflow(Object source,int session){
        synchronized(overflowLock){
            if(!currentReceipt(source,session)||(overflowSource==source&&overflowSession==session))return;
            overflowSource=source;overflowSession=session;
        }
        main.post(()->{if(currentReceipt(source,session))fail("设备状态队列拥塞，请重新连接");});
    }
    private void receiveManual(byte[] data){
        CanTxResult pending=manualPending.get(read32(data,16));
        if(pending!=null){pending.receive(data);finishManual(pending);}
    }
    private void receive(BluetoothGatt g, byte[] data) {
        int session=generation;
        if(closed||g==null||g!=gatt||data==null||data.length!=20||data[0]!=1)return;
        if(data[1]==17){boolean wifi=data[2]!=0;main.post(()->{
            if(session!=generation||g!=gatt||wifi==deviceWifiMode)return;
            synchronized(transportLock){motor.end("设备通信模式已切换，电机控制已停止");deviceWifiMode=wifi;for(String key:queries.keys())queryStatus(key,false,"设备通信模式已切换，查询已停止");queries.reset();telemetry.reset();devicePolling=homeTelemetrySupported=false;writing=false;currentQueryWrite=null;received.clear();}
            state("ready",wifi?"设备为 Wi-Fi 模式：蓝牙可配网；接收数据请切换 App 通信方式":"设备已切回蓝牙，可重新开启查询");emit("deviceMode",obj("wifi",wifi));
        });return;}
        long arrived=SystemClock.elapsedRealtime();
        if(data[1]==8||data[1]==MotorControl.GUARD_EVENT){offerControl(new ControlEvent(g,session,0,data.clone(),arrived));return;}
        if(LanIngress.manualReply(data)){
            synchronized(transportLock){
                if(!currentReceipt(g,session))return;
                receiveManual(data);
            }
        }
        if(!received.offer(data,g,session,arrived)){
            receiveOverflow(g,session);return;
        }
        scheduleReceiveDrain();
    }
    private void processReceived(TelemetryInbox.Frame frame,JSONArray raw,JSONArray samples,String batchKey){
        byte[] data=frame.data;long age=Math.max(0,SystemClock.elapsedRealtime()-frame.arrived);
        String value=packetHex(data);
            if(data[1]==28){
                synchronized(transportLock){
                    legacyClassicChannel=data[3]==3 && data[8]==2 && data[9]==0 && (data[10]&255)<=16;
                    fdSupported=data[2]==2&&(data[14]&1)!=0&&(data[15]&3)!=0;
                }
            }
            if(data[1]==21){synchronized(transportLock){
                boolean next=data[2]==1;
                // Firmware flushes the guard's stop frames before UART owns the lane.
                if(next)motor.end("设备已切换到 UART 数据，电机控制已停止");
                if(next!=deviceUart){deviceUart=next;clearQueries("数据类型改变，查询已停止");if(next){detailKey="";busLoadActive=false;}else configureTelemetry();}
            }}
            if(settingType!=0&&(data[1]==5||data[1]==7||data[1]==22))synchronized(transportLock){
                if(settingType==0x13&&data[1]==7&&data[2]!=0)settingsHoldUntil=0;
                if((settingType==0x12&&data[1]==5)||(settingType==0x19&&data[1]==22)){int token=(data[16]&255)|((data[17]&255)<<8)|((data[18]&255)<<16)|((data[19]&255)<<24);if(token==settingToken&&token!=0)settingsHoldUntil=0;}
            }
            if(data[1]==15){synchronized(transportLock){imuSupported=(data[2]&1)!=0;configureTelemetry();updateHome();}return;}
            if(data[1]==5){synchronized(transportLock){devicePolling=(data[3]&8)!=0;homeTelemetrySupported=(data[3]&64)!=0;detailSupported=(data[3]&128)!=0;int max=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN).getInt(12);detailMaxHz=detailSupported&&max>=1&&max<=1000?max:0;configureTelemetry();}}
            if(data[1]==16){synchronized(transportLock){
                Integer[] values=telemetry.temperatures(data);
                if(values!=null){
                    JSONArray temperatures=new JSONArray();for(Integer temperature:values)temperatures.put(temperature==null?JSONObject.NULL:temperature);
                    emit("motorTemperatures",obj("start",data[2]&255,"count",data[3]&255,"temperatures",temperatures,"age",age));
                }
                return;
            }}
            if(data[1]==9||data[1]==10){synchronized(transportLock){
                java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN);
                int revision=b.getInt(16);
                if(telemetry.accept(revision)){
                    if(data[1]==10){telemetry.acknowledge(revision);received.discardData();busLoadActive=wantsBusLoad&&data[2]==0;emit("telemetryMode",obj("quiet",data[2]==1,"mode",data[2]&255,"hz",b.getInt(8)));}
                    else emit("onlineSummary",obj("online",b.getInt(4),"seen",b.getInt(8),"count",data[3]&255,"age",age));
                }
                return;
            }}
            if(data[1]==11){synchronized(transportLock){
                int revision=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN).getInt(4);
                if(selected==this&&!detailKey.isEmpty()&&telemetry.accept(revision)){
                    if(detailKey.equals(batchKey))samples.put(obj("hex",value,"age",age));
                }
                return;
            }}
            if(data[1]==12){synchronized(transportLock){
                java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN);
                if(selected==this&&!detailKey.isEmpty()&&telemetry.accept(b.getInt(16)))emit("motorRates",obj("key",detailKey,"received",b.getInt(4),"sampled",b.getInt(8),"elapsed",b.getInt(12),"age",age));
                return;
            }}
            if(data[1]==13||data[1]==14||data[1]==0x22){
                // Device-wide load is independent of the lossy raw-frame queue.
                // Only a confirmed full-telemetry channel may display this window.
                if(selected==this&&detailKey.isEmpty()&&busLoadActive)emit(data[1]==14?"busRates":"busLoad",obj("hex",value,"age",age));
                return;
            }
            if(data[1]==7&&data[2]!=2&&(data[3]&255)>0&&(data[3]&255)<=16){
                String reportedName=new String(data,4,data[3]&255,java.nio.charset.StandardCharsets.UTF_8);
                if(!reportedName.equals(deviceName)){deviceName=reportedName;getPreferences(MODE_PRIVATE).edit().putString("name_"+slot,deviceName).apply();}
                if(history.renamed(address,reportedName))saveReconnectHistory();
                emit("deviceInfo",obj("name",deviceName+" · "+(lan!=null?networkIp:address)));updateHome();
            }
            // Old queued raw packets cannot enter a motor detail page.
            if(!HomeTelemetry.queuedRawAccept(data,selected!=null&&!selected.detailKey.isEmpty(),
                    rawMotorView&&selected==this,detailDm,detailPort,detailFeedback))return;
            raw.put(obj("hex",value,"age",age));
    }
    private void writePacket(String hex,FeedbackQueries.Request queryRequest) {
        long now=SystemClock.elapsedRealtime();
        if(deviceWifiMode){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else error("设备当前为 Wi-Fi 模式；请切换 App 通信方式，或把设备切回蓝牙");return;}
        if(!ready||(lan==null&&(gatt==null||writer==null))||writing||motorInFlight||networkBusy()||manualWrites.queued()>0){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else error(writing?"上一项设置正在保存，请稍后重试":"请先连接 ESP32");return;}
        if(hex==null||!hex.matches("[0-9a-fA-F]{40}")){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else error("指令格式错误");return;}
        byte[] data=new byte[20];for(int i=0;i<20;i++)data[i]=(byte)Integer.parseInt(hex.substring(i*2,i*2+2),16);
        if(!MonitorCommands.allowed(data)){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else error("监控版仅支持设备设置和达妙反馈查询");return;}
        if(deviceUart && (data[1]==0x10||data[1]==0x12||data[1]==0x20||(data[1]==0x14&&java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN).getInt(8)!=0))){error("当前为 UART 数据，请先在远程设置切回 CAN");return;}
        // Reserve the callback identity before calling Android: callbacks may
        // arrive on another thread before writeCharacteristic returns.
        writeSequence++;
        boolean ok;
        try{
            if(lan!=null)ok=sendLan(data);
            else if(Build.VERSION.SDK_INT>=33)ok=gatt.writeCharacteristic(writer,data,BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT)==BluetoothStatusCodes.SUCCESS;
            else{writer.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);writer.setValue(data);ok=gatt.writeCharacteristic(writer);}
        }catch(Exception e){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else error("蓝牙写入失败："+e.getMessage());return;}
        if(!ok){if(queryRequest!=null)queryFailure(queries.rejected(queryRequest,now));else{if(data[1]==0x16||data[1]==0x17){telemetry.failed();telemetryRetryAt=now+200;}else error("蓝牙繁忙，请重试");}return;}
        writing=true;telemetryWrite=data[1]==0x16||data[1]==0x17;queryWrite=queryRequest!=null;
        currentQueryWrite=queryRequest;writeDeadline=now+6000;
        if(queryRequest!=null)queries.submitted(queryRequest,now);
    }
    void shutdown() {
        if(chartPanel==this)exitChartFullscreen(true);
        cancelConfirm();releaseMotorBeforeDisconnect();closed = true; pageReady = false;
        disconnectDevice(); main.removeCallbacksAndMessages(null);control.removeCallbacksAndMessages(null);controlThread.quitSafely();
        web.removeJavascriptInterface("CanAndroid"); web.destroy();
    }
    private void saveReconnectHistory(){getPreferences(MODE_PRIVATE).edit().putString("last_success_address_"+slot,history.address()).putString("last_success_name_"+slot,history.name()).apply();}
    private void clearReconnectHistory(){clearNetworkIdentity();history.clear();getPreferences(MODE_PRIVATE).edit().remove("last_success_address_"+slot).remove("last_success_name_"+slot).apply();}

    }
}
