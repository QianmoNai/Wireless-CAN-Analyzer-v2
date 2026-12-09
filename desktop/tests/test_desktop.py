import asyncio
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.protocol import can_command, packet, u32, setting_command, wifi_commands, ipv4, device_settings_command, device_settings_status, decode_can_fd_fragment
from can_scope.engine import Channel
from can_scope.transports import LanTransport, BleTransport
from can_scope.usb_transport import UsbTransport


class ProtocolTests(unittest.TestCase):
    def test_disconnect_callback_is_idempotent(self):
        errors=[]
        client=LanTransport(lambda _:None,errors.append)
        client._notify_disconnected('read failed')
        client._notify_disconnected('heartbeat failed')
        self.assertEqual(errors,['read failed'])
        client.closed=True
        client._notify_disconnected('late failure')
        self.assertEqual(errors,['read failed'])

    def test_remote_device_settings_validation(self):
        p = device_settings_command(network=4, data=1, baud=115200, token=42)
        self.assertEqual(p, bytes((1, 25, 1, 7, 4, 1)) + bytes(2) + (115200).to_bytes(4, 'little') + bytes(4) + (42).to_bytes(4, 'little'))
        self.assertEqual(device_settings_command(token=9), packet(25, token=9))
        for values in ({'network':5}, {'data':2}, {'baud':12345}, {'token':0}, {'data':True}, {'token':2**32}):
            with self.assertRaises(ValueError):device_settings_command(**values)
        status = device_settings_status(packet(22, a=1, b=4, x=1, y=115200, token=42))
        self.assertEqual((status['network'], status['data'], status['baud']), (4, 1, 115200))
        with self.assertRaises(ValueError):device_settings_status(packet(21))
        for offset in (2, 3, 4, 5, 6, 7, 12, 13, 14, 15, 16):
            invalid = bytearray(packet(22, b=4, y=115200, token=1))
            invalid[offset] = 9 if offset != 16 else 0
            with self.assertRaises(ValueError):device_settings_status(bytes(invalid))

    def test_classic_can(self):
        for extended, identifier in ((False, 0x7ff), (True, 0x1fffffff)):
            p = can_command(identifier, bytes(range(8)), extended, token=42)
            self.assertEqual((len(p), p[:4], u32(p,4), p[8:16], u32(p,16)), (20, bytes([1,16,int(extended),8]), identifier, bytes(range(8)),42))
        self.assertEqual(can_command(1, b'', remote=True, dlc=8)[8:16], bytes(8))
        for args in [(0x800,b'',False), (-1,b''), (1,bytes(9)), (1,b'x',False,True)]:
            with self.assertRaises(ValueError):
                can_command(*args)

    def test_fd_channel_dlc_and_fragment_mapping(self):
        payload = bytes(range(64))
        fragments = can_command(0x123, payload, fd=True, channel=2, brs=True, esi=True, token=42, dlc=15)
        self.assertEqual(len(fragments), 16)
        decoded = [decode_can_fd_fragment(p) for p in fragments]
        self.assertEqual((decoded[0]['channel'], decoded[0]['fd'], decoded[0]['brs'], decoded[0]['esi'], decoded[0]['length']), (2, True, True, True, 64))
        self.assertEqual(b''.join(x['data'] for x in decoded), payload)
        for bad in (bytes(9), bytes(64), bytes(10)):
            with self.assertRaises(ValueError): can_command(1, bad, fd=True, dlc=len(bad))

    def test_allowlist(self):
        self.assertEqual(setting_command(packet(0x12,x=500000,token=2).hex())[1],18)
        for p in [packet(0x10), packet(0x20), packet(0x12,x=123), packet(0x12,x=500000,y=1)]:
            with self.assertRaises(ValueError):
                setting_command(p.hex())
        with self.assertRaises(ValueError):
            ipv4('127.0.0.999')

    def test_uart_command(self):
        p = bytes([1, 0x18, 3, 0, 0, 255, 65]) + bytes(9) + (7).to_bytes(4, 'little')
        self.assertEqual(setting_command(p.hex()), p)
        for offset, value in [(2, 0), (2, 13), (3, 1), (7, 1), (16, 0)]:
            bad = bytearray(p); bad[offset] = value
            with self.assertRaises(ValueError):
                setting_command(bad.hex())

    def test_wifi_fragmentation_and_validation(self):
        name = '中文网络'*2
        p = wifi_commands(5,name,'12345678',31)
        self.assertTrue(all(len(x)==20 for x in p))
        self.assertEqual(p[0][:4],bytes([3,31,len(name.encode()),8]))
        self.assertEqual(b''.join(x[4:4+x[3]] for x in p[1:-1]),name.encode()+b'12345678')
        self.assertEqual(p[-1][:2],bytes([5,31]))
        for name, password in [('', ''), ('x'*33,''),('abc','short'),('abc','密码')]:
            with self.assertRaises((ValueError,UnicodeError)):
                wifi_commands(5,name,password)


