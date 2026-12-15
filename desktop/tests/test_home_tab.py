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


def name_packet(name, result=0):
    data = name.encode()
    return bytes([1, 7, result, len(data)]) + data.ljust(16, b'\0')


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

    def test_drop_during_round_keeps_other_progress(self):
        self.window.connect_all_channels()
        self.event(1, 'state', value='connecting', message='正在连接设备…')
        self.event(1, 'state', value='ready', message='已连接')
        self.event(2, 'state', value='connecting', message='正在连接设备…')
        # Device 1 drops while device 2 is still connecting.
        self.event(1, 'state', value='idle', message='已断开连接')
        status = self.status()
        self.assertTrue(status['busy'])
        self.assertEqual(status['message'], '正在连接设备 2 上次成功连接的分析仪…')
        self.event(2, 'state', value='ready', message='已连接')
        self.assertEqual(self.status(), dict(busy=False, message='设备 1 连接后又断开；设备 2 已连接'))

    def test_drop_during_round_then_timeout(self):
        self.window.connect_all_channels()
        self.event(1, 'state', value='connecting', message='正在连接设备…')
        self.event(1, 'state', value='ready', message='已连接')
        self.event(1, 'state', value='idle', message='已断开连接')
        self.assertTrue(self.status()['busy'])
        self.timers[-1]()
        self.assertEqual(self.status(), dict(busy=False, message='设备 1 连接后又断开；设备 2 连接超时'))


class ConnectNameTests(unittest.IsolatedAsyncioTestCase):
    async def connect(self, channel, address, report=None):
        class Link:
            def __init__(self, received, lost):
                self.received = received
            async def connect(self, *_):
                if report:
                    self.received(name_packet(report))
            async def close(self):
                pass
        with patch('can_scope.engine.BleTransport', Link):
            await channel.handle('connect', [address])

    async def test_cached_name_follows_the_analyzer(self):
        events, saved = [], []
        c = Channel(lambda *x: events.append(x), {}, saved.append)
        await self.connect(c, 'AA', 'Scope-A')
        self.assertEqual(c.name, 'Scope-A')
        self.assertEqual(saved[-1]['name'], 'Scope-A')
        await c.disconnect()
        # Same analyzer again, no report yet: keep its name.
        await self.connect(c, 'AA')
        self.assertEqual(c.name, 'Scope-A')
        await c.disconnect()
        # Another analyzer without a report: never show or persist Scope-A.
        await self.connect(c, 'BB')
        self.assertEqual(c.name, 'ESP32-CAN')
        self.assertEqual(saved[-1]['name'], 'ESP32-CAN')
        self.assertEqual(events[-1][0], 'networkMode')
        self.assertEqual([v['name'] for k, v in events if k == 'state' and v['value'] == 'ready'][-1], 'ESP32-CAN')
        c.receive(name_packet('Scope-B'))
        self.assertEqual((c.name, saved[-1]['name']), ('Scope-B', 'Scope-B'))
        await c.disconnect()
        # A report that arrives before ready on another analyzer is kept.
        await self.connect(c, 'CC', 'Scope-C')
        self.assertEqual((c.name, saved[-1]['name']), ('Scope-C', 'Scope-C'))
        await c.close()


class ReportedNameTests(unittest.TestCase):
    def test_name_report_renames_and_persists(self):
        events, saved = [], []
        c = Channel(lambda *x: events.append(x), {}, saved.append)
        name = 'Scope-A'.encode()
        c.ready = True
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



class HomeAppSettingsTests(unittest.TestCase):
    """首页「应用设置」：没有设备页也能改语言、外观和开发者模式。"""

    def setUp(self):
        self.done, self.status, self.scripts = [], [], []
        w = SimpleNamespace(closing=False, home_ready=True, developer_mode=False, views={}, ready=set(),
                            DEVELOPER_WARNING=app.Window.DEVELOPER_WARNING)
        for name in ('set_theme', 'set_theme_accent', 'set_theme_appearance', 'set_language'):
            setattr(w, name, lambda *args, _name=name: self.done.append((_name, *args)))
        w.home_settings = lambda: self.done.append(('home_settings',))
        self.bridge = SimpleNamespace(window=w, METHODS=app.HomeBridge.METHODS)
        w.home_view = SimpleNamespace(bridge=self.bridge, page=lambda: SimpleNamespace(runJavaScript=self.scripts.append))
        self.window = w
        patcher = patch.object(app, 'show_status', side_effect=lambda window, text, *rest: self.status.append(text))
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, name, *args):
        app.HomeBridge.call(self.bridge, name, json.dumps(list(args)))

    def test_settings_are_home_methods(self):
        for name in app.APP_SETTINGS:
            self.assertIn(name, app.HomeBridge.METHODS)

    def test_valid_settings_apply_and_refresh_home(self):
        self.call('setTheme', 'dark')
        self.call('setThemeAccent', '#007AFF')
        self.call('setThemeAppearance', json.dumps({'radius': 'round'}))
        self.call('setLanguage', 'en')
        self.assertEqual(self.done, [('set_theme', 'dark'), ('home_settings',), ('set_theme_accent', '#007AFF'), ('home_settings',),
                                     ('set_theme_appearance', {'radius': 'round'}), ('home_settings',),
                                     ('set_language', 'en'), ('home_settings',)])
        self.assertEqual(self.status, [])

    def test_invalid_values_are_refused_and_home_shows_saved_values(self):
        self.call('setTheme', 'blue')
        self.call('setThemeAccent', 'red')
        self.call('setLanguage', 'fr')
        self.call('setDeveloperMode', 'yes')
        self.assertEqual(self.done, [('home_settings',)] * 4)
        self.assertEqual(self.status, ['主题模式无效', '主题色无效', '界面语言无效', '开发者模式参数无效'])

    def test_developer_mode_from_home_asks_first_and_updates_home(self):
        w = self.window
        w.runtime = SimpleNamespace(call=lambda *args: None)
        w.deliver = lambda *args: None
        answers = [False, True]
        w.confirm_action = lambda *args, **kwargs: answers.pop(0)
        w.set_developer_mode = MethodType(app.Window.set_developer_mode, w)
        self.call('setDeveloperMode', True)
        self.assertFalse(w.developer_mode)
        self.assertEqual(self.scripts[-1], 'window.homeDeveloperMode&&homeDeveloperMode(false)')
        self.call('setDeveloperMode', True)
        self.assertTrue(w.developer_mode)
        self.assertEqual(self.scripts[-1], 'window.homeDeveloperMode&&homeDeveloperMode(true)')
        self.assertEqual(self.done[-1], ('home_settings',))


if __name__ == '__main__':
    unittest.main()
