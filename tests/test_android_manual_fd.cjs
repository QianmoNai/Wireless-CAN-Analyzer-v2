const assert = require('node:assert/strict');
const {resolve} = require('node:path');
const {chromium} = require('playwright');

(async () => {
    const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, args:['--no-sandbox']});
    try {
        const page = await browser.newPage();
        await page.route('https://app.local/**', route => route.fulfill({
            path:resolve(__dirname, '../android/app/src/main/assets', new URL(route.request().url()).pathname.slice(1))
        }));
        await page.addInitScript(() => {
            window.commands = [];
            window.CanAndroid = {send:hex=>commands.push(hex), dashboard(){}, networkState(){}, setMonitorVisible(){}, leaveDetail(){}};
        });
        await page.goto('https://app.local/index.html');
        const result = await page.evaluate(() => {
            onNative('state',{value:'ready'});showTab('live');
            const ident = new Uint8Array([1,28,2,3,2,1,2,2,2,0,17,1,3,7,0,0,232,3,136,19]);
            processPacket(hexOf(ident));
            const protocol=$('androidSendProtocol'), channel=$('androidSendChannel');
            channel.value='2';channel.onchange();
            const disabled=protocol.querySelector('[value="fd"]').disabled;
            ident[14]=1;ident[15]=3;processPacket(hexOf(ident));
            const enabled=!protocol.querySelector('[value="fd"]').disabled;
            protocol.value='fd';protocol.onchange();$('androidSendBrs').checked=true;
            $('androidSendId').value='5ac';$('androidSendDlc').value='9';
            $('androidSendData').value='01 02 03 04 05 06 07 08 09 0A 0B 0C';
            commands.length=0;$('androidSendOnce').click();
            const payloads=[...commands], status=$('androidSendResult');
            const seq=Number(status.dataset.token);
            onNative('writeDone',{success:true});
            onNative('writeDone',{success:true,token:seq,channel:1});
            onNative('writeDone',{success:true,token:seq+1,channel:2});
            const unmoved=status.dataset.state;
            onNative('writeDone',{success:false,token:seq,channel:0,code:'CAN_COMMAND_INVALID',message:'invalid'});
            return {disabled,enabled,payloads,seq,unmoved,state:status.dataset.state,error:status.textContent};
        });
        assert(result.disabled && result.enabled);
        assert.equal(result.payloads.length,3);
        result.payloads.forEach((hex,i)=>{
            const p=Buffer.from(hex,'hex');
            assert.deepEqual([...p.subarray(0,4)],[1,0x1e,0x2c,9]);
            assert.equal(p.readUInt32LE(4),0x5ac);
            assert.deepEqual([...p.subarray(8,12)],[i,3,12,2]);
            assert.deepEqual([...p.subarray(12,16)],[1,2,3,4].map(n=>4*i+n));
            assert.equal(p.readUInt32LE(16),result.seq);
        });
        assert.equal(result.unmoved,'pending');assert.equal(result.state,'failed');
        assert.match(result.error,/CAN_COMMAND_INVALID/);
        const channelStates = await page.evaluate(() => {
            $('androidSendOnce').click();
            const status = $('androidSendResult');
            const token = Number(status.dataset.token);
            const snapshot = () => [status.dataset.state, Number(status.dataset.channel)];
            const states = [snapshot()];
            onNative('writeDone',{success:false,token,channel:1,code:'CAN_TX_FAILED'});
            states.push(snapshot());
            onNative('writeDone',{success:true,token,channel:2,code:'CAN_TX_OK'});
            states.push(snapshot());
            return states;
        });
        assert.deepEqual(channelStates,[['pending',2],['pending',2],['success',2]]);
        const failures = await page.evaluate(() => {
            const status = $('androidSendResult');
            const observations = [];
            for (const code of ['CAN_TX_FAILED', 'CAN_WRITE_FAILED', 'CAN_WRITE_TIMEOUT',
                                'CAN_FD_UNSUPPORTED', 'CAN_RESULT_UNKNOWN', 'CAN_MANUAL_UNSUPPORTED',
                                'CAN_COMMAND_INVALID']) {
                $('androidSendOnce').click();
                const data = {success:false, code, message:code};
                if (!['CAN_MANUAL_UNSUPPORTED', 'CAN_COMMAND_INVALID'].includes(code)) {
                    data.token = Number(status.dataset.token);
                    data.channel = 2;
                }
                onNative('writeDone', data);
                observations.push({code, state:status.dataset.state, text:status.textContent});
            }
            $('androidSendOnce').click();
            onNative('error',{message:'native transport error'});
            observations.push({code:'native transport error',state:status.dataset.state,text:status.textContent});
            return observations;
        });
        for (const {code,state,text} of failures) {
            assert.equal(state,code==='CAN_RESULT_UNKNOWN'?'unknown':'failed');
            assert.ok(text.includes(code),code);
        }
        const cancelled = await page.evaluate(() => {
            const status = $('androidSendResult');
            $('androidSendOnce').click();
            const token = Number(status.dataset.token);
            onNative('writeDone',{success:false,token,channel:2,code:'CAN_TX_CANCELLED',message:'flushed'});
            return {state:status.dataset.state,text:status.textContent};
        });
        // Flushed by a motor stop before the bus: neutral, never "发送失败".
        assert.equal(cancelled.state,'cancelled');
        assert.match(cancelled.text,/已取消/);assert.doesNotMatch(cancelled.text,/发送失败/);
        console.log('PASS: absent FD capability, 3 fragments with full headers/data, unmatched success ignored, invalid-channel failure handled, stop-flushed frame shown as cancelled');
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
