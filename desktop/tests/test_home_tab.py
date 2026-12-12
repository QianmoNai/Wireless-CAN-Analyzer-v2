"""Home tab bookkeeping: 「连接」 progress and reported device names."""
from pathlib import Path
from types import MethodType, SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import app
from can_scope.engine import Channel


class HomeReconnectTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.scripts, self.timers = [], [], []
        w = SimpleNamespace(closing=False, home_ready=True, views={1: object(), 2: object()},
                            channel_states={}, removing_slot=None, home_reconnect={},
                            home_reconnect_notice='', home_reconnect_refine=set(), home_dirty=False,
                            ready=set(), RECONNECT_TIMEOUT_MS=45000)
        w.runtime = SimpleNamespace(call=lambda slot, name, args: self.calls.append((slot, name)))
        w.home_view = SimpleNamespace(page=lambda: SimpleNamespace(runJavaScript=self.scripts.append))
        for name in ('connect_all_channels', 'home_reconnect_busy', 'reconnect_timeout',
                     'home_reconnect_event', 'publish_reconnect', 'deliver'):
            setattr(w, name, MethodType(getattr(app.Window, name), w))
        self.window = w
        patcher = patch.object(app.QTimer, 'singleShot', side_effect=lambda delay, fn: self.timers.append(fn))
        patcher.start()
        self.addCleanup(patcher.stop)

    def status(self):
        script = self.scripts[-1]
        return json.loads(script[script.index('(')+1:script.rindex(')')])

    def event(self, slot, kind, **value):
        if kind == 'state':
            self.window.channel_states[slot] = value
        self.window.deliver(slot, kind, json.dumps(value))

    def test_missing_address_partial_failure_and_success(self):
        w = self.window
        w.connect_all_channels()
        self.assertEqual(self.calls, [(1, 'reconnect'), (2, 'reconnect')])
        self.assertTrue(self.status()['busy'])
        # Device 1 has no saved address: the engine only reports an error.
        self.event(1, 'error', message='尚未保存连接地址，请先扫描')
        self.assertTrue(self.status()['busy'])
        self.assertEqual(self.status()['message'], '正在连接设备 2 上次成功连接的分析仪…')
        self.event(2, 'state', value='idle', message='准备连接')
        self.event(2, 'state', value='connecting', message='正在连接设备…')
        self.event(2, 'state', value='ready', message='已连接')
        status = self.status()
        self.assertFalse(status['busy'])
        self.assertEqual(status['message'], '设备 1 连接失败：尚未保存连接地址，请先扫描；设备 2 已连接')
        # A later drop clears the finished round instead of keeping it stale.
        self.event(2, 'state', value='idle', message='已断开连接')
        self.assertEqual(self.status(), dict(busy=False, message=''))

    def test_failed_connect_uses_the_error_text_and_timeout(self):
        w = self.window
        w.connect_all_channels()
        self.event(1, 'state', value='connecting', message='正在连接设备…')
        self.event(1, 'state', value='idle', message='连接未完成')
        self.event(1, 'error', message='USB 设备未响应')
        self.assertTrue(self.status()['busy'])
        self.timers[-1]()
        self.assertEqual(self.status(), dict(busy=False, message='设备 1 连接失败：USB 设备未响应；设备 2 连接超时'))

    def test_all_connected_notice_clears_on_next_state(self):
        w = self.window
        w.channel_states = {1: dict(value='ready'), 2: dict(value='connecting')}
        w.connect_all_channels()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.status(), dict(busy=False, message='所有设备均已连接或正在连接'))
        self.event(1, 'state', value='idle', message='已断开连接')
        self.assertEqual(self.status(), dict(busy=False, message=''))

    def test_reported_name_updates_only_that_channel(self):
        w = self.window
        w.channel_states = {1: dict(value='ready', name='ESP32-CAN'), 2: dict(value='ready', name='ESP32-CAN')}
        w.deliver(1, 'deviceName', json.dumps(dict(name='Scope-A')))
        w.deliver(2, 'deviceName', json.dumps(dict(name='Scope-B')))
        self.assertEqual((w.channel_states[1]['name'], w.channel_states[2]['name']), ('Scope-A', 'Scope-B'))
        self.assertTrue(w.home_dirty)


class ReportedNameTests(unittest.TestCase):
    def test_name_report_renames_and_persists(self):
        events, saved = [], []
        c = Channel(lambda *x: events.append(x), {}, saved.append)
        name = 'Scope-A'.encode()
        c.receive(bytes([1, 7, 0, len(name)]) + name.ljust(16, b'\0'))
        self.assertEqual(c.name, 'Scope-A')
        self.assertEqual(saved[-1]['name'], 'Scope-A')
        self.assertIn(('deviceName', dict(name='Scope-A')), events)
        count = len(events)
        c.receive(bytes([1, 7, 0, len(name)]) + name.ljust(16, b'\0'))
        self.assertEqual(len(events), count)
        # A rejected rename (result 2) never renames the channel.
        c.receive(bytes([1, 7, 2, 3]) + b'Bad'.ljust(16, b'\0'))
        self.assertEqual(c.name, 'Scope-A')


if __name__ == '__main__':
    unittest.main()