class FakeTransport:
    def __init__(self, channel):
        self.channel, self.writes = channel, []
        self.closed = False
        self.confirm = True
    async def write(self, p):
        self.writes.append(p)
        if not self.confirm:
            return
        if p[1] == 0x14:
            self.channel.receive(packet(8, a=0 if u32(p,8) else 1,x=u32(p,4),y=u32(p,8),token=u32(p,16)))
        elif p[1] == 0x17:
            self.channel.receive(packet(10,a=p[2],b=p[3],y=u32(p,8),token=u32(p,16)))
        elif p[1] == 0x19:
            self.channel.receive(packet(22,a=1 if p[2] else 0,b=4,x=1,y=115200,token=u32(p,16)))
    async def close(self):
        self.closed = True


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.channel = Channel(lambda *x:self.events.append(x))
        self.channel.transport = FakeTransport(self.channel)
        self.channel.ready = True
        self.channel.capabilities = 0xc8
        self.channel.max_hz = 1000
        self.key = json.dumps(dict(profile='dm4310',id=1,feedbackId=2))
        self.channel.roster = [dict(key=self.key,family='dm',sampleHz=100)]
    async def asyncTearDown(self):
        await self.channel.close()

    async def test_remote_device_settings_ack_and_rejection(self):
        c = self.channel
        result = await c.handle('deviceSettings', [{'data':1, 'baud':115200}])
        self.assertEqual((result['status'],result['data'],result['baud']), (1,1,115200))
        self.assertEqual(c.transport.writes[-1],device_settings_command(data=1,baud=115200,token=c.token))
        self.assertEqual(self.events[-1][0],'deviceSettings')
        for settings in ({'data':2}, {'baud':1}, {'unrelated':1}):
            count = len(c.transport.writes)
            with self.assertRaises(ValueError):await c.handle('deviceSettings',[settings])
            self.assertEqual(len(c.transport.writes),count)

    async def test_uart_excludes_can_and_retains_raw_data(self):
        c = self.channel
        await c.handle('setPolling', [self.key, 1, True, 100])
        c.receive(packet(21, a=1, x=115200))
        self.assertTrue(c.uart)
        self.assertFalse(c.polls)
        with self.assertRaises(ValueError):
            await c.handle('manual', [dict(identifier=1, data=[])])
        with self.assertRaises(ValueError):
            await c.handle('send', [packet(0x12, x=500000).hex()])
        uart = bytes([1, 0x18, 3, 0, 0, 255, 65]) + bytes(9) + (7).to_bytes(4, 'little')
        await c.handle('send', [uart.hex()])
        self.assertEqual(c.transport.writes[-1], uart)
        raw = bytes([1, 19, 3, 0, 0, 255, 65]) + bytes(9) + (1).to_bytes(4, 'little')
        c.receive(raw)
        self.assertEqual(c.packets[-1][0], raw)
        c.subscription = ('stale',)
        c.receive(packet(21, a=0))
        with self.assertRaises(ValueError):
            await c.handle('send', [uart.hex()])
        self.assertFalse(c.uart)
        self.assertIsNone(c.subscription)

    async def test_settings_reads_names_and_legacy_commands_preserve_query_renewal(self):
        c = self.channel
        await c.handle('setPolling', [self.key, 1, True, 100])
        c.receive(packet(8, x=1, y=100, z=98))
        confirmed = dict(c.polls)
        metrics = dict(c.query_metrics)
        name = bytearray(packet(0x13, a=5))
        name[4:9] = b'Bench'
        commands = (device_settings_command(token=7), bytes(name), packet(0x1f, a=4, token=8))
        for command in commands:
            with self.subTest(opcode=command[1]):
                await c.handle('send', [command.hex()])
                self.assertEqual(c.polls, confirmed)
                self.assertEqual(c.query_metrics, metrics)
        c.polls[self.key] = (1, 100, 0)
        await c.handle('renew', [])
        self.assertEqual(c.transport.writes[-1][1], 0x14)
        self.assertIn(self.key, c.polls)

    async def test_bitrate_stops_queries_only_after_write_and_rejected_settings_keep_them(self):
        c = self.channel
        await c.handle('setPolling', [self.key, 1, True, 100])
        c.receive(packet(8, x=1, y=100, z=98))
        confirmed, metrics = dict(c.polls), dict(c.query_metrics)
        with self.assertRaises(ValueError):
            await c.handle('send', [packet(0x12, x=123).hex()])
        self.assertEqual(c.polls, confirmed)
        self.assertEqual(c.query_metrics, metrics)
        bitrate = packet(0x12, x=500000, token=9).hex()
        with patch.object(c.transport, 'write', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                await c.handle('send', [bitrate])
        self.assertEqual(c.polls, confirmed)
        self.assertEqual(c.query_metrics, metrics)
        await c.handle('send', [bitrate])
        self.assertFalse(c.polls or c.query_metrics)
        self.assertTrue(any(kind == 'queryState' and value['key'] == self.key
                            and not value['enabled'] and '波特率' in value['message']
                            for kind, value in self.events))

    async def test_manual_success_requires_can_result(self):
        c = self.channel
        await c.handle('manual',[dict(identifier=0x123,data=[1,2])])
        token = c.token
        self.assertIn(token,c.pending_tx)
        self.assertNotIn('成功',self.events[-1][1]['status'])
        c.receive(packet(2,token=token))
        self.assertNotIn(token,c.pending_tx)
        self.assertIn('CAN 发送成功',self.events[-1][1]['status'])
        await c.handle('manual',[dict(identifier=1,data=[])])
        await c.disconnect()
        self.assertTrue(any('未知' in d.get('status','') for _,d in self.events))

    async def test_manual_classic_channel_follows_request_token(self):
        c = self.channel
        for channel in (1, 2):
            await c.handle('manual', [dict(identifier=0x123, data=[], channel=channel)])
        second = c.token
        first = next(token for token in c.pending_tx if token != second)
        c.receive(packet(3, a=0xa0, token=second))
        self.assertIn('仲裁丢失', self.events[-1][1]['status'])
        c.receive(packet(2, a=0x20, token=first))
        c.flush_once()
        self.assertEqual([row['txChannel'] for row in self.events[-1][1]['items']], [2, 1])

    async def test_fd_completion_burst_flushes_before_eviction(self):
        c = self.channel
        events = []
        for token in range(1, 6):
            for p in can_command(0x636, bytes(range(64)), channel=2, fd=True, brs=True, token=token):
                events.append(bytes((1, 0x1d, p[2] | 0x80)) + p[3:])
        for p in events:
            c.receive(p)
        self.assertEqual(c.dropped, 0)
        name, first = self.events.pop()
        self.assertEqual(name, 'packets')
        c.flush_once()
        self.assertEqual(self.events, [])  # One control delivery can be in flight.
        c.submit('delivered', [first['delivery']])
        c.flush_once()
        name, second = self.events.pop()
        self.assertEqual(name, 'packets')
        self.assertEqual([r['hex'] for r in first['items'] + second['items']], [p.hex() for p in events])

        # If the page holds a batch, normal bounded overflow still counts evictions.
        for p in events:
            c.receive(p)
        self.assertEqual(c.dropped, len(events) - c.controls.maxlen)
        self.assertEqual(self.events, [])

    async def test_manual_fd_requires_all_matching_tx_fragments(self):
        c = self.channel
        await c.handle('manual', [dict(identifier=0x6a0, channel=2, fd=True, brs=True,
                                       data=bytes(range(64)), dlc=15)])
        token = c.token
        events = [bytearray(part) for part in c.transport.writes]
        for event in events:
            event[1] = 0x1d
            event[2] |= 0x80
        for event in reversed(events[1:]):
            c.receive(event)
        c.receive(events[1])
        for offset, flip in ((2, 0x80), (2, 0x20), (3, 1), (4, 1), (8, 16),
                             (9, 1), (11, 1), (12, 1), (16, 1)):
            wrong = events[0].copy()
            wrong[offset] ^= flip
            c.receive(wrong)
        c.receive(packet(2, token=token))
        self.assertIn(token, c.pending_tx)
        self.assertEqual(len(self.events), 1)
        c.receive(events[0])
        c.receive(events[0])
        self.assertNotIn(token, c.pending_tx)
        self.assertEqual(len(self.events), 2)
        self.assertIn('成功', self.events[-1][1]['status'])

    async def test_manual_fd_early_result_and_write_failure(self):
        c = self.channel
        fail_write = False
        async def write(part):
            event = bytearray(part)
            event[1] = 0x1d
            event[2] |= 0xc0
            c.receive(event)
            self.assertIn(c.token, c.pending_tx)
            if fail_write:
                raise OSError('write interrupted')
        c.transport.write = write
        args = [dict(identifier=1, data=[], fd=True)]
        await c.handle('manual', args)
        self.assertEqual(self.events[-1][1]['status'], 'CAN FD 发送失败')
        fail_write = True
        with self.assertRaises(OSError):
            await c.handle('manual', args)
        self.assertFalse(c.pending_tx)
        self.assertEqual([d['status'] for _, d in self.events if d['token'] == c.token],
                         ['等待 CAN 发送结果', '提交失败；结果未知'])

    async def test_manual_fd_missing_fragment_times_out_without_retry(self):
        c = self.channel
        await c.handle('manual', [dict(identifier=1, data=list(range(8)), fd=True)])
        first, second = c.transport.writes
        def tx_event(part):
            return bytes((1, 0x1d, part[2] | 0x80)) + part[3:]
        c.receive(tx_event(first))
        c.pending_tx[c.token].deadline = 0
        async def tick(_):
            if not c.pending_tx:
                raise asyncio.CancelledError
        with patch('can_scope.engine.asyncio.sleep', tick):
            with self.assertRaises(asyncio.CancelledError):
                await c.maintenance()
        c.receive(tx_event(second))
        self.assertIn('等待超时', self.events[-1][1]['status'])
        self.assertEqual(len(self.events), 2)
        self.assertEqual(len(c.transport.writes), 2)

    async def test_query_confirm_and_disconnect(self):
        c = self.channel
        await c.handle('setPolling',[self.key,1,True,700])
        self.assertIn(self.key,c.polls)
        self.assertTrue(self.events[-1][1]['enabled'])
        await c.handle('setPolling',[self.key,1,False,700])
        self.assertFalse(c.polls)
        await c.handle('setPolling',[self.key,1,True,100])
        c.receive(packet(8,a=4,x=1))
        self.assertFalse(c.polls)
        self.assertFalse(self.events[-1][1]['enabled'])

    async def test_removed_motor_stops_renewals_and_can_be_disabled(self):
        c = self.channel
        await c.handle('setPolling',[self.key,1,True,100])
        c.submit('dashboard',['[]'])
        self.assertFalse(c.polls)
        await c.handle('setPolling',[self.key,1,False,100])
        self.assertFalse(self.events[-1][1]['enabled'])

    async def test_query_metrics_are_confirmed_rate_statistics_only(self):
        c=self.channel
        await c.handle('setPolling',[self.key,1,True,700])
        self.events.clear()
        for p in [packet(8,x=1,y=700,z=633,token=123),packet(8,x=2,y=700,z=633),
                  packet(8,x=1,y=500,z=450)]:c.receive(p)
        self.assertFalse(self.events)
        p=packet(8,x=1,y=700,z=633)
        c.receive(p);c.receive(p)
        self.assertEqual(len(self.events),1)
        kind,state=self.events[-1]
        self.assertEqual((kind,state['key'],state['requested'],state['actual']),
                         ('queryMetrics',self.key,700,633))
        self.assertIn('实际查询 633 Hz',state['message'])
        self.assertNotIn('enabled',state)
        c.receive(packet(8,b=2,x=1,y=700,z=600))
        self.assertIn('未收到 CAN ACK',self.events[-1][1]['message'])
        self.assertIn(self.key,c.polls)
        await c.handle('setPolling',[self.key,1,False,700])
        self.assertFalse(c.query_metrics)
        count=len(self.events);c.receive(p);self.assertEqual(len(self.events),count)
        await c.handle('setPolling',[self.key,1,True,700])
        c.receive(p);self.assertEqual(self.events[-1][0],'queryMetrics')
        c.receive(packet(8,a=4,b=64,x=1))
        self.assertIn('Bus-off',self.events[-1][1]['message'])
        self.assertFalse(c.polls);self.assertFalse(c.query_metrics)

    async def test_query_metrics_do_not_cross_motors_or_disconnect(self):
        c=self.channel;other=json.dumps(dict(profile='dm4310',id=2,feedbackId=3))
        c.polls={self.key:(1,100,0),other:(2,500,0)}
        c.receive(packet(8,x=1,y=100,z=98));c.receive(packet(8,x=2,y=500,z=470))
        self.assertEqual([(d['key'],d['actual'])for k,d in self.events if k=='queryMetrics'],
                         [(self.key,98),(other,470)])
        await c.disconnect();self.assertFalse(c.query_metrics)
        count=len(self.events);c.receive(packet(8,x=1,y=100,z=97))
        self.assertEqual(len(self.events),count)

    async def test_query_metrics_cleared_when_dashboard_or_data_mode_changes(self):
        c=self.channel
        await c.handle('setPolling',[self.key,1,True,100])
        c.receive(packet(8,x=1,y=100,z=98))
        self.assertTrue(c.query_metrics)
        c.submit('dashboard',['[]']);self.assertFalse(c.query_metrics)
        c.polls[self.key]=(1,100,0);c.receive(packet(8,x=1,y=100,z=98))
        c.receive(packet(21,a=1,x=115200))
        self.assertFalse(c.query_metrics);self.assertFalse(c.polls)

    async def test_query_validation_and_timeout_resolve_ui_state(self):
        c=self.channel
        for changes,args in [({'uart':True},[self.key,1,True,100]),
                             ({'capabilities':0},[self.key,1,True,100]),
                             ({},[self.key,0,True,100]),({},[self.key,2,True,100])]:
            with patch.multiple(c,**changes) if changes else patch.object(c,'ready',True):
                with self.assertRaises(ValueError):await c.handle('setPolling',args)
            kind,state=self.events[-1]
            self.assertEqual((kind,state['key'],state['enabled']),('queryState',self.key,False))
        await c.handle('setPolling',[self.key,1,True,100])
        with self.assertRaises(ValueError):await c.handle('setPolling',[self.key,1,True,0])
        self.assertIn(self.key,c.polls)
        self.assertTrue(self.events[-1][1]['enabled'])
        with patch.object(c,'acknowledge',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):await c.handle('setPolling',[self.key,1,False,100])
        self.assertFalse(c.polls)
        self.assertFalse(self.events[-1][1]['enabled'])

    async def test_full_command_queue_resolves_query_ui_without_writing(self):
        c=self.channel
        for _ in range(c.commands.maxsize):c.enqueue('renew',[])
        c.enqueue('setPolling',[self.key,1,True,100])
        self.assertEqual(self.events[-2][0],'queryState')
        self.assertFalse(self.events[-2][1]['enabled'])
        c.polls[self.key]=(1,100,0)
        c.enqueue('setPolling',[self.key,1,False,100])
        self.assertTrue(self.events[-2][1]['enabled'])
        self.assertFalse(c.transport.writes)

    async def test_detail_revision_filters_stale_samples(self):
        c = self.channel
        await c.handle('showDetail',[self.key])
        self.assertEqual(c.applied_mode,2)
        c.receive(packet(11,x=c.revision-1))
        self.assertFalse(c.packets)
        c.receive(packet(11,x=c.revision))
        self.assertEqual(len(c.packets),1)
        await c.handle('leaveDetail',[])
        self.assertEqual(c.applied_mode,0)
        self.assertFalse(c.packets)

    async def test_page_subscription_quiet_summary_and_silent_channel(self):
        c = self.channel
        await c.handle('setMonitorVisible', [False])
        self.assertEqual(c.applied_mode, 1)
        self.assertEqual(c.transport.writes[-1][3], 1)
        revision = c.revision
        c.receive(packet(9, a=1, b=1, x=1, y=1, token=revision-1))
        self.assertFalse(any(k == 'onlineSummary' for k, _ in self.events))
        c.receive(packet(9, a=1, b=1, x=1, y=1, token=revision))
        self.assertTrue(self.events[-1][1]['online'])
        temperatures = bytearray(packet(16, b=1, token=revision))
        temperatures[4] = 1
        temperatures[6] = 42
        c.receive(temperatures)
        self.assertEqual(self.events[-1][1]['temperatures'], [42])
        c.receive(packet(1))
        self.assertFalse(c.packets)
        await c.handle('setChannelVisible', [False])
        self.assertEqual(c.applied_mode, 3)
        await c.handle('setChannelVisible', [True])
        self.assertEqual(c.applied_mode, 1)
        await c.handle('setMonitorVisible', [True])
        self.assertEqual(c.applied_mode, 0)
        c.receive(packet(1))
        self.assertEqual(len(c.packets), 1)

    async def test_unchanged_subscription_keeps_revision_and_detail_samples(self):
        c = self.channel
        await c.handle('showDetail', [self.key])
        revision, writes = c.revision, len(c.transport.writes)
        await c.handle('subscribe', [])
        self.assertEqual(c.revision, revision)
        self.assertEqual(len(c.transport.writes), writes)
        c.receive(packet(11, x=revision))
        self.assertEqual(len(c.packets), 1)

    async def test_failed_subscription_does_not_reuse_previous_revision(self):
        c = self.channel
        await c.subscribe()
        previous = c.revision
        with patch.object(c, 'acknowledge', side_effect=asyncio.TimeoutError):
            await c.handle('setMonitorVisible', [False])
        self.assertIsNone(c.subscription)
        await c.handle('setMonitorVisible', [True])
        self.assertEqual(c.revision, previous+2)
        self.assertEqual(c.applied_mode, 0)
        self.assertEqual(u32(c.transport.writes[-1], 16), c.revision)

    async def test_bounded_telemetry_and_command_queue(self):
        c = self.channel
        for _ in range(10000):
            c.receive(packet(1))
        self.assertEqual(len(c.packets),512)
        self.assertEqual(c.dropped,9488)
        for _ in range(100):
            c.submit('send',['bad'])
        self.assertEqual(c.commands.qsize(),32)
        c.submit('disconnect',[])
        self.assertEqual(c.commands.qsize(),1)

    async def test_secrets_not_emitted_to_web(self):
        self.channel.network_status(dict(id='0123456789ab',fp='11'*32,token='22'*32,state=2))
        self.assertNotIn('22'*32,json.dumps(self.events))
        self.assertNotIn('11'*32,json.dumps(self.events))
        self.assertNotIn('token', self.channel.saved)
        self.assertNotIn('fp', self.channel.saved)
        self.assertEqual(self.channel.saved['id'], '0123456789ab')

    async def test_wifi_scan_without_saved_authentication(self):
        c = self.channel
        c.ready = False
        c.mode = 'wifi'
        c.saved.clear()
        device = dict(address='wifi:192.168.1.42', id='0123456789ab', transport='wifi')
        async def discovered(identity, found):
            self.assertIsNone(identity)
            found(device)
        with patch('can_scope.engine.discover', discovered):
            await c.handle('scan', [])
        self.assertEqual(c.devices[device['address']], device)

    async def test_ble_wifi_read_and_scan_preserve_can_queries(self):
        c = self.channel
        c.mode = 'ble'
        c.ready = True
        c.polls[self.key] = (1, 100, 0)
        c.query_metrics[self.key] = '100 Hz'
        class WifiRead(BleTransport):
            def __init__(self):
                pass
            async def provision(self, operation, ssid, password, status, networks):
                self.operation = operation
                status(dict(state=0, error=0, busy=False, ip=''))
                if operation == 2:
                    networks([])
            async def close(self):
                pass
        c.transport = WifiRead()
        for operation in (1, 2):
            with self.subTest(operation=operation):
                await c.handle('wifiConfigure', [operation, '', ''])
                self.assertIn(self.key, c.polls)
                self.assertIn(self.key, c.query_metrics)
        results = [value for kind, value in self.events if kind == 'wifiResult']
        self.assertEqual([value['busy'] for value in results], [True, False, True, False])

    async def test_ble_wifi_failure_and_cancel_release_busy_ui(self):
        c = self.channel
        c.mode = 'ble'
        c.ready = True
        class WifiFail(BleTransport):
            def __init__(self):
                pass
            async def provision(self, *args):
                raise OSError('synthetic BLE failure')
            async def close(self):
                pass
        c.transport = WifiFail()
        with self.assertRaises(OSError):
            await c.handle('wifiConfigure', [1, '', ''])
        self.assertFalse(c.busy)
        self.assertEqual([value for kind, value in self.events if kind == 'wifiResult'][-1],
                         {'busy': False, 'message': 'Wi-Fi 操作失败：synthetic BLE failure'})
        cancelled = asyncio.Event()
        class WifiCancel(BleTransport):
            def __init__(self):
                pass
            async def provision(self, *args):
                await cancelled.wait()
            async def close(self):
                pass
        c.transport = WifiCancel()
        task = asyncio.create_task(c.handle('wifiConfigure', [1, '', '']))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(c.busy)
        self.assertFalse([value for kind, value in self.events if kind == 'wifiResult'][-1]['busy'])

    async def test_ble_wifi_apply_and_clear_stop_can_queries(self):
        c = self.channel
        c.mode = 'ble'
        c.ready = True
        c.polls[self.key] = (1, 100, 0)
        c.query_metrics[self.key] = '100 Hz'
        class WifiMutate(BleTransport):
            def __init__(self):
                pass
            async def provision(self, operation, ssid, password, status, networks, **kwargs):
                self.handoff = kwargs.get('handoff', False)
                status(dict(state=0, error=0, busy=False, ip=''))
            async def close(self):
                pass
        transport = WifiMutate()
        c.transport = transport
        await c.handle('wifiConfigure', [5, 'Test', '12345678'])
        self.assertFalse(c.polls or c.query_metrics)
        self.assertTrue(transport.handoff)
        self.assertTrue(c.mode == 'wifi' and not c.ready and c.transport is None)

    async def test_busy_wifi_rejects_late_mutating_commands_without_queueing(self):
        c = self.channel
        c.busy = True
        for name, args in (
                ('send', [packet(0x12, x=500000, token=7).hex()]),
                ('deviceSettings', [{'data': 1}]), ('blePair', [1]),
                ('uartSend', [1, '00']), ('manual', [dict(identifier=1, data=[])]),
                ('setPolling', [self.key, 1, True, 100]), ('subscribe', []),
                ('connectionMode', ['wifi'])):
            with self.subTest(name=name):
                before = list(getattr(c.transport, 'writes', []))
                c.submit(name, args)
                self.assertEqual(getattr(c.transport, 'writes', []), before)
                self.assertFalse(c.commands.qsize())
                self.assertIn('Wi-Fi 配置进行中', self.events[-1][1]['message'])
        c.busy = False
        c.submit('deviceSettings', [{'data': 1}])
        self.assertEqual(c.commands.qsize(), 1)

    def usb_wifi_fixture(self, replies):
        c = self.channel
        c.mode = 'usb'
        c.transport = UsbTransport(c.receive, lambda _: None)
        writes = []
        async def write(payload):
            writes.append(bytes(payload))
            response = replies.pop(0) if len(replies) > 1 else replies[0]
            if response is None:
                return
            if isinstance(response, Exception):
                raise response
            capability, sequence, busy, error = response
            status = bytearray(packet(23, a=error, b=4 if error else 0, token=1))
            status[4:6] = bytes((busy, capability))
            status[12:16] = sequence.to_bytes(4, 'little')
            c.receive(bytes(status))
        c.transport.write = write
        return writes

    async def test_usb_wifi_clear_polls_receipt_without_replaying_clear(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(1, 0xffffffff, 0, 0), (1, 0xffffffff, 1, 0),
                                        (1, 0xffffffff, 1, 0), (1, 0, 0, 0)])
        c.saved['ip'] = '192.168.1.42'
        c.uart = False
        c.polls['retained'] = (1, 100, 0)
        c.query_metrics['retained'] = '100 Hz'
        with patch('can_scope.engine.USB_WIFI_POLL_SECONDS', .001):
            await c.handle('wifiConfigure', [6, '', ''])
        self.assertEqual([p[0] for p in writes], [1, 6, 1, 1])
        self.assertNotIn('ip', c.saved)
        self.assertTrue(c.ready and not c.uart)
        self.assertIn('retained', c.polls)
        self.assertEqual(c.query_metrics['retained'], '100 Hz')
        self.assertTrue(any(kind == 'wifiStatus' and value.get('cleared') and value['transport'] == 'usb'
                            for kind, value in self.events))
        self.assertEqual([value['busy'] for kind, value in self.events if kind == 'wifiResult'], [True, False])

    async def test_usb_wifi_clear_refuses_old_firmware_without_sending_mutation(self):
        writes = self.usb_wifi_fixture([(0, 0, 0, 0)])
        with self.assertRaisesRegex(ValueError, '更新固件'):
            await self.channel.handle('wifiConfigure', [6, '', ''])
        self.assertEqual([p[0] for p in writes], [1])
        self.assertFalse(self.channel.busy)
        self.assertFalse([value for kind, value in self.events if kind == 'wifiResult'][-1]['busy'])

    async def test_usb_wifi_clear_failure_is_not_reported_as_success(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(1, 7, 0, 0), (1, 8, 0, 5)])
        c.saved['ip'] = '192.168.1.42'
        with self.assertRaisesRegex(ValueError, '错误码 5'):
            await c.handle('wifiConfigure', [6, '', ''])
        self.assertEqual([p[0] for p in writes], [1, 6])
        self.assertIn('ip', c.saved)
        self.assertFalse(any(kind == 'wifiStatus' and value.get('cleared') for kind, value in self.events))
        self.assertFalse(c.busy)

    async def test_usb_wifi_rejected_clear_ack_fails_immediately(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(1, 7, 0, 0)])
        status_write = c.transport.write
        async def write(payload):
            if payload[0] != 6:
                return await status_write(payload)
            writes.append(bytes(payload))
            # A different opcode/session must not reject this operation.
            c.receive(packet(18, a=3, b=1, x=c.transport.session))
            c.receive(packet(18, a=3, b=6, x=c.transport.session ^ 1))
            c.receive(packet(18, a=3, b=6, x=c.transport.session))
            c.receive(bytes((1, 23, 0, 0, 0, 1)) + bytes(6) + (7).to_bytes(4, 'little') + bytes(4))
        c.transport.write = write
        with self.assertRaisesRegex(ValueError, '错误码 3'):
            await asyncio.wait_for(c.handle('wifiConfigure', [6, '', '']), .1)
        self.assertEqual([p[0] for p in writes], [1, 6])
        self.assertFalse(c.busy)

    async def test_usb_wifi_clear_wrong_completion_is_not_success(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(1, 7, 0, 0), (1, 9, 0, 0)])
        with self.assertRaisesRegex(ValueError, '响应无效'):
            await c.handle('wifiConfigure', [6, '', ''])
        self.assertEqual([p[0] for p in writes], [1, 6])
        self.assertFalse(any(kind == 'wifiStatus' and value.get('cleared') for kind, value in self.events))

    async def test_usb_wifi_clear_idle_without_receipt_times_out_and_unblocks_ui(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(1, 7, 0, 0)])
        with patch('can_scope.engine.USB_WIFI_CLEAR_TIMEOUT', .02), \
             patch('can_scope.engine.USB_WIFI_POLL_SECONDS', .001):
            with self.assertRaisesRegex(TimeoutError, '结果未知'):
                await c.handle('wifiConfigure', [6, '', ''])
        self.assertEqual(sum(p[0] == 6 for p in writes), 1)
        self.assertFalse(c.busy)
        self.assertIsNone(c.usb_wifi_waiter)
        self.assertFalse([value for kind, value in self.events if kind == 'wifiResult'][-1]['busy'])

    async def test_usb_wifi_clear_cancel_and_transport_failure_unblock_ui(self):
        c = self.channel
        for response in (None, OSError('write failed')):
            with self.subTest(response=response):
                self.events.clear()
                writes = self.usb_wifi_fixture([(1, 0, 0, 0), response])
                task = asyncio.create_task(c.handle('wifiConfigure', [6, '', '']))
                while len(writes) < 2:
                    await asyncio.sleep(0)
                if response is None:
                    task.cancel()
                with self.assertRaises(asyncio.CancelledError if response is None else OSError):
                    await task
                self.assertFalse(c.busy)
                self.assertIsNone(c.usb_wifi_waiter)
                self.assertFalse([value for kind, value in self.events if kind == 'wifiResult'][-1]['busy'])

    async def test_usb_wifi_status_accepts_legacy_and_rejects_radio_operations(self):
        c = self.channel
        writes = self.usb_wifi_fixture([(0, 0, 0, 0)])
        await c.handle('wifiConfigure', [1, '', ''])
        self.assertEqual([p[0] for p in writes], [1])
        for operation in (2, 5):
            with self.assertRaisesRegex(ValueError, '请使用 BLE'):
                await c.handle('wifiConfigure', [operation, 'not sent', ''])
        self.assertEqual([p[0] for p in writes], [1])

    async def test_owner_cancel_connect_drops_old_commands(self):
        c = self.channel
        c.start()
        block = asyncio.Event()
        async def stuck(*_):
            await block.wait()
        with patch('can_scope.engine.scan_ble',stuck):
            c.ready=False
            c.submit('scan',[])
            await asyncio.sleep(.01)
            c.submit('disconnect',[])
            # Wait for the idle state instead of a fixed 30 ms: Windows timer
            # granularity (~15.6 ms) made the fixed sleep too short on CI.
            idle = lambda: any(k=='state' and v['value']=='idle' for k,v in self.events)
            for _ in range(100):
                if idle():break
                await asyncio.sleep(.01)
        self.assertFalse(c.ready)
        self.assertTrue(idle())

    async def test_wifi_connection_setup_retries_only_transient_failures(self):
        c = self.channel
        instances = []
        outcomes = [TimeoutError(), ConnectionRefusedError(), None]
        class Settling:
            def __init__(self, *_):
                self.closed = False
                instances.append(self)
            async def connect(self, *_, **__):
                outcome = outcomes.pop(0)
                if outcome:raise outcome
            async def close(self):self.closed = True
        with patch('can_scope.engine.LanTransport', Settling), patch('can_scope.engine.asyncio.sleep', new=AsyncMock()):
            await c.handle('connect', ['wifi:192.168.1.2'])
        self.assertTrue(c.ready)
        self.assertEqual(len(instances), 3)
        self.assertTrue(all(t.closed for t in instances[:-1]))
        self.assertFalse(instances[-1].closed)
        self.assertEqual(c.saved['ip'], '192.168.1.2')
        for failure in (ValueError('pin mismatch'), TimeoutError()):
            instances.clear()
            outcomes[:] = [failure]*3
            with patch('can_scope.engine.LanTransport', Settling), patch('can_scope.engine.asyncio.sleep', new=AsyncMock()):
                with self.assertRaises(type(failure)):
                    await c.handle('connect', ['wifi:192.168.1.2'])
            self.assertEqual(len(instances), 1 if isinstance(failure, ValueError) else 3)
            self.assertTrue(all(t.closed for t in instances))
            self.assertFalse(c.ready)


