"""Offline UI acceptance sequence; never opens a hardware transport."""
import json
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox, QToolBar
from .protocol import packet, can_command
from . import __version__


def run(app, window, output):
    checks = {}
    # Schema v2 reports the C5 dual-controller / TJA1051T/3 CAN-FD
    # capability used by the offline acceptance data.
    identity=bytes([1,28,2,3,2,0,2,2,2,0,4,1,3,7,1,3,0xe8,3,0x88,0x13]).hex()
    finished = False
    def js(source, callback=lambda _:None):
        window.views[1].page().runJavaScript(source, callback)
    def capture(suffix):
        window.grab().save(str(output.with_name(output.stem+suffix+'.png')))
    def failure(message):
        checks['failure'] = message
        finish()
    def begin():
        if 1 not in window.ready:
            QTimer.singleShot(200, begin)
            return
        checks['homeFirst'] = window.tabs.currentWidget() is window.home_view and window.tabs.tabText(0) == '首页'
        window.tabs.setCurrentWidget(window.views[1])
        window.add_channel()
        frame=bytearray(can_command(0x201,bytes([0x10,0,0,0x60,0,0x20,42,0])))
        frame[1]=1
        source="""
        commitWatch({profile:'c620',name:'底盘电机 · 演示',id:1,feedbackId:513});
        onNative('state',{value:'ready',name:'ESP32-C5 · v2 模拟设备',message:'离线界面测试 · 模拟数据'});
        onNative('packets',{items:[CONFIG,FRAME,IDENTITY],dropped:0});publishDashboard();
        setInterval(()=>onNative('packets',{items:[IDENTITY],dropped:0}),1000);
        JSON.stringify({cards:document.querySelectorAll('#desktopMotors button').length,bridge:!!window.CanAndroid,version:window.CAN_SCOPE_VERSION,versionLabel:document.querySelector('#view-app-settings .protocol').textContent,send:!!document.getElementById('sendOnce')});
        """.replace('CONFIG',json.dumps(packet(5,b=0xc9,x=1000000,z=1000).hex())).replace('FRAME',json.dumps(frame.hex())).replace('IDENTITY',json.dumps(identity))
        def done(value):
            checks['overview'] = json.loads(value or '{}')
            QTimer.singleShot(600, detail)
        js(source,done)
    def detail():
        capture('')
        # Click the actual desktop card to open shared charts.
        sample = packet(1,b=8,x=0x201).hex()
        code="""
        document.querySelector('#desktopMotors button').click();
        onNative('detailSupport',{supported:true,maxHz:1000,channel:'模拟设备'});
        onNative('telemetryMode',{mode:0});
        const items=[];
        for(let n=0;n<50;n++){
            const frame=parsePacket(SAMPLE);
            frame.set([Math.floor(16+n/3),0,0,96,0,32,42,0],8);
            put32(frame,16,1000+n*10);
            items.push({hex:hexOf(frame),age:(49-n)*10});
            frame[2]=32;frame[11]=192;
            items.push({hex:hexOf(frame),age:(49-n)*10});
        }
        onNative('packets',{items,dropped:0});
        detailTogglePause();
        document.getElementById('detailPlots').scrollIntoView();
        const sample=$('detailSampleHz').closest('.panel'),boxes=[sample.querySelector('.query-frequency'),$('detailSampleSave'),$('detailCanRate').parentElement,$('detailAppRate').parentElement].map(e=>e.getBoundingClientRect());
        JSON.stringify({detail:!!detailMotor,ready:detailReady,samples:detailSamples.length,portIsolated:detailSamples.length===50&&detailSamples.every(s=>s.values.speed===96),connectionHidden:!$('connectionMode').getClientRects().length,toolsHidden:!document.querySelector('.desktop-bar').getClientRects().length,sampleCompact:sample.getBoundingClientRect().height<180&&boxes.every((r,i)=>r.width>0&&(!i||boxes[i-1].right<=r.left))});
        """.replace('SAMPLE',json.dumps(sample))
        def done(value):
            checks['detail']=json.loads(value or '{}')
            QTimer.singleShot(600, fullscreen)
        js(code,done)
    def fullscreen():
        window.showMaximized()
        def enter():
            # A tiling compositor may decline maximize. Restore the actual
            # accepted state; do not assume the request changed the window.
            checks['maximize_request_accepted']=window.isMaximized()
            checks['fullscreen_baseline_state']=window.windowState().value
            js("openDetailChart(detailSeries[0].key);true;",lambda _:QTimer.singleShot(300,leave))
        def leave():
            checks['native_fullscreen']=window.isFullScreen()
            js("closeDetailChartFullscreen();true;",lambda _:QTimer.singleShot(300,restored))
        def restored():
            checks['maximized_restored']=window.isMaximized() and not window.isFullScreen()
            checks['restored_window_state']=window.windowState().value
            checks['fullscreen_state_restored']=(not window.isFullScreen() and
                checks['restored_window_state']==checks['fullscreen_baseline_state'])
            window.showNormal()
            QTimer.singleShot(300,live)
        QTimer.singleShot(300,enter)
    def live():
        capture('-detail')
        def done(value):
            checks['live']=json.loads(value or '{}')
            QTimer.singleShot(600, app_settings)
        js("showTab('live');document.getElementById('sendOnce').scrollIntoView();JSON.stringify({visible:!document.getElementById('view-live').hidden,send:document.getElementById('sendOnce').textContent,dropRates:document.getElementById('dropRates').textContent})",done)
    def app_settings():
        capture('-live')
        source = """
        document.querySelector('[data-tab="app-settings"]').click();
        const settingsView = $('view-app-settings');
        JSON.stringify({
          visible: !settingsView.hidden && $('view-settings').hidden,
          localControls: ['themeModeControl', 'accentControl', 'rxLimit', 'txLimit',
                          'desktopImport', 'desktopExport'].every(id => settingsView.contains($(id))),
          deviceControls: ['remoteData', 'wifiSave', 'busBitrate', 'bleNameInput']
                          .every(id => $('view-settings').contains($(id)))
        });
        """
        def checked(value):
            checks['appSettings'] = json.loads(value or '{}')
            QTimer.singleShot(600, picker)
        js(source, checked)
    def picker():
        capture('-app-settings')
        # The native Qt <select> popup ignores the app theme; select_sheet.js shows a themed popover instead.
        js("""showTab('motor');window.scrollTo(0,0);const s=$('connectionMode');
        s.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,button:0}));true""",
           lambda _: QTimer.singleShot(400, picker_checked))
    def picker_checked():
        capture('-select')
        code = """const panel=document.querySelector('.select-sheet-popover .select-sheet-panel');
        const result={open:SelectSheet.isOpen(),popover:!!panel,options:document.querySelectorAll('.select-sheet-option').length,
          expected:$('connectionMode').options.length,selected:(document.querySelector('.select-sheet-option[aria-selected=true]')||{}).textContent||''};
        document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));result.closed=!SelectSheet.isOpen();JSON.stringify(result)"""
        def done(value):
            checks['selectSheet'] = json.loads(value or '{}')
            QTimer.singleShot(300, settings)
        js(code, done)
    def settings():
        js("showTab('settings');document.getElementById('view-settings').scrollIntoView();JSON.stringify({identity:$('deviceIdentity').textContent,port:$('deviceCanPort').textContent,compatibility:$('deviceCompatibility').textContent,authenticationHints:/配对|快闪|双键/.test($('view-settings').textContent),pairingControls:document.querySelectorAll('[onclick^=blePairing]').length})", settings_checked)
    def settings_checked(value):
        checks['identity']=json.loads(value or '{}')
        QTimer.singleShot(600,wifi)
    def wifi():
        capture('-settings')
        code="""onNative('hostWifiScan',{scanning:false,rows:[{ssid:'Lab-5G',rssi:-42,secure:true,channel:36},{ssid:'Lab-2G',signal:71,secure:true,channel:6}]});
        $('wifiNetworks').selectedIndex=1;wifiSelect();$('wifiState').scrollIntoView();JSON.stringify({networks:$('wifiNetworks').textContent})"""
        js(code,lambda value:(checks.update(wifi=json.loads(value or '{}')),QTimer.singleShot(600,uart)))
    def uart():
        capture('-wifi')
        code = """
        onNative('packets',{items:[STATUS,RX],dropped:0});
        document.getElementById('view-uart').scrollIntoView();
        true;
        """.replace('STATUS', json.dumps(packet(21,a=1,x=115200,y=6).hex()))
        rx = bytes([1,19,6,0,0,255,65,228,184,173]) + bytes(6) + (1).to_bytes(4,'little')
        js(code.replace('RX',json.dumps(rx.hex())),lambda _:QTimer.singleShot(300,uart_check))
    def uart_check():
        code = """
        JSON.stringify({visible:!$('view-uart').hidden,canHidden:$('view-live').hidden,
         motorsHidden:document.querySelector('[data-tab="motor"]').hidden,uartTabVisible:!document.querySelector('[data-tab="uart"]').hidden,
         wiring:$('uartModeHint').textContent,binary:$('uartLog').textContent,sendEnabled:!$('uartSend').disabled,
         bitrateDisabled:$('saveBitrate').disabled,csvDisabled:$('desktopCsv').disabled});
        """
        def done(value):
            checks['uart']=json.loads(value or '{}')
            capture('-uart')
            js("$('uartDisplay').value='text';$('uartDisplay').onchange();JSON.stringify({text:$('uartLog').textContent})",uart_text)
        js(code,done)
    def uart_text(value):
        checks['uart_text']=json.loads(value or '{}').get('text','')
        js("onNative('packets',{items:[STATUS],dropped:0});JSON.stringify({can:!window.uartMode,motorsVisible:!document.querySelector('[data-tab=\"motor\"]').hidden,uartTabHidden:document.querySelector('[data-tab=\"uart\"]').hidden})".replace('STATUS',json.dumps(packet(21,x=115200).hex())),uart_restored)
    def uart_restored(value):
        checks['uart_restored']=json.loads(value or '{}')
        js("onNative('networkMode',{mode:'usb',busy:false});onNative('device',{address:'usb:TEST',name:'ESP32 USB',transport:'usb',rssi:0});JSON.stringify({mode:$('connectionMode').value,badge:$('transportBadge').textContent,manualHidden:$('lanManual').hidden,port:$('deviceList').textContent.includes('usb:TEST')})", usb_checked)
    def usb_checked(value):
        checks['usb']=json.loads(value or '{}')
        code = '''(() => {
            const unsupportedDisabled=$('wifiSave').disabled&&!$('wifiScan').disabled;
            onNative('wifiResult',{busy:true,message:'清除中'});
            const pending=$('wifiClear').disabled;
            onNative('wifiResult',{busy:false,message:'清除失败'});
            const recovered=!$('wifiClear').disabled;
            $('wifiSsid').value='Previously configured';
            onNative('wifiStatus',{state:0,error:0,busy:false,transport:'usb',cleared:true});
            return JSON.stringify({unsupportedDisabled,pending,recovered,
                cleared:$('wifiSsid').value===''&&$('wifiPassword').value==='',
                usbLabel:$('wifiState').textContent.includes('设备模式：USB')});
        })()'''
        js(code,usb_wifi_checked)
    def usb_wifi_checked(value):
        checks['usb_wifi']=json.loads(value or '{}')
        code = '''(() => {
            const original=invoke,calls=[];invoke=(name,...args)=>{if(name==='scan')calls.push(args);else original(name,...args)};
            try{
                const option=$('desktopAllSerial'),label=option.closest('label');
                option.checked=false;scan();
                const visible=!label.hidden,title=$('deviceModal').querySelector('h2').textContent;
                option.checked=true;option.onchange();
                onNative('networkMode',{mode:'wifi',busy:false});scan();
                return JSON.stringify({visible,title,wifiHidden:label.hidden,wifiTitle:$('deviceModal').querySelector('h2').textContent,calls});
            }finally{invoke=original;$('desktopAllSerial').checked=false;onNative('networkMode',{mode:'usb',busy:false});}
        })()'''
        js(code,usb_chooser)
    def usb_chooser(value):
        checks['usb_chooser']=json.loads(value or '{}')
        manual_results()
    def manual_results():
        code = '''(() => {
            const results=$('sendResult'),emit=(token,status)=>onNative('manualResult',{token,status});
            emit(41,'等待 CAN 发送结果');const waiting=results.firstChild;
            emit(41,'CAN 发送成功（已收到 ACK）');
            const single=results.children.length===1&&results.firstChild===waiting&&!results.textContent.includes('等待 CAN 发送结果');
            emit(42,'等待 CAN 发送结果');emit(43,'等待 CAN 发送结果');
            emit(43,'等待超时；发送结果未知，不自动重发');
            emit(42,'CAN 仲裁丢失；本次未发送成功，未自动重发');
            const states=Object.fromEntries(Array.from(results.children,e=>[e.dataset.token,e.dataset.state]));
            for(let token=100;token<150;token++){emit(token,'等待 CAN 发送结果');emit(token,'CAN 发送成功（已收到 ACK）');}
            const bounded=results.children.length===40&&new Set(Array.from(results.children,e=>e.dataset.token)).size===40;
            emit(41,'等待 CAN 发送结果');emit(41,'CAN 发送成功（已收到 ACK）');
            return JSON.stringify({single,states,bounded,reused:results.querySelectorAll('[data-token="41"]').length===1&&results.firstChild.dataset.state==='success',count:results.children.length});
        })()'''
        def done(value):
            checks['manual_results']=json.loads(value or '{}')
            home()
        js(code,done)
    def home():
        # The detail page's 「← 首页」 returns to the cross-device home tab.
        # Reported names rename only their own channel row and cards.
        window.deliver(1, 'deviceName', json.dumps({'name': 'Scope-A'}))
        window.deliver(2, 'deviceName', json.dumps({'name': 'Scope-B'}))
        js("showTab('motor');document.querySelector('#desktopMotors button').click();true;",
           lambda _: QTimer.singleShot(300, lambda: js("detailHome();true;", lambda _: QTimer.singleShot(1500, home_checked))))
    def home_checked():
        code = """JSON.stringify({cards:document.querySelectorAll('#cards .motor').length,
          channels:document.querySelectorAll('#channels .channel').length,
          names:[...document.querySelectorAll('#channels .channel')].map(b=>b.firstChild.textContent),
          source:(document.querySelector('#cards .source')||{}).textContent||'',
          backupHidden:document.getElementById('exportConfig').closest('details').hidden})"""
        def done(value):
            checks['home']=dict(json.loads(value or '{}'), active=window.home_active(),
                                deleteDisabled=not window.delete_channel_action.isEnabled())
            capture('-home')
            window.tabs.setCurrentWidget(window.views[1])
            isolation()
        window.home_view.page().runJavaScript(code, done)
    def isolation():
        if 2 not in window.ready:
            failure('second channel did not load')
            return
        window.views[2].page().runJavaScript('watchedMotors.length',lambda count:isolated(count))
    def isolated(count):
        checks['isolated'] = count == 0
        QTimer.singleShot(0, channel_deletion)
    def channel_deletion():
        actions = window.findChild(QToolBar).actions()
        labels = [action.text() for action in actions]
        index = labels.index('重连当前设备')
        if labels[index + 1] != '删除当前设备':
            failure('delete channel action missing beside reconnect')
            return
        window.add_channel_action.trigger()
        if window.tabs.currentWidget() != window.views.get(3):
            failure('added channel was not selected')
            return
        def confirm():
            dialog = app.activeModalWidget()
            if isinstance(dialog, QMessageBox):
                buttons = {button.text(): button for button in dialog.buttons()}
                checks['deleteDialogLabels'] = sorted(buttons)
                dialog.grab().save(str(output.with_name(output.stem+'-delete-dialog.png')))
                if '删除' in buttons:
                    buttons['删除'].click()
                else:
                    dialog.reject()
        QTimer.singleShot(0, confirm)
        actions[index + 1].trigger()
        def removed():
            if finished:
                return
            if 3 in window.views:
                QTimer.singleShot(50, removed)
                return
            checks['channelDeletion'] = sorted(window.views) == [1, 2] and window.tabs.count() == 3
            finish()
        removed()
    def finish():
        nonlocal finished
        if finished:
            return
        finished = True
        from .usb_flash import flasher_available
        checks['usbFlasher'] = flasher_available()
        report=dict(ready=sorted(window.ready),js_errors=window.js_errors,checks=checks)
        output.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2), encoding='utf-8')
        ok=(not window.js_errors and checks.get('isolated') and checks.get('overview',{}).get('cards')==1 and checks.get('detail',{}).get('samples')==50 and checks.get('detail',{}).get('connectionHidden') and checks.get('detail',{}).get('toolsHidden') and checks.get('detail',{}).get('sampleCompact') and checks.get('live',{}).get('visible'))
        ok=ok and checks.get('usbFlasher') is True
        home=checks.get('home',{})
        ok=ok and checks.get('homeFirst') and home.get('active') and home.get('deleteDisabled') and home.get('cards')==1 and home.get('channels')==2 and home.get('backupHidden') and home.get('source','').startswith('设备 1 · Scope-A · CAN1') and home.get('names')==['设备 1 · Scope-A','设备 2 · Scope-B']
        ok=ok and checks.get('overview',{}).get('version')==__version__ and ('Desktop '+__version__+' ·') in checks.get('overview',{}).get('versionLabel','')
        settings = checks.get('appSettings', {})
        ok=ok and all(settings.get(key) for key in ('visible', 'localControls', 'deviceControls'))
        ok=ok and checks.get('native_fullscreen') and checks.get('fullscreen_state_restored') and checks.get('channelDeletion') and checks.get('deleteDialogLabels') == ['删除', '取消'] and checks.get('selectSheet',{}).get('popover') and checks.get('selectSheet',{}).get('closed') and checks.get('selectSheet',{}).get('options')==checks.get('selectSheet',{}).get('expected')
        ok=ok and checks.get('live',{}).get('dropRates','').startswith('近期监控丢弃')
        ok=ok and checks.get('detail',{}).get('ready') and checks.get('detail',{}).get('portIsolated')
        uart=checks.get('uart',{})
        ok=ok and all(uart.get(k) for k in ('visible','canHidden','motorsHidden','uartTabVisible','sendEnabled','bitrateDisabled','csvDisabled')) and uart.get('binary')=='00 FF 41 E4 B8 AD' and '中' in checks.get('uart_text','') and all(checks.get('uart_restored',{}).get(k) for k in ('can','motorsVisible','uartTabHidden'))
        info=checks.get('identity',{})
        ok=ok and info.get('authenticationHints') is False and info.get('pairingControls')==0
        ok=ok and 'ESP32-C5' in info.get('identity','') and '2.0.4' in info.get('identity','') and 'CAN2 · CN5' in info.get('port','') and 'v2 C5' in info.get('compatibility','')
        ok=ok and '5 GHz · CH 36' in checks.get('wifi',{}).get('networks','')
        ok=ok and 'TX=GPIO11，RX=GPIO12' in uart.get('wiring','')
        usb=checks.get('usb',{})
        ok=ok and usb.get('mode')=='usb' and usb.get('badge')=='USB直连' and usb.get('manualHidden') and usb.get('port')
        ok=ok and all(checks.get('usb_wifi',{}).get(k) for k in ('unsupportedDisabled','pending','recovered','cleared','usbLabel'))
        chooser=checks.get('usb_chooser',{})
        ok=ok and chooser.get('visible') and chooser.get('title')=='选择 USB 串口' and chooser.get('wifiHidden') and chooser.get('wifiTitle')=='局域网设备' and chooser.get('calls')==[[False],[True],[]]
        manual=checks.get('manual_results',{})
        ok=ok and manual.get('single') and manual.get('bounded') and manual.get('reused') and manual.get('count')==40 and manual.get('states')=={'41':'success','42':'failed','43':'unknown'}
        print("Smoke checks completed", flush=True)
        # Leave the JavaScript result callback before tearing down its page.
        def quit_test():
            window.close()
            app.exit(0 if ok else 1)
        QTimer.singleShot(0, quit_test)
    QTimer.singleShot(60000, lambda: failure('UI test timed out'))
    QTimer.singleShot(2500,begin)
