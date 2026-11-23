"""Two physical buses in one device panel, including raw motor feedback and UI resets."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

assets = Path(__file__).resolve().parents[1] / 'android/app/src/main/assets'
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),
                                 args=['--no-sandbox'])
    page = browser.new_page()
    page.goto((assets / 'index.html').as_uri())
    page.evaluate("""() => {
        onNative('state',{value:'ready'});
        window.rawMotor=(port,speed,stamp)=>{
            const a=new Uint8Array(20);a.set([1,1,(port-1)<<5,8]);
            put32(a,4,0x201);a[11]=speed;put32(a,16,stamp);processPacket(hexOf(a));
        };
        commitWatch({profile:'c620',id:1});
        openWatchEditor();$('watchCanPort').value='2';$('watchId').value='1';
        watchEditorIdChanged();saveWatchEditor();
        rawMotor(1,100,1000);rawMotor(2,200,1000);
    }""")
    assert page.evaluate('watchedMotors.map(m=>[m.config.canPort,m.feedback.speed])') == [
        [1, '100 rpm'], [2, '200 rpm']]
    assert page.evaluate("""()=>{
        const c=ConfigIO.exportChannel(1,'bench','');
        return ConfigIO.channel(c).motors.map(m=>m.canPort)
    }""") == [1, 2]
    assert page.evaluate('watchedMotors.map(detailRateKey)') == ['c620:1:513','c620:1:513:CAN2']
    page.evaluate("""() => {
        dashboardOpen(JSON.stringify(watchedMotors[1].config));
        onNative('telemetryMode',{mode:0});
        rawMotor(1,111,2000);rawMotor(2,222,2000);rawMotor(1,123,2020);
    }""")
    assert page.evaluate('[detailMotor.feedback.speed,detailSamples.length]') == ['222 rpm',1]
    page.reload()
    assert page.evaluate('watchedMotors.map(m=>m.config.canPort)') == [1,2]
    page.evaluate("""() => {
        onNative('state',{value:'ready'});showTab('live');
        const s=new Uint8Array(20);s.set([1,4,0]);processPacket(hexOf(s),12000);
        const r=new Uint8Array(20);r.set([1,14]);put32(r,4,1400);put32(r,12,1000000);
        put32(r,16,1000000);processPacket(hexOf(r));updateMonitor();
        for(let i=0;i<16;i++){
            const a=new Uint8Array(20);a.set([1,0x1d,4,15]);put32(a,4,0x333);
            a.set([i,16,64,2],8);processPacket(hexOf(a));
        }
        renderFrames();
    }""")
    assert '超时' in page.locator('#busStatus').text_content()
    assert page.locator('#rxCount').text_content() == '1,400'
    assert page.locator('#frames .frame-info').first.text_content() == 'CH2 · STD · FD · 64 B'
    assert page.evaluate("""()=>{
        $('frameChannel').value='1';renderFrames();const node=$('frames').firstElementChild;
        const obs=new MutationObserver(()=>{});obs.observe($('frames'),{childList:true,subtree:true,characterData:true});
        for(let i=0;i<10;i++)renderFrames();
        const writes=obs.takeRecords().length;obs.disconnect();
        $('frameChannel').value='2';renderFrames();
        return [writes,$('frames').firstElementChild!==node,$('frameCount').textContent]
    }""") == [0,True,'1 条']
    browser.close()
print('PASS: per-port watches, editor, persistence, detail, FD length, stale status and empty filters')
