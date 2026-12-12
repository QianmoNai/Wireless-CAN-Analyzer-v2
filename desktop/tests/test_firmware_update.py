"""Exercise direct Wi-Fi connections and OTA across the reboot boundary."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import os
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import firmware_update as ota
from can_scope.transports import LanApprovalError, expect_lan_ready


def test_image():
    data = bytearray(12304)
    data[0] = 0xe9
    data[12] = 23
    data[23] = 1
    struct.pack_into('<I', data, 32, 0xabcd5432)
    data[80:96] = b'can_scope_v2mini'
    data[176:208] = hashlib.sha256(b'new build').digest()
    return bytes(data) + hashlib.sha256(data).digest()


class ImageTests(unittest.TestCase):
    def test_image_checks_before_connecting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'app.bin'
            data = test_image()
            path.write_bytes(data)
            self.assertEqual(ota.read_image(path), data)
            for offset in (0, 12, 32, 80, -1):
                damaged = bytearray(data)
                damaged[offset] ^= 1
                path.write_bytes(damaged)
                with self.assertRaises(ValueError):
                    ota.read_image(path)


class GreetingTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_greetings(self):
        for code in (b'OK01', b'SEND'):
            reader = asyncio.StreamReader()
            approval = Mock()
            for byte in code + b'next':
                reader.feed_data(bytes([byte]))
            await expect_lan_ready(reader, code, 5, 'rejected', approval_pending=approval)
            approval.assert_not_called()
            self.assertEqual(await reader.readexactly(4), b'next')

    async def test_legacy_wait_is_rejected_without_waiting_for_approval(self):
        for answer in (b'WAIT', b'FAIL', TimeoutError(), ConnectionResetError(),
                       asyncio.IncompleteReadError(b'O', 4)):
            with self.subTest(answer=answer):
                approval = Mock()
                reader = Mock(readexactly=AsyncMock(side_effect=[b'WAIT', answer]))
                with self.assertRaises(LanApprovalError):
                    await expect_lan_ready(reader, b'OK01', 5, 'rejected', approval_pending=approval)
                self.assertEqual(reader.readexactly.await_count, 1)
                approval.assert_not_called()

    async def test_ota_sends_body_directly_after_image_prefix(self):
        image = test_image()
        sessions = []
        writer = Mock(drain=AsyncMock())
        notices = []

        @asynccontextmanager
        async def session(_):
            reader = asyncio.StreamReader()
            sessions.append(reader)
            if len(sessions) == 1:
                reader.feed_data(b'SENDGOODBOOT')
                yield reader, writer, bytes(32)
            else:
                yield reader, writer, image[176:208]

        def progress(message):
            if 'K1' in message:
                self.assertEqual(writer.write.call_count, 1)
            notices.append(message)

        with patch.object(ota, 'session', session), patch.object(ota.asyncio, 'sleep', AsyncMock()):
            result = await ota.install({}, image, progress)
        self.assertIn('升级完成', result)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sum('K1' in message for message in notices), 0)
        writes = [call.args[0] for call in writer.write.call_args_list]
        self.assertEqual(writes[0][36:], image[:ota.PREFIX_SIZE])
        self.assertEqual(b''.join(writes[1:-1]), image[ota.PREFIX_SIZE:])
        self.assertEqual(writes[-1], b'BOOT')

    async def test_ota_disconnect_after_wait_never_sends_image_body(self):
        image = test_image()
        reader = asyncio.StreamReader()
        reader.feed_data(b'WAIT')
        reader.feed_eof()
        writer = Mock(drain=AsyncMock())

        @asynccontextmanager
        async def session(_):
            yield reader, writer, bytes(32)

        with patch.object(ota, 'session', Mock(side_effect=session)) as opened:
            with self.assertRaises(LanApprovalError):
                await ota.install({}, image, lambda _: None)
            opened.assert_called_once_with({})
        self.assertEqual(writer.write.call_count, 1)
        self.assertEqual(writer.write.call_args.args[0][36:], image[:ota.PREFIX_SIZE])


@unittest.skipUnless(shutil.which('openssl') and not os.getenv('CAN_TEST_NO_KEY_FILES'),
                     'requires OpenSSL for a temporary TLS server certificate')
class TransferTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        directory = Path(self.directory.name)
        cert, key = directory/'cert.pem', directory/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=ota-test','-keyout',str(key),'-out',str(cert)],
                       check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        self.image = test_image()
        self.running = bytes(32)
        self.uploads = 0
        self.commits = 0
        self.reject = False
        self.server = await asyncio.start_server(self.peer, '127.0.0.1', 0, ssl=ctx)
        self.saved = dict(ip='127.0.0.1', id=None, token='12'*32,
                          fp=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest())
        self.port = patch.object(ota, 'PORT', self.server.sockets[0].getsockname()[1])
        self.port.start()

    async def asyncTearDown(self):
        self.port.stop()
        self.server.close()
        await self.server.wait_closed()
        self.directory.cleanup()

    async def peer(self, r, w):
        try:
            auth = await r.readexactly(36)
            if auth != b'OTA1' + bytes(32):
                return
            w.write(b'OTA1' + self.running)
            await w.drain()
            header = await r.readexactly(36)
            length, = struct.unpack('<I', header[:4])
            prefix = await r.readexactly(ota.PREFIX_SIZE)
            w.write(b'SEND')
            body = prefix + await r.readexactly(length - len(prefix))
            self.uploads += 1
            if self.reject or body != self.image or hashlib.sha256(body).digest() != header[4:]:
                w.write(b'FAIL')
                return
            w.write(b'GOOD')
            if await r.readexactly(4) == b'BOOT':
                self.commits += 1
                self.running = self.image[176:208]
                # Simulate a reboot which loses the final receipt.
        except asyncio.IncompleteReadError:
            pass
        finally:
            w.close()
            await w.wait_closed()

    async def test_commit_once_and_verify_running_build(self):
        await ota.install(self.saved, self.image, lambda message: None)
        await ota.install(self.saved, self.image, lambda message: None)
        self.assertEqual((self.uploads,self.commits),(1,1))

    async def test_rejected_upload_keeps_old_build(self):
        self.reject = True
        with self.assertRaises(ValueError):
            await ota.install(self.saved, self.image, lambda message: None)
        self.assertEqual((self.uploads,self.commits,self.running),(1,0,bytes(32)))

class StateTests(unittest.IsolatedAsyncioTestCase):
    async def scenario(self, reply=b'SENDGOODBOOT', observed=None, running=None, cancel_at=None):
        image=test_image();state=ota.OtaState();writes=[];notices=[];count=0;clock=[0]
        reader=asyncio.StreamReader();reader.feed_data(reply);reader.feed_eof()
        def write(data):
            writes.append(data)
            if cancel_at=='boot' and data==b'BOOT':raise asyncio.CancelledError
        writer=Mock(write=write,drain=AsyncMock())
        @asynccontextmanager
        async def session(_):
            nonlocal count
            count+=1
            if count==1:
                if cancel_at=='connect':raise asyncio.CancelledError
                yield reader,writer,running or bytes(32)
            elif observed is None:raise ConnectionResetError()
            else:yield reader,writer,observed
        async def sleep(_):
            if cancel_at=='verify':raise asyncio.CancelledError
            clock[0]+=1
        def progress(message):
            notices.append(message)
            if cancel_at=='upload':raise asyncio.CancelledError
        with patch.object(ota,'session',session),patch.object(ota,'VERIFY_SECONDS',2),patch.object(ota.time,'monotonic',lambda:clock[0]),patch.object(ota.asyncio,'sleep',sleep):
            try:await ota.install({},image,progress,state)
            except (ValueError,asyncio.CancelledError):pass
        return state,writes,notices

    async def test_outcomes_and_no_false_rollback(self):
        for reply,observed,outcome,ack in [
            (b'SENDGOODBOOT',test_image()[176:208],'verified',True),
            (b'SENDGOOD',test_image()[176:208],'verified',False),
            (b'SENDGOODBOOT',bytes(32),'unverified_old_build',True),
            (b'SENDGOOD',bytes(32),'unverified_old_build',False),
            (b'SENDGOOD',None,'unknown_after_commit',False),
            (b'SENDFAIL',None,'rejected',False),
            (b'FAIL',None,'rejected',False)]:
            with self.subTest(outcome=outcome,reply=reply):
                state,writes,notices=await self.scenario(reply,observed)
                self.assertEqual(state.outcome,outcome);self.assertEqual(state.commit_acknowledged,ack)
                self.assertEqual(writes.count(b'BOOT'),int(state.commit_attempted))
                self.assertNotIn('已回滚',state.message)
                self.assertEqual(state.payload()['ok'],outcome=='verified')
                if outcome=='unverified_old_build':self.assertIn('可能未切换或已回退',state.message)
        state,writes,_=await self.scenario(running=test_image()[176:208])
        self.assertEqual(state.outcome,'already_current');self.assertFalse(writes)
        # A shared short hash must not suffice to verify a build.
        collision=test_image()[176:192]+bytes(16)
        state,_,_=await self.scenario(observed=collision)
        self.assertEqual(state.outcome,'unknown_after_commit')

    async def test_cancellation_at_each_boundary(self):
        for phase in ('connect','upload','boot','verify'):
            state,writes,_=await self.scenario(cancel_at=phase)
            self.assertEqual(state.outcome,'unknown_after_commit' if phase in ('boot','verify') else 'cancelled_before_commit')
            self.assertEqual(state.commit_attempted,phase in ('boot','verify'))
            self.assertEqual(writes.count(b'BOOT'),int(state.commit_attempted))

    async def test_engine_repeated_cancel_single_terminal_and_no_late_progress(self):
        from can_scope.engine import Channel
        for committed in (False,True):
            events=[];entered=asyncio.Event();cleanup=asyncio.Event();release=asyncio.Event();callbacks=[]
            channel=Channel(lambda *args:events.append(args));channel.ready=True;channel.mode='wifi'
            async def install(saved,image,progress,state):
                callbacks.append(progress);state.commit_attempted=committed;entered.set()
                try:await asyncio.Future()
                finally:
                    cleanup.set();await release.wait()
            with patch.object(ota,'install',install):
                task=asyncio.create_task(channel.handle('firmwareUpdate',[test_image(),42]))
                await entered.wait();channel.current=task
                channel.submit('disconnectAll',[]);self.assertFalse(task.cancelling())
                channel.submit('firmwareUpdate',[test_image(),43]);self.assertEqual(channel.commands.qsize(),0)
                task.cancel();await cleanup.wait();task.cancel();release.set()
                with self.assertRaises(asyncio.CancelledError):await task
            terminal=[data for kind,data in events if kind=='otaResult' and data['operation']==42]
            self.assertEqual(len(terminal),1);self.assertFalse(channel.updating_firmware)
            self.assertEqual(terminal[0]['outcome'],'unknown_after_commit' if committed else 'cancelled_before_commit')
            before=len(events);callbacks[0]('late');self.assertEqual(len(events),before)
            channel.current=None;await channel.close()

    async def test_precommit_failure_and_queue_guards(self):
        from can_scope.engine import Channel
        events=[];channel=Channel(lambda *args:events.append(args));channel.ready=True;channel.mode='wifi'
        with patch.object(ota,'session',side_effect=ConnectionError('offline')):
            await channel.handle('firmwareUpdate',[test_image(),1])
        result=[v for k,v in events if k=='otaResult'][-1]
        self.assertEqual(result['outcome'],'failed_before_commit');self.assertFalse(channel.updating_firmware)
        channel.submit('firmwareUpdate',[test_image(),2]);channel.submit('firmwareUpdate',[test_image(),3])
        self.assertEqual(channel.commands.qsize(),1)
        channel.submit('disconnectAll',[]);self.assertEqual(channel.commands.qsize(),1)
        channel.submit('disconnect',[]);self.assertFalse(channel.ota_queued)
        self.assertEqual([v['operation'] for k,v in events if k=='otaResult'],[1,3,2])
        await channel.close()

    async def test_owner_cancel_after_dequeue_before_handle_starts(self):
        from can_scope.engine import Channel
        events=[];channel=Channel(lambda *args:events.append(args))
        channel.submit('firmwareUpdate',[test_image(),91])
        owner=asyncio.create_task(channel.owner());channel.tasks=[owner]
        # owner dequeues and schedules its child behind this disconnect.
        asyncio.get_running_loop().call_soon(channel.submit,'disconnect',[])
        with patch.object(ota,'install',AsyncMock()) as install:
            for _ in range(5):await asyncio.sleep(0)
            install.assert_not_awaited()
        results=[v for k,v in events if k=='otaResult']
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]['operation'],91)
        self.assertEqual(results[0]['outcome'],'cancelled_before_commit')
        self.assertFalse(channel.ota_queued)
        self.assertFalse([v for k,v in events if k=='error'])
        # A subsequent operation can be accepted and gets its own terminal.
        channel.submit('firmwareUpdate',[b'invalid',92])
        for _ in range(5):await asyncio.sleep(0)
        self.assertEqual([v['operation'] for k,v in events if k=='otaResult'],[91,92])
        await channel.close()

    async def test_request_for_another_connection_never_reaches_install(self):
        from can_scope.engine import Channel
        events=[];channel=Channel(lambda *args:events.append(args))
        channel.ready=True;channel.mode='wifi';channel.epoch=3
        channel.saved.update(ip='192.168.4.20',id='cccccccccccc')
        channel.disconnect=AsyncMock()
        self.assertEqual(channel.ota_identity(),dict(epoch=3,ip='192.168.4.20',device='cccccccccccc'))
        chosen=dict(epoch=1,ip='192.168.4.10',device='aaaaaaaaaaaa')
        with patch.object(ota,'install',AsyncMock()) as install:
            await channel.handle('firmwareUpdate',[test_image(),7,chosen])
            install.assert_not_awaited()
        channel.disconnect.assert_not_awaited()
        result=[v for k,v in events if k=='otaResult'][-1]
        self.assertEqual(result['operation'],7);self.assertFalse(result['ok']);self.assertIn('目标设备已变化',result['message'])
        # The identity the window saw for this connection is accepted.
        with patch.object(ota,'install',AsyncMock()) as install:
            await channel.handle('firmwareUpdate',[test_image(),8,channel.ota_identity()])
            install.assert_awaited_once()
        await channel.close()

    async def test_session_close_survives_repeated_cancel(self):
        entered=asyncio.Event();release=asyncio.Event();closed=asyncio.Event()
        async def close():entered.set();await release.wait();closed.set()
        reader=asyncio.StreamReader();reader.feed_data(b'OTA1'+bytes(32))
        transport=Mock(open_authenticated=AsyncMock(return_value=reader),close=close)
        async def use():
            async with ota.session({'ip':'127.0.0.1'}):await asyncio.Future()
        with patch.object(ota,'LanTransport',return_value=transport):
            task=asyncio.create_task(use());await asyncio.sleep(0.01);task.cancel();await entered.wait()
            task.cancel();release.set()
            with self.assertRaises(asyncio.CancelledError):await task
        self.assertTrue(closed.is_set())

class OtaNotificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_queued_and_running_notifications_keep_latest_state_without_writes(self):
        import json
        from can_scope.engine import Channel
        for phase in ('ota_queued','updating_firmware'):
            events=[];channel=Channel(lambda *args:events.append(args))
            channel.ready=True;channel.write=AsyncMock()
            setattr(channel,phase,True)
            row=dict(key='motor',family='dm',sampleHz=100)
            for _ in range(100):
                channel.submit('dashboard',[json.dumps([row])])
                channel.submit('showDetail',['motor'])
                channel.submit('setChannelVisible',[False])
                channel.submit('setMonitorVisible',[False])
            self.assertEqual(channel.roster,[row]);self.assertEqual(channel.detail,'motor')
            self.assertFalse(channel.channel_visible);self.assertFalse(channel.monitor_visible)
            channel.polls['motor']=(1,100,0);channel.query_metrics['motor']={}
            channel.submit('dashboard',['[]'])
            self.assertEqual(channel.detail,'');self.assertFalse(channel.polls)
            self.assertFalse(channel.query_metrics)
            channel.submit('leaveDetail',[])
            self.assertTrue(channel.commands.empty());channel.write.assert_not_awaited()
            self.assertFalse(events)
            for name,args in [('dashboard',['{}']),('setChannelVisible',[0]),('showDetail',['missing']),('leaveDetail',[1])]:
                with self.assertRaises(ValueError):channel.submit(name,args)
            channel.submit('firmwareUpdate',[test_image(),2])
            self.assertEqual([k for k,v in events],['otaResult'])
            for name in ('scan','manual','send','deviceSettings'):
                channel.submit(name,[])
            self.assertEqual(sum(k=='error' for k,v in events),4)
            setattr(channel,phase,False)
            await channel.close()

    async def test_preflight_failure_reconciles_once_with_latest_visibility(self):
        from can_scope.engine import Channel
        from can_scope.protocol import packet
        for capabilities,expected in [(64|128,3),(64,1)]:
            channel=Channel(lambda *_:None);channel.ready=True;channel.mode='wifi'
            channel.capabilities=capabilities
            channel.submit('firmwareUpdate',[b'invalid',1])
            for _ in range(20):channel.submit('setChannelVisible',[False])
            name,args,_=channel.commands.get_nowait()
            await channel.handle(name,args)
            self.assertTrue(channel.ready);self.assertEqual(channel.commands.qsize(),1)
            name,args,_=channel.commands.get_nowait()
            async def ack(p,*_):return packet(10,a=p[2],b=p[3],token=channel.revision)
            channel.acknowledge=AsyncMock(side_effect=ack)
            await channel.handle(name,args)
            self.assertEqual(channel.applied_mode,expected)
            self.assertEqual(channel.acknowledge.await_count,1)
            await channel.close()

    async def test_notifications_during_success_and_unknown_are_retained_for_reconnect(self):
        from can_scope.engine import Channel
        for outcome in ('verified','unknown_after_commit','cancelled_before_commit'):
            channel=Channel(lambda *_:None);channel.ready=True;channel.mode='wifi'
            async def install(saved,image,progress,state):
                channel.submit('setChannelVisible',[False])
                channel.submit('setMonitorVisible',[False])
                if outcome=='cancelled_before_commit':raise asyncio.CancelledError
                state.finish(outcome,'test')
            with patch.object(ota,'install',install):
                try:await channel.handle('firmwareUpdate',[test_image(),1])
                except asyncio.CancelledError:pass
            self.assertFalse(channel.ready);self.assertFalse(channel.channel_visible)
            self.assertFalse(channel.monitor_visible);self.assertTrue(channel.commands.empty())
            await channel.close()

def bind_ota(app,window):
    """Window helpers that update_firmware calls on a SimpleNamespace stand-in."""
    for name in ('wifi_ready','ota_target','ota_target_current','ota_target_label','ota_target_changed',
                 'confirm_wifi_ota','pick_wifi_device','update_firmware'):
        setattr(window,name,getattr(app.Window,name).__get__(window))


class OtaUiTests(unittest.TestCase):
    def test_preflight_sends_confirmed_snapshot_and_ignores_late_events(self):
        from types import SimpleNamespace
        from can_scope import app
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'app.bin';image=test_image();path.write_bytes(image)
            bar=Mock();runtime=Mock();prompts=[]
            window=SimpleNamespace(current_slot=lambda:1,channel_states={1:dict(transport='wifi',value='ready')},
                ota_requests={},ota_sequence=0,runtime=runtime,statusBar=lambda:bar,closing=False,
                views={1:Mock()},removing_slot=None)
            def confirm(*args):
                prompts.append(args);path.write_bytes(b'replaced after preview');return True
            window.confirm_action=confirm
            bind_ota(app,window)
            with patch.object(app.QFileDialog,'getOpenFileName',return_value=(str(path),'')):
                app.Window.update_firmware(window)
            runtime.call.assert_called_once_with(1,'firmwareUpdate',[image,1,dict(epoch=None,ip='',device='')])
            self.assertIn(image[176:208].hex()[:16],prompts[0][1])
            with patch.object(app.QMessageBox,'information') as show:
                app.Window.deliver(window,1,'otaProgress','{"operation":0,"message":"stale"}')
                self.assertFalse(bar.showMessage.called)
                app.Window.deliver(window,1,'otaResult','{"operation":1,"message":"verified","ok":true}')
                self.assertEqual(window.ota_requests,{})
                app.Window.deliver(window,1,'otaResult','{"operation":1,"message":"late","ok":true}')
                self.assertEqual(show.call_count,1)

    def test_removal_admission_and_dialog_recheck(self):
        from types import SimpleNamespace
        from can_scope import app
        window=SimpleNamespace(current_slot=lambda:1,views={1:Mock()},removing_slot=1,
            closing=False,ota_requests={},channel_states={1:dict(transport='wifi',value='ready')},
            runtime=Mock(),statusBar=Mock(),ota_sequence=0)
        bind_ota(app,window)
        with patch.object(app.QFileDialog,'getOpenFileName') as dialog:
            app.Window.update_firmware(window)
            dialog.assert_not_called()
            window.removing_slot=None;window.views.clear()
            app.Window.update_firmware(window)
            dialog.assert_not_called()
        window.views[1]=Mock()
        def confirm(*_):window.removing_slot=1;return True
        window.confirm_action=confirm
        with patch.object(app.QFileDialog,'getOpenFileName',return_value=('app.bin','')),patch.object(ota,'read_image',return_value=test_image()),\
                patch.object(app.QMessageBox,'information'):
            app.Window.update_firmware(window)
        window.runtime.call.assert_not_called()
        self.assertEqual(window.ota_requests,{})

    def online_window(self,app):
        from types import SimpleNamespace
        views={1:Mock(),2:Mock(),3:Mock()}
        window=SimpleNamespace(current_slot=lambda:2,views=views,removing_slot=None,closing=False,ota_requests={},
            channel_states={1:dict(transport='wifi',value='ready',name='A',epoch=1,ip='192.168.4.10',device='aaaaaaaaaaaa'),
                            2:dict(transport='wifi',value='ready',epoch=4,ip='192.168.4.11',device='bbbbbbbbbbbb'),
                            3:dict(transport='ble',value='ready',epoch=1)},
            runtime=Mock(),statusBar=Mock(),ota_sequence=0,firmware_fetcher=Mock(),confirm_action=Mock(return_value=True))
        bind_ota(app,window)
        return window

    def test_online_update_picks_wifi_device_then_confirms_download(self):
        from can_scope import app
        window=self.online_window(app)
        with patch.object(app.QInputDialog,'getItem',return_value=('设备 1 · A · 192.168.4.10',True)) as ask:
            app.Window.update_firmware_online(window)
        self.assertEqual(ask.call_args.args[3],['设备 1 · A · 192.168.4.10','设备 2 · 192.168.4.11'])
        self.assertEqual(ask.call_args.args[4],1)
        target=window.firmware_fetcher.start.call_args.args[0]
        self.assertIs(target['view'],window.views[1])
        # A downloaded image goes through the same confirmation, bound to A.
        app.Window.confirm_wifi_ota(window,target,test_image(),'pkg.zip')
        window.runtime.call.assert_called_once_with(1,'firmwareUpdate',
            [test_image(),1,dict(epoch=1,ip='192.168.4.10',device='aaaaaaaaaaaa')])
        prompt=window.confirm_action.call_args.args[1]
        self.assertIn('pkg.zip',prompt);self.assertIn('A',prompt);self.assertIn('192.168.4.10',prompt)

    def test_online_update_never_goes_to_a_device_that_replaced_the_chosen_one(self):
        from can_scope import app
        for change in ('reconnected_other','same_device_new_session','tab_recreated','disconnected','removing','busy'):
            with self.subTest(change):
                window=self.online_window(app)
                with patch.object(app.QInputDialog,'getItem',return_value=('设备 1 · A · 192.168.4.10',True)):
                    app.Window.update_firmware_online(window)
                target=window.firmware_fetcher.start.call_args.args[0]
                # While the release download runs, the tab changes under it.
                if change=='reconnected_other':
                    window.channel_states[1]=dict(transport='wifi',value='ready',name='B',epoch=3,ip='192.168.4.20',device='cccccccccccc')
                elif change=='same_device_new_session':
                    window.channel_states[1]=dict(window.channel_states[1],epoch=3)
                elif change=='tab_recreated':
                    window.views[1]=Mock()   # removed, slot number reused by B
                elif change=='disconnected':
                    window.channel_states[1]=dict(window.channel_states[1],value='disconnected')
                elif change=='removing':
                    window.removing_slot=1
                else:
                    window.ota_requests[1]=5
                with patch.object(app.QMessageBox,'information') as info,\
                        patch.object(app.QFileDialog,'getOpenFileName',return_value=('app.bin','')) as dialog,\
                        patch.object(ota,'read_image',return_value=test_image()):
                    app.Window.confirm_wifi_ota(window,target,test_image(),'pkg.zip')
                    # Download failed path: "choose a local file" is bound to A too.
                    app.Window.update_firmware(window,target=target)
                window.runtime.call.assert_not_called();window.confirm_action.assert_not_called()
                self.assertTrue(info.called)
                dialog.assert_not_called()

    def test_online_update_target_changes_inside_confirmation(self):
        from can_scope import app
        window=self.online_window(app)
        with patch.object(app.QInputDialog,'getItem',return_value=('设备 1 · A · 192.168.4.10',True)):
            app.Window.update_firmware_online(window)
        target=window.firmware_fetcher.start.call_args.args[0]
        def confirm(*_):
            window.channel_states[1]=dict(transport='wifi',value='ready',name='B',epoch=3,ip='192.168.4.20',device='cccccccccccc')
            return True
        window.confirm_action=confirm
        with patch.object(app.QMessageBox,'information'):
            app.Window.confirm_wifi_ota(window,target,test_image(),'pkg.zip')
        window.runtime.call.assert_not_called();self.assertEqual(window.ota_requests,{})

    def test_online_update_without_wifi_device(self):
        from types import SimpleNamespace
        from can_scope import app
        window=SimpleNamespace(current_slot=lambda:1,views={1:Mock()},removing_slot=None,closing=False,ota_requests={},
            channel_states={1:dict(transport='usb',value='ready')},statusBar=Mock(),firmware_fetcher=Mock())
        bind_ota(app,window)
        with patch.object(app.QMessageBox,'information') as info:
            app.Window.update_firmware_online(window)
        info.assert_called_once();window.firmware_fetcher.start.assert_not_called()

    def test_retirement_clears_request_before_layout_save_or_close_error(self):
        from types import SimpleNamespace
        from can_scope import app
        for error,retired in [('',True),('close failed',True),('OTA guard',False)]:
            with self.subTest(error=error):
                window=SimpleNamespace(removing_slot=1,views={1:Mock()},ota_requests={1:7},
                    save_slots=Mock(side_effect=OSError('save failed')),runtime=Mock(),channel_states={},channel_modes={},
                    tabs=Mock(),refresh_connection_status=Mock(),update_channel_actions=Mock())
                with patch.object(app.QMessageBox,'warning'):
                    app.Window.channel_removed(window,1,error,retired)
                self.assertEqual(window.ota_requests,{} if retired else {1:7})
                if not error:window.runtime.add.assert_called_once_with(1)
