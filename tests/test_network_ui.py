"""Exercise the actual WebView assets with a mock native bridge."""
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];ASSETS=ROOT/'android/app/src/main/assets'
with sync_playwright() as p:
 browser=p.chromium.launch(args=['--no-sandbox'])
 context=browser.new_context(viewport={'width':412,'height':915},device_scale_factor=2)
 context.route('https://**/*',lambda r:r.fulfill(path=str(ASSETS/r.request.url.rsplit('/',1)[-1])))
 context.add_init_script('''window.calls=[];window.CanAndroid={send(h){calls.push(['send',h])},networkState(){},connectionMode(mode){calls.push(['mode',mode]);onNative('networkMode',{mode,paired:true,ip:'192.168.1.10'})},wifiConfigure(op,ssid,password){calls.push([op,ssid,password]);onNative('wifiResult',{busy:true,message:'正在安全配网'})},connectLan(ip){calls.push(['lan',ip])},scan(){}};''')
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
 page.reload();app_tab.click()
 assert page.evaluate("getAppAppearance()")=={'darkSurface':'gray','radius':'round','contrast':'high'}
 assert page.locator('#radiusControl [data-appearance-value="round"]').get_attribute('aria-pressed')=='true'
 assert page.evaluate("getAppAccent()")=='#12AB34'
 page.locator('.appearance-reset').click()
 assert page.evaluate("[getAppTheme(),getAppAccent(),getAppAppearance()]")==['auto','#65E6CB',{'darkSurface':'black','radius':'standard','contrast':'standard'}]
 assert page.evaluate("['darkSurface','radius','contrast'].some(k=>k in document.documentElement.dataset)")==False
 page.evaluate("setAppTheme('dark')")
 page.locator('.tab[data-tab="settings"]').click()
 assert device_settings.is_visible() and app_settings.is_hidden()
 assert device_settings.locator('#themeModeControl, #accentControl, #rxLimit, #txLimit').count()==0
 assert app_settings.locator('#wifiSsid, #busBitrate, #remoteData').count()==0
 assert page.locator('#wifiScan').is_disabled()
 page.evaluate("onNative('state',{value:'ready',name:'ESP32-CAN'});onNative('networkMode',{mode:'ble',paired:false})")
 assert page.locator('#wifiScan').is_enabled()
 page.locator('#wifiSsid').fill('测试网络');page.locator('#wifiPassword').fill('short');page.locator('#wifiSave').click()
 assert not page.evaluate('calls.length')
 page.locator('#wifiPassword').fill('12345678');page.locator('#wifiSave').click()
 assert page.evaluate('calls.at(-1)')==[5,'测试网络','12345678']
 assert page.locator('#wifiPassword').input_value()=='' and page.locator('#wifiScan').is_disabled()
 assert page.locator('#connectionMode').is_disabled()
 page.evaluate("onNative('wifiResult',{busy:false,message:'Wi-Fi 已连接并保存'});onNative('wifiScan',{rows:[['3c7363726970743e',-40,3],['e4b8ade69687',-60,0]]})")
 assert page.locator('#wifiNetworks option').count()==3
 assert '<script>' in page.locator('#wifiNetworks').inner_text()
 assert page.locator('#wifiNetworks script').count()==0
 page.select_option('#wifiNetworks','中文');assert page.locator('#wifiSsid').input_value()=='中文'
 page.screenshot(path=str(ROOT/'android/dist/preview-network-settings.png'),full_page=True)
 page.select_option('#connectionMode','wifi');assert page.evaluate('calls.at(-1)')==['mode','wifi']
 assert page.locator('#transportBadge').inner_text()=='Wi-Fi' and page.locator('#wifiScan').is_disabled()
 page.evaluate("document.getElementById('deviceModal').hidden=false;onNative('device',{address:'wifi:192.168.1.10',name:'ESP32-CAN',rssi:0,transport:'wifi'})")
 assert page.locator('#lanManual').is_visible()
 assert page.locator('#deviceList').inner_text().endswith('Wi-Fi')
 page.evaluate("document.getElementById('lanIp').value='192.168.1.10';connectManualLan()")
 assert page.evaluate('calls.at(-1)')==['lan','192.168.1.10']
 page.evaluate("onNative('state',{value:'idle',message:'断开'})")
 assert not errors,errors
 browser.close()
print('Wi-Fi UI: mode choices, native calls, UTF-8 SSID, password validation/clearing, busy states, safe scan labels and manual IP PASS')