@unittest.skipIf(os.environ.get('CAN_TEST_NO_KEY_FILES') == '1',
                 'CAN_TEST_NO_KEY_FILES=1: skip TLS integration that creates private key files')
class TlsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.key,self.cert = root/'key.pem',root/'cert.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=can-test','-keyout',str(self.key),'-out',str(self.cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.cert.read_text())).hexdigest()
        self.auth = []
        self.done = asyncio.Event()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.maximum_version=context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        async def server(reader,writer):
            try:
                auth = await reader.readexactly(36)
                self.auth.append(auth)
                writer.write(b'OK');await writer.drain();await asyncio.sleep(.01)
                writer.write(b'01'+packet(4)[:7]);await writer.drain();await asyncio.sleep(.01)
                writer.write(packet(4)[7:]+packet(14));await writer.drain()
                await reader.read()
            except (asyncio.IncompleteReadError,ConnectionError):
                pass
            finally:
                writer.close()
                try: await writer.wait_closed()
                except ConnectionError: pass
                self.done.set()
        self.server = await asyncio.start_server(server,'127.0.0.1',0,ssl=context)
        self.port = self.server.sockets[0].getsockname()[1]
    async def asyncTearDown(self):
        self.server.close();await self.server.wait_closed()
        await asyncio.wait_for(self.done.wait(),2)
        self.tmp.cleanup()

    async def test_fragmented_tls_without_token(self):
        packets=[]
        client=LanTransport(packets.append,lambda _:None)
        try:
            await client.connect('127.0.0.1',self.pin,'12'*32,self.port)
            await asyncio.sleep(.08)
            self.assertEqual(self.auth,[b'CAN1'+bytes(32)])
            self.assertEqual(packets,[packet(4),packet(14)])
        finally:
            await client.close()

    async def test_connection_ignores_saved_pin(self):
        client=LanTransport(lambda _:None,lambda _:None)
        try:
            await client.connect('127.0.0.1','00'*32,'12'*32,self.port)
            self.assertEqual(self.auth,[b'CAN1'+bytes(32)])
        finally:
            await client.close()

    async def test_interface_hint_keeps_no_auth_greeting(self):
        client=LanTransport(lambda _:None,lambda _:None)
        try:
            with patch('can_scope.lan_routes.interface_for', new=AsyncMock(return_value='test')), patch('can_scope.lan_routes.bind_device'):
                await client.connect('127.0.0.1','00'*32,'12'*32,self.port,identity='0123456789ab')
            self.assertEqual(self.auth,[b'CAN1'+bytes(32)])
        finally:
            await client.close()

