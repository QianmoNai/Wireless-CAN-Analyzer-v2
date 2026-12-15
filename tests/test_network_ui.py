"""Exercise the actual WebView assets with a mock native bridge."""
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];ASSETS=ROOT/'android/app/src/main/assets'
with sync_playwright() as p:
 browser=p.chromium.launch(args=['--no-sandbox'])
 context=browser.new_context(viewport={'width':412,'height':915},device_scale_factor=2)
 context.route('https://**/*',lambda r:r.fulfill(path=str(ASSETS/r.request.url.rsplit('/',1)[-1])))
 context.add_init_script('''window.calls=[];window.CanAndroid={send(h){calls.push(['send',h])},networkState(){},connectionMode(mode){calls.push(['mode',mode]);onNative('networkMode',{mode,paired:true,ip:'192.168.1.10'})},wifiConfigure(op,ssid,password){calls.push([op,ssid,password]);onNative('wifiResult',{busy:true,message:'正在安全配网'})},connectLan(ip){calls.push(['lan',ip])},hostWifiScan(){calls.push(['hostWifiScan'])},scan(){}};''')
 page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto('https://app.local/index.html')
 app_tab=page.locator('.tab[data-tab="app-settings"]')
 app_settings=page.locator('#view-app-settings')
 device_settings=page.locator('#view-settings')
 app_tab.click()
 assert app_settings.is_visible() and device_settings.is_hidden()
 dark=app_settings.locator('[data-theme-option="dark"]')
 purple=app_settings.locator('[data-accent-option="#AF52DE"]')
 dark.click();purple.click()
 assert page.evaluate('calls')==[]
 assert page.evaluate("document.documentElement.dataset.theme")=="dark"
 assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--can-accent').trim()")=='#AF52DE'
 # Accent text is lifted for AA contrast on the dark surface; fills keep the chosen colour.
 assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ios-blue').trim()")=='#B45CE0'
 page.wait_for_timeout(300)  # buttons transition colour changes
 assert page.evaluate("getComputedStyle(document.querySelector('#connectButton')).color")=='rgb(255, 255, 255)'
 page.reload();app_tab.click()
 assert dark.get_attribute('aria-pressed')=='true' and purple.get_attribute('aria-pressed')=='true'
 assert page.evaluate("setAppAccent('bad');getAppAccent()") == '#65E6CB'
 # Custom colour and appearance options persist across reloads and reset cleanly.
 css=lambda name:page.evaluate(f"getComputedStyle(document.documentElement).getPropertyValue('{name}').trim()")
 page.evaluate("setAppAccent('#12AB34')")
 assert page.locator('#accentCustom').get_attribute('class').split().count('active')==1 and page.locator('#accentCustomLabel').inner_text()=='#12AB34'
 page.locator('#darkSurfaceControl [data-appearance-value="gray"]').click()
 page.locator('#radiusControl [data-appearance-value="round"]').click()
 page.locator('#contrastControl [data-appearance-value="high"]').click()
 assert css('--ios-bg')=='#1C1C1E' and css('--ios-radius-lg')=='22px' and css('--ios-muted')=='#D1D1D6'
 # Glass starts at 强; text size, density and motion start plain. All apply as attributes and survive a reload.
 assert page.evaluate("document.documentElement.dataset.glass")=='strong'
 assert page.locator('#glassControl [data-appearance-value="strong"]').get_attribute('aria-pressed')=='true'
 page.locator('#glassControl [data-appearance-value="off"]').click()
 assert page.evaluate("'glass' in document.documentElement.dataset") is False
 assert page.evaluate("getComputedStyle(document.querySelector('#view-app-settings .panel')).backdropFilter")=='none'
 base_font=page.evaluate("parseFloat(getComputedStyle(document.body).fontSize)")
 for key,value in [('glass','strong'),('fontSize','large'),('density','compact'),('motion','reduced')]:
  page.locator(f'#{key}Control [data-appearance-value="{value}"]').click()
 assert page.evaluate("[document.documentElement.dataset.glass,document.documentElement.dataset.fontSize,document.documentElement.dataset.density,document.documentElement.dataset.motion]")==['strong','large','compact','reduced']
 assert 'blur(28px)' in page.evaluate("getComputedStyle(document.querySelector('#view-app-settings .panel')).backdropFilter")
 assert page.evaluate("getComputedStyle(document.body,'::before').content")!='none'
 assert abs(page.evaluate("parseFloat(getComputedStyle(document.body).fontSize)")-base_font*1.15)<0.05
 assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('.tab')).transitionDuration)")<0.001
 assert page.evaluate("prefersReducedMotion()") is True
 page.reload();app_tab.click()
 assert page.evaluate("getAppAppearance()")=={'darkSurface':'gray','radius':'round','contrast':'high','glass':'strong','fontSize':'large','density':'compact','motion':'reduced'}
 assert page.locator('#radiusControl [data-appearance-value="round"]').get_attribute('aria-pressed')=='true'
 assert page.evaluate("getAppAccent()")=='#12AB34'
 page.locator('.appearance-reset').click()
 assert page.evaluate("[getAppTheme(),getAppAccent(),getAppAppearance()]")==['auto','#65E6CB',{'darkSurface':'black','radius':'standard','contrast':'standard','glass':'strong','fontSize':'standard','density':'standard','motion':'standard'}]
 assert page.evaluate("['darkSurface','radius','contrast','fontSize','density','motion'].some(k=>k in document.documentElement.dataset)")==False
 assert page.evaluate("document.documentElement.dataset.glass")=='strong'
 # 深色背景 in a light interface is dimmed with a note; picking one switches 界面模式 to 深色 instead of doing nothing.
 page.evaluate("setAppTheme('light')")
 assert page.locator('#darkSurfaceHint').is_visible() and 'theme-inactive' in page.locator('#darkSurfaceControl').get_attribute('class')
 page.locator('#darkSurfaceControl [data-appearance-value="gray"]').click()
 assert page.evaluate("[getAppTheme(),getAppAppearance().darkSurface,document.documentElement.dataset.theme]")==['dark','gray','dark']
 assert css('--ios-bg')=='#1C1C1E'
 assert page.locator('#darkSurfaceHint').is_hidden() and 'theme-inactive' not in (page.locator('#darkSurfaceControl').get_attribute('class') or '')
 assert page.locator('[data-theme-option="dark"]').get_attribute('aria-pressed')=='true'
 # The bottom bar stays pinned while the page scrolls, also on a short landscape screen; the page itself does not rubber-band.
 assert page.evaluate("getComputedStyle(document.documentElement).overscrollBehaviorY")=='none'
 for size in ({'width':412,'height':915},{'width':915,'height':412}):
  page.set_viewport_size(size)
  page.evaluate("window.scrollTo(0,0)")
  before=page.evaluate("document.querySelector('.app > .tabs').getBoundingClientRect().bottom")
  page.evaluate("window.scrollTo(0,document.documentElement.scrollHeight)")
  bar=page.evaluate("(()=>{const t=document.querySelector('.app > .tabs'),r=t.getBoundingClientRect();return {position:getComputedStyle(t).position,bottom:r.bottom,height:innerHeight,scrolled:scrollY,before:%s}})()" % before)
  assert bar['position']=='fixed' and abs(bar['bottom']-bar['height'])<1 and abs(bar['before']-bar['height'])<1, (size,bar)
  if size['height']<450: assert bar['scrolled']>0, (size,bar)
 page.set_viewport_size({'width':412,'height':915});page.evaluate("window.scrollTo(0,0)")
 page.locator('.appearance-reset').click()
 page.evaluate("setAppTheme('dark')")
 page.locator('.tab[data-tab="settings"]').click()
 assert device_settings.is_visible() and app_settings.is_hidden()
 assert device_settings.locator('#themeModeControl, #accentControl, #rxLimit, #txLimit').count()==0
 assert app_settings.locator('#wifiSsid, #busBitrate, #remoteData').count()==0
 # The phone / computer scans with its own radio: no device link is needed.
 assert page.locator('#wifiScan').is_enabled() and page.locator('#wifiSave').is_disabled()
 page.locator('#wifiScan').click()
 assert page.evaluate('calls')==[['hostWifiScan']] and page.locator('#wifiScan').is_disabled()
 page.evaluate('wifiHostScan()');assert page.evaluate('calls.length')==1  # no duplicate scan
 page.evaluate("onNative('hostWifiScan',{scanning:false,error:'请先打开手机 Wi-Fi，再扫描附近网络'})")
 assert page.locator('#wifiScan').is_enabled() and '打开手机 Wi-Fi' in page.locator('#wifiResult').inner_text()
 page.evaluate("calls.length=0;onNative('state',{value:'ready',name:'ESP32-CAN'});onNative('networkMode',{mode:'ble',paired:false})")
 # Connecting on the open device-settings page reads the remote settings exactly once; answer it.
 page.wait_for_function("calls.length===1")
 kind,query=page.evaluate('calls[0]');query=bytes.fromhex(query)
 assert kind=='send' and query[:16]==bytes([1,0x19])+bytes(14) and query[16:20]!=bytes(4)
 reply=bytearray(query);reply[1]=22;reply[8:12]=(115200).to_bytes(4,'little');page.evaluate('h=>processPacket(h)',reply.hex())
 assert not page.evaluate('deviceSettingsBusy')
 page.evaluate("calls.length=0")
 assert page.locator('#wifiScan').is_enabled() and page.locator('#wifiSave').is_enabled()
 page.locator('#wifiSsid').fill('测试网络');page.locator('#wifiPassword').fill('short');page.locator('#wifiSave').click()
 assert not page.evaluate('calls.length')
 page.locator('#wifiPassword').fill('12345678');page.locator('#wifiSave').click()
 assert page.evaluate('calls.at(-1)')==[5,'测试网络','12345678']
 assert page.locator('#wifiPassword').input_value()=='' and page.locator('#wifiScan').is_disabled()
 assert page.locator('#connectionMode').is_disabled()
 page.evaluate("onNative('wifiResult',{busy:false,message:'Wi-Fi 已连接并保存'})")
 # Retired device-scan rows are ignored; only host rows are listed.
 page.evaluate("onNative('wifiScan',{rows:[['4c6162',-40,3]]})")
 assert page.locator('#wifiNetworks option').count()==1
 page.locator('#wifiScan').click();assert page.evaluate('calls.at(-1)')==['hostWifiScan']
 page.evaluate('''onNative('hostWifiScan',{scanning:false,rows:[
  {ssid:'<script>',rssi:-40,secure:true,channel:36},{ssid:'中文',rssi:-60,secure:false,channel:6},
  {ssid:'Office',signal:72,secure:true,channel:11},{ssid:'',rssi:-30,secure:true,channel:1},
  {ssid:'x'.repeat(33),rssi:-30,secure:true,channel:1},{ssid:7,rssi:-30},null]})''')
 options=page.locator('#wifiNetworks option').all_inner_texts()
 assert len(options)==4,options
 assert options[1]=='<script> · -40 dBm · 5 GHz · CH 36' and options[2]=='中文 · -60 dBm · 2.4 GHz · CH 6 · 开放'
 assert options[3]=='Office · 信号 72% · 2.4 GHz · CH 11'
 assert page.locator('#wifiNetworks script').count()==0
 assert '本机找到 3 个 Wi-Fi' in page.locator('#wifiResult').inner_text() and page.locator('#wifiScan').is_enabled()
 page.locator('#wifiPassword').fill('leftover1')
 page.select_option('#wifiNetworks','中文');assert page.locator('#wifiSsid').input_value()=='中文'
 assert page.locator('#wifiPassword').input_value()=='' and '开放网络' in page.locator('#wifiResult').inner_text()
 page.select_option('#wifiNetworks','Office');assert page.locator('#wifiSsid').input_value()=='Office'
 assert page.evaluate("document.activeElement.id")=='wifiPassword'
 # A rescan keeps the user's current choice when it is still listed.
 page.evaluate("onNative('hostWifiScan',{scanning:false,rows:[{ssid:'Office',rssi:-50,secure:true,channel:11}]})")
 assert page.locator('#wifiNetworks').input_value()=='Office'
 page.evaluate("onNative('hostWifiScan',{scanning:false,rows:[]})")
 assert '未扫描到' in page.locator('#wifiResult').inner_text()
 page.evaluate("onNative('hostWifiScan',{scanning:false,rows:[{ssid:'<script>',rssi:-40,secure:true,channel:36},{ssid:'中文',rssi:-60,secure:false,channel:6}]})")
 page.select_option('#wifiNetworks','中文')
 page.screenshot(path=str(ROOT/'android/dist/preview-network-settings.png'),full_page=True)
 page.select_option('#connectionMode','wifi');assert page.evaluate('calls.at(-1)')==['mode','wifi']
 assert page.locator('#transportBadge').inner_text()=='Wi-Fi' and page.locator('#wifiSave').is_disabled() and page.locator('#wifiScan').is_enabled()
 page.evaluate("document.getElementById('deviceModal').hidden=false;onNative('device',{address:'wifi:192.168.1.10',name:'ESP32-CAN',rssi:0,transport:'wifi'})")
 assert page.locator('#lanManual').is_visible()
 assert page.locator('#deviceList').inner_text().endswith('Wi-Fi')
 page.evaluate("document.getElementById('lanIp').value='192.168.1.10';connectManualLan()")
 assert page.evaluate('calls.at(-1)')==['lan','192.168.1.10']
 page.evaluate("onNative('state',{value:'idle',message:'断开'})")
 assert not errors,errors
 browser.close()
print('Wi-Fi UI: mode choices, native calls, UTF-8 SSID, password validation/clearing, busy states, host Wi-Fi scan list (safe labels, open/secured, dBm or %), and manual IP PASS')