class BleTests(unittest.IsolatedAsyncioTestCase):
    async def test_tls_session_without_saved_credentials(self):
        from unittest.mock import Mock
        reader = asyncio.StreamReader()
        writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
        client = LanTransport(lambda _: None, lambda _: None)
        route = AsyncMock(return_value=None)
        opened = AsyncMock(return_value=(reader, writer))
        try:
            with patch('can_scope.lan_routes.interface_for', route), \
                 patch('can_scope.lan_routes.open_connection', opened):
                result = await client.open_authenticated('192.168.1.42', None, None,
                                                         32323, None, b'CAN1')
            self.assertIs(result, reader)
            writer.write.assert_called_once_with(b'CAN1' + bytes(32))
            writer.get_extra_info.assert_not_called()
            self.assertEqual(opened.call_args.args[2].verify_mode, ssl.CERT_NONE)
            route.assert_awaited_once_with('192.168.1.42', None, 32323)
        finally:
            await client.close()

    async def test_platform_service_cache_options_without_pairing(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        for platform in ('win32', 'linux'):
            with self.subTest(platform=platform):
                client = SimpleNamespace(
                    is_connected=True, connect=AsyncMock(), start_notify=AsyncMock(),
                    disconnect=AsyncMock(), pair=AsyncMock(side_effect=AssertionError('Unexpected pairing')),
                    services=SimpleNamespace(get_service=lambda _: True,
                                             get_characteristic=lambda _: None))
                constructor = Mock(return_value=client)
                transport = BleTransport(lambda _: None, lambda _: None)
                with patch('bleak.BleakClient', constructor), patch('can_scope.transports.sys.platform', platform):
                    await transport.connect('example')
                    await transport.close()
                constructor.assert_called_once()
                if platform == 'win32':
                    self.assertEqual(constructor.call_args.kwargs['winrt'], {'use_cached_services': False})
                else:
                    self.assertNotIn('winrt', constructor.call_args.kwargs)
                client.pair.assert_not_awaited()
                client.disconnect.assert_awaited_once()

    async def test_ble_connect_timeout_cleans_up(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        async def hang():
            await asyncio.sleep(60)
        client = SimpleNamespace(
            is_connected=True,
            connect=AsyncMock(side_effect=hang),
            disconnect=AsyncMock(),
            services=SimpleNamespace(get_service=lambda _: True,
                                     get_characteristic=lambda _: None),
        )
        transport = BleTransport(lambda _: None, lambda _: None)
        with patch('bleak.BleakClient', Mock(return_value=client)), \
             patch('can_scope.transports.BLE_CONNECT_TIMEOUT', .01):
            with self.assertRaisesRegex(TimeoutError, '连接或通知订阅超时'):
                await transport.connect('example')
        client.disconnect.assert_awaited_once()

    async def test_ble_notify_timeout_cleans_up(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        async def hang(*_):
            await asyncio.sleep(60)
        client = SimpleNamespace(
            is_connected=True,
            connect=AsyncMock(),
            start_notify=AsyncMock(side_effect=hang),
            disconnect=AsyncMock(),
            services=SimpleNamespace(get_service=lambda _: True,
                                     get_characteristic=lambda _: None),
        )
        transport = BleTransport(lambda _: None, lambda _: None)
        with patch('bleak.BleakClient', Mock(return_value=client)), \
             patch('can_scope.transports.BLE_NOTIFY_TIMEOUT', .01):
            with self.assertRaisesRegex(TimeoutError, '连接或通知订阅超时'):
                await transport.connect('example')
        client.disconnect.assert_awaited_once()

    async def test_ble_close_timeout_and_late_disconnect_are_quiet(self):
        from types import SimpleNamespace
        async def hang():
            await asyncio.sleep(60)
        lost = []
        transport = BleTransport(lambda _: None, lost.append)
        transport.client = SimpleNamespace(is_connected=True,
                                           disconnect=AsyncMock(side_effect=hang))
        client = transport.client
        with patch('can_scope.transports.BLE_CLOSE_TIMEOUT', .01):
            await asyncio.wait_for(transport.close(), .1)
            await transport.close()
        transport.lost()
        self.assertTrue(transport.closed)
        self.assertIsNone(transport.client)
        client.disconnect.assert_awaited_once()
        self.assertEqual(lost, [])

    async def test_ble_cleanup_error_preserves_connection_failure(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from bleak.exc import BleakError
        client = SimpleNamespace(is_connected=True,
                                 connect=AsyncMock(side_effect=ValueError('original failure')),
                                 disconnect=AsyncMock(side_effect=BleakError('cleanup failure')))
        transport = BleTransport(lambda _: None, lambda _: None)
        with patch('bleak.BleakClient', Mock(return_value=client)):
            with self.assertRaisesRegex(ValueError, 'original failure'):
                await transport.connect('example')
        self.assertIsNone(transport.client)

    async def test_winrt_batch_preference_lifetime_and_fallback(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from can_scope.protocol import BATCH_NOTIFY, COMPACT_NOTIFY, NOTIFY
        for selected, rejected in ((COMPACT_NOTIFY, False), (BATCH_NOTIFY, False), (BATCH_NOTIFY, True), (NOTIFY, False)):
            batched = selected != NOTIFY
            with self.subTest(batched=batched, rejected=rejected):
                lease = Mock()
                request = Mock(return_value=lease, side_effect=OSError() if rejected else None)
                device = SimpleNamespace(request_preferred_connection_parameters=request)
                client = SimpleNamespace(
                    _backend=SimpleNamespace(_requester=device), is_connected=True,
                    connect=AsyncMock(), start_notify=AsyncMock(), disconnect=AsyncMock(),
                    services=SimpleNamespace(get_service=lambda _: True,
                                             get_characteristic=lambda uuid: uuid if uuid == selected else None))
                api = SimpleNamespace(BluetoothLEPreferredConnectionParameters=SimpleNamespace(throughput_optimized=7))
                modules = {'bleak': SimpleNamespace(BleakClient=lambda *a, **kw: client),
                           'winrt.windows.devices.bluetooth': api}
                transport = BleTransport(lambda _: None, lambda _: None)
                with patch.dict(sys.modules, modules), patch('can_scope.transports.sys.platform', 'win32'):
                    await transport.connect('example')
                    client.start_notify.assert_awaited_once_with(
                        selected, transport.compact_notification if selected == COMPACT_NOTIFY else transport.notification)
                    transport.lost()
                    await transport.close()
                self.assertEqual(request.call_count, int(batched))
                self.assertEqual(lease.close.call_count, int(batched and not rejected))
                client.disconnect.assert_awaited_once()

    async def test_batched_notifications_validate_then_preserve_order(self):
        received = []
        link = BleTransport(received.append, lambda _: None)
        frames = [packet(1, x=i) for i in range(12)]
        link.notification(None, b''.join(frames))
        self.assertEqual(received, frames)
        for invalid in (b'', bytes(19), bytes(241), b''.join(frames)+b'x', frames[0]+bytes(20)):
            link.notification(None, invalid)
            self.assertEqual(received, frames)

    async def test_compact_notification_preserves_literal_and_rejects_partial_datagram(self):
        received = []
        link = BleTransport(received.append, lambda _: None)
        frames = [packet(1, b=8, x=0x123, y=i, z=i+20) for i in range(3)]
        tail = packet(0x1d, x=0x456)
        value = b'\xd3\x17\x03\x01' + frames[0][:8] + b''.join(p[8:] for p in frames) + tail
        for invalid in (value[:-1], value+b'x', value[:-20]+bytes(20)):
            link.compact_notification(None, invalid)
        link.notification(None, value)
        self.assertEqual(received, [])
        link.compact_notification(None, value)
        link.compact_notification(None, tail)
        self.assertEqual(received, frames+[tail, tail])

    async def test_native_gatt_and_provisioning_without_pairing(self):
        import types
        from can_scope.protocol import SERVICE, NETWORK, WRITE, NOTIFY
        instances=[]
        class FakeClient:
            def __init__(self, device, **kwargs):
                self.is_connected=False
                self.services=types.SimpleNamespace(get_service=lambda uuid: object() if uuid==SERVICE else None)
                self.writes=[];self.paired=False;instances.append(self)
            async def connect(self): self.is_connected=True
            async def disconnect(self): self.is_connected=False
            async def pair(self): raise AssertionError('Pairing must not be requested')
            async def start_notify(self, uuid, callback):
                self.notifier=(uuid,callback)
            async def write_gatt_char(self, uuid, p, response):
                assert response
                self.writes.append((uuid,bytes(p)))
            async def read_gatt_char(self, uuid):
                if self.writes[-1][1][0] == 7:
                    return json.dumps(dict(scan=[dict(ssid='Lab', rssi=-40)], total=1)).encode()
                return json.dumps(dict(id='0123456789ab',fp='11'*32,token='22'*32,state=2,error=0,busy=False)).encode()
        with patch.dict(sys.modules,bleak=types.SimpleNamespace(BleakClient=FakeClient)):
            got=[]
            transport=BleTransport(got.append,lambda _:None)
            await transport.connect('01:02:03:04:05:06')
            client=instances[0]
            self.assertEqual(client.notifier[0],NOTIFY)
            client.notifier[1](None,bytearray(packet(4)))
            self.assertEqual(got,[packet(4)])
            await transport.write(packet(0x12,x=500000))
            self.assertEqual(client.writes[0][0],WRITE)
            statuses=[]
            await transport.provision(5,'Test WiFi','12345678',statuses.append,lambda _:None)
            self.assertFalse(client.paired)
            self.assertEqual(client.writes[1][1][0],3)
            self.assertEqual(client.writes[-1][1][0],5)
            self.assertEqual(len(statuses),1)
            networks=[]
            await transport.provision(2,'','',statuses.append,networks.extend)
            self.assertEqual(networks,[dict(ssid='Lab',rssi=-40)])
            self.assertFalse(client.paired)
            await transport.close()
            self.assertFalse(client.is_connected)

    async def test_network_read_retries_torn_long_read(self):
        import types
        from can_scope import transports
        status=json.dumps(dict(id='0123456789ab',fp='11'*32,token='22'*32,state=2,error=0,busy=False)).encode()
        page=json.dumps(dict(scan=[['4c6162',-40,3,6]],total=1,offset=0)).encode()
        class FakeClient:
            is_connected=True
            def __init__(self): self.writes=[];self.torn={1:1,7:1}
            async def write_gatt_char(self, uuid, p, response): self.writes.append(bytes(p))
            async def read_gatt_char(self, uuid):
                op=self.writes[-1][0];value=page if op==7 else status
                if self.torn.get(op):
                    self.torn[op]-=1
                    return bytearray(value[:len(value)-30])
                return bytearray(value)
        transport=BleTransport(lambda _:None,lambda _:None)
        transport.client=FakeClient()
        statuses=[];networks=[]
        with patch.object(transports,'NETWORK_READ_RETRY_DELAY',0):
            await transport.provision(2,'','',statuses.append,networks.extend)
        self.assertEqual(statuses[-1]['state'],2)
        self.assertEqual(networks,[['4c6162',-40,3,6]])
        class Broken(FakeClient):
            async def read_gatt_char(self, uuid): return bytearray(status[:-30])
        transport.client=Broken()
        with patch.object(transports,'NETWORK_READ_RETRY_DELAY',0):
            with self.assertRaisesRegex(ValueError,'不完整'):
                await transport.provision(1,'','',statuses.append,networks.extend)

    async def test_network_att_insufficient_resources_retries_only_safe_requests(self):
        from can_scope import transports
        status=lambda busy: json.dumps(dict(id='0123456789ab',fp='11'*32,token='22'*32,state=2,error=0,busy=busy)).encode()
        page=json.dumps(dict(scan=[['4c6162',-40,3,6]],total=1,offset=0)).encode()
        busy_error=lambda: Exception('Operation failed with ATT error: 0x11 (Insufficient Resources)')
        class FakeClient:
            is_connected=True
            def __init__(self, fail_writes=(), fail_reads=0, scan_accepted=True):
                self.writes=[];self.fail_writes=list(fail_writes);self.fail_reads=fail_reads
                self.scan_accepted=scan_accepted;self.scanning=False;self.polls=0
            async def write_gatt_char(self, uuid, p, response):
                self.writes.append(bytes(p))
                if self.fail_writes and self.fail_writes[0]==p[0]:
                    self.fail_writes.pop(0)
                    if p[0]==2 and self.scan_accepted: self.scanning=True
                    raise busy_error()
                if p[0]==2: self.scanning=True
            async def read_gatt_char(self, uuid):
                if self.fail_reads:
                    self.fail_reads-=1;raise busy_error()
                if self.writes[-1][0]==7: return bytearray(page)
                if self.scanning:
                    self.polls+=1
                    if self.polls>1: self.scanning=False
                    return bytearray(status(True))
                return bytearray(status(False))
        transport=BleTransport(lambda _:None,lambda _:None)
        with patch.object(transports,'NETWORK_BUSY_RETRY_DELAY',0), patch.object(transports,'NETWORK_READ_RETRY_DELAY',0), \
                patch.object(transports.asyncio,'sleep',AsyncMock()):
            # STATUS write, page-select write and reads recover from 0x11.
            transport.client=FakeClient(fail_writes=(1,7),fail_reads=2)
            networks=[]
            await transport.provision(2,'','',lambda _:None,networks.extend)
            self.assertEqual(networks,[['4c6162',-40,3,6]])
            self.assertEqual([w[0] for w in transport.client.writes].count(2),1)
            # SCAN accepted but answered 0x11: confirm via STATUS, never resend SCAN.
            transport.client=FakeClient(fail_writes=(2,))
            networks=[]
            await transport.provision(2,'','',lambda _:None,networks.extend)
            self.assertEqual([w[0] for w in transport.client.writes].count(2),1)
            self.assertEqual(networks,[['4c6162',-40,3,6]])
            # SCAN rejected with 0x11 and device idle: SCAN is repeated.
            transport.client=FakeClient(fail_writes=(2,),scan_accepted=False)
            networks=[]
            await transport.provision(2,'','',lambda _:None,networks.extend)
            self.assertEqual([w[0] for w in transport.client.writes].count(2),2)
            self.assertEqual(networks,[['4c6162',-40,3,6]])
            # APPLY credentials are never retried.
            transport.client=FakeClient(fail_writes=(3,))
            with self.assertRaisesRegex(Exception,'0x11'):
                await transport.provision(5,'Lab','12345678',lambda _:None,lambda _:None)
            self.assertEqual([w[0] for w in transport.client.writes],[3])
            # Persistent 0x11 on STATUS gives up after the bounded attempts.
            transport.client=FakeClient(fail_writes=(1,)*transports.NETWORK_BUSY_ATTEMPTS)
            with self.assertRaisesRegex(Exception,'0x11'):
                await transport.provision(1,'','',lambda _:None,lambda _:None)
            self.assertEqual(len(transport.client.writes),transports.NETWORK_BUSY_ATTEMPTS)
            self.assertFalse(transports.att_insufficient_resources(Exception('ATT error: 0x0e')))
            self.assertTrue(transports.att_insufficient_resources(Exception('Protocol Error 0x11: Insufficient Resources')))

    async def test_network_retry_uses_bleak3_protocol_error_code(self):
        from can_scope import transports
        # Mirrors bleak 3.0.1 bleak.exc.BleakGATTProtocolError: args=(code, message),
        # message uses the singular "Insufficient Resource" and no "0x11".
        class BleakGATTProtocolError(Exception):
            names={17:'Insufficient Resource',14:'Unlikely Error',5:'Insufficient Authentication'}
            def __init__(self, code): super().__init__(code, 'GATT Protocol Error: '+self.names.get(code,'Unknown code'))
            @property
            def code(self): return self.args[0]
        self.assertTrue(transports.att_insufficient_resources(BleakGATTProtocolError(17)))
        self.assertFalse(transports.att_insufficient_resources(BleakGATTProtocolError(14)))
        self.assertFalse(transports.att_insufficient_resources(BleakGATTProtocolError(5)))
        self.assertTrue(transports.att_insufficient_resources(Exception('GATT Protocol Error: Insufficient Resource')))
        wrapped=RuntimeError('read failed');wrapped.__cause__=BleakGATTProtocolError(17)
        self.assertTrue(transports.att_insufficient_resources(wrapped))
        status=json.dumps(dict(state=2,error=0,busy=False)).encode()
        class FakeClient:
            is_connected=True
            def __init__(self, codes): self.codes=list(codes);self.reads=0;self.writes=[]
            async def write_gatt_char(self, uuid, p, response): self.writes.append(bytes(p))
            async def read_gatt_char(self, uuid):
                self.reads+=1
                if self.codes: raise BleakGATTProtocolError(self.codes.pop(0))
                return bytearray(status)
        transport=BleTransport(lambda _:None,lambda _:None)
        with patch.object(transports.asyncio,'sleep',AsyncMock()):
            transport.client=FakeClient([17,17])
            self.assertEqual((await transport.read_network_json())['state'],2)
            self.assertEqual(transport.client.reads,3)
            transport.client=FakeClient([17]*transports.NETWORK_BUSY_ATTEMPTS)
            with self.assertRaises(BleakGATTProtocolError):
                await transport.read_network_json()
            self.assertEqual(transport.client.reads,transports.NETWORK_BUSY_ATTEMPTS)
            transport.client=FakeClient([14])
            with self.assertRaises(BleakGATTProtocolError):
                await transport.read_network_json()
            self.assertEqual(transport.client.reads,1)

if __name__ == '__main__':
    unittest.main()
