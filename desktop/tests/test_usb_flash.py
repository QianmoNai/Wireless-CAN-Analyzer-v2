"""Wired USB flashing: partition planning, esptool calls and engine flow."""
import asyncio
import hashlib
import json
import struct
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import usb_flash
from can_scope.engine import Channel


def test_image():
    data = bytearray(12304)
    data[0] = 0xe9
    data[12] = 23
    data[23] = 1
    struct.pack_into('<I', data, 32, 0xabcd5432)
    data[80:96] = b'can_scope_v2mini'
    data[176:208] = hashlib.sha256(b'new build').digest()
    return bytes(data) + hashlib.sha256(data).digest()


def entry(label, kind, subtype, offset, size, flags=0):
    return (b'\xaa\x50' + struct.pack('<BBII', kind, subtype, offset, size)
            + label.encode().ljust(16, b'\0') + struct.pack('<I', flags))


def table(*entries, md5=True):
    body = b''.join(entries)
    data = body + (b'\xeb\xeb' + b'\xff' * 14 + hashlib.md5(body).digest() if md5 else b'')
    return data.ljust(usb_flash.PARTITION_TABLE_SIZE, b'\xff')


C5_OTA = table(entry('nvs', 1, 2, 0x9000, 0x6000), entry('phy_init', 1, 1, 0xf000, 0x1000),
               entry('ota_0', 0, 0x10, 0x10000, 0x1f0000), entry('ota_1', 0, 0x11, 0x200000, 0x1f0000),
               entry('otadata', 1, 0, 0x3f0000, 0x2000))
FACTORY = table(entry('nvs', 1, 2, 0x9000, 0x6000), entry('factory', 0, 0, 0x10000, 0x200000))


class PlanTests(unittest.TestCase):
    def test_ota_layout_writes_ota0_and_clears_otadata(self):
        self.assertEqual(usb_flash.plan(C5_OTA, 0x100000),
                         dict(label='ota_0', offset=0x10000, size=0x1f0000, otadata=(0x3f0000, 0x2000)))

    def test_legacy_factory_layout(self):
        self.assertEqual(usb_flash.plan(FACTORY, 0x100000),
                         dict(label='factory', offset=0x10000, size=0x200000, otadata=None))

    def test_rejects_unsafe_tables(self):
        app = entry('ota_0', 0, 0x10, 0x10000, 0x1f0000)
        corrupt = bytearray(C5_OTA)
        corrupt[40] ^= 1  # change an entry without updating the MD5
        cases = {
            'blank': (b'\xff' * usb_flash.PARTITION_TABLE_SIZE, 1),
            'no app': (table(entry('nvs', 1, 2, 0x9000, 0x6000)), 1),
            'too large': (C5_OTA, 0x1f0001),
            'encrypted': (table(entry('ota_0', 0, 0x10, 0x10000, 0x1f0000, flags=1)), 1),
            'before table end': (table(entry('ota_0', 0, 0x10, 0x8000, 0x1f0000)), 1),
            'app 4k only': (table(entry('ota_0', 0, 0x10, 0x11000, 0x1f0000)), 1),
            'app size unaligned': (table(entry('ota_0', 0, 0x10, 0x10000, 0x1f0800)), 1),
            'otadata unaligned': (table(app, entry('otadata', 1, 0, 0x3f0800, 0x2000)), 1),
            'otadata in bootloader': (table(app, entry('otadata', 1, 0, 0x2000, 0x2000)), 1),
            'otadata over app': (table(app, entry('otadata', 1, 0, 0x10000, 0x2000)), 1),
            'otadata wrong size': (table(app, entry('otadata', 1, 0, 0x3f0000, 0x1000)), 1),
            'two otadata': (table(app, entry('otadata', 1, 0, 0x3f0000, 0x2000),
                                  entry('otadata2', 1, 0, 0x3f2000, 0x2000)), 1),
            'overlapping apps': (table(app, entry('ota_1', 0, 0x11, 0x100000, 0x1f0000)), 1),
            'past flash limit': (table(entry('ota_0', 0, 0x10, 0xff0000, 0x20000)), 1),
            'no md5 entry': (table(app, md5=False), 1),
            'duplicate ota_0': (table(app, entry('ota_0b', 0, 0x10, 0x200000, 0x1f0000)), 1),
            'bad md5': (bytes(corrupt), 1),
        }
        for name, (data, size) in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                usb_flash.plan(data, size)


class FakeEsp:
    CHIP_NAME = 'ESP32-C5'

    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append(('close',))


def fake_cmds(calls, chip='ESP32-C5', partition=C5_OTA, write_error=None):
    esp = FakeEsp(calls)
    esp.CHIP_NAME = chip
    cmds = Mock()
    def detect(port, baud, mode):
        calls.append(('detect', port, mode))
        return esp
    def write(e, addr_data, *modes):
        from esptool.logger import log
        calls.append(('write', addr_data[0][0], len(addr_data[0][1]), modes))
        with log.progress(total=10) as task:
            task.update(advance=5)
            task.update(advance=5)
        if write_error:
            raise write_error
    cmds.detect_chip.side_effect = detect
    cmds.run_stub.side_effect = lambda e: e
    cmds.attach_flash.side_effect = lambda e: calls.append(('attach',))
    cmds.read_flash.side_effect = lambda e, a, s, **k: (calls.append(('read', a, s)), partition)[1]
    cmds.write_flash.side_effect = write
    cmds.erase_region.side_effect = lambda e, a, s: calls.append(('erase', a, s))
    cmds.reset_chip.side_effect = lambda e, m: calls.append(('reset', m))
    return cmds


@contextmanager
def patched(cmds):
    import esptool
    with patch.object(esptool, 'cmds', cmds, create=True), patch.dict(sys.modules, {'esptool.cmds': cmds}):
        yield


class FlashTests(unittest.TestCase):
    def test_flash_sequence_and_logger_restored(self):
        from esp_pylib.logger import EspLog
        previous = EspLog.instance
        calls, messages = [], []
        image = test_image()
        with patched(fake_cmds(calls)):
            message = usb_flash.flash('/dev/ttyACM0', image, messages.append)
        self.assertIn('MD5', message)
        self.assertEqual(calls, [('detect', '/dev/ttyACM0', 'default-reset'), ('attach',),
                                 ('read', 0x8000, 0xc00), ('write', 0x10000, len(image), ('keep', 'keep', 'keep')),
                                 ('erase', 0x3f0000, 0x2000), ('reset', 'hard-reset'), ('close',)])
        self.assertIn('正在写入 ota_0 100%', messages)
        self.assertIs(EspLog.instance, previous)

    def test_wrong_chip_never_writes(self):
        calls = []
        state = usb_flash.UsbFlashState()
        with patched(fake_cmds(calls, chip='ESP32-S3')), self.assertRaises(ValueError):
            usb_flash.flash('/dev/ttyACM0', test_image(), lambda m: None, state)
        self.assertFalse([c for c in calls if c[0] in ('write', 'erase')])
        state.failed(ValueError('x'))
        self.assertEqual(state.outcome, 'rejected')
        self.assertIn('未写入', state.message)

    def test_failed_write_reports_unknown_state(self):
        calls = []
        state = usb_flash.UsbFlashState()
        with patched(fake_cmds(calls, write_error=OSError('unplugged'))), self.assertRaises(OSError):
            usb_flash.flash('/dev/ttyACM0', test_image(), lambda m: None, state)
        self.assertFalse([c for c in calls if c[0] == 'erase'])
        state.failed(OSError('unplugged'))
        self.assertEqual(state.outcome, 'unknown_after_commit')
        self.assertFalse(state.payload()['ok'])
        self.assertEqual(state.payload()['route'], 'usb')

    def test_invalid_image_rejected_before_port_open(self):
        calls = []
        with patched(fake_cmds(calls)), self.assertRaises(ValueError):
            usb_flash.flash('/dev/ttyACM0', b'\xe9' + bytes(400), lambda m: None)
        self.assertEqual(calls, [])

    def test_packaged_flasher_has_c5_stub(self):
        self.assertTrue(usb_flash.flasher_available())


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def channel(self, mode='usb', saved=None):
        events = []
        channel = Channel(lambda kind, data: events.append((kind, json.loads(json.dumps(data)))), saved)
        channel.mode = mode
        return channel, events

    async def test_requires_usb_connection(self):
        channel, events = await self.channel('wifi')
        channel.ready = True
        with patch('can_scope.usb_flash.install') as install:
            await channel.handle('usbFlash', [test_image(), 7])
        install.assert_not_called()
        result = [d for k, d in events if k == 'otaResult'][0]
        self.assertEqual((result['operation'], result['route'], result['ok']), (7, 'usb', False))
        self.assertFalse(channel.updating_firmware)

    async def test_flashes_after_disconnect_and_reconnects(self):
        channel, events = await self.channel(saved=dict(mode='usb', usb_port='/dev/ttyACM3'))
        channel.ready = True
        transport = Mock()
        transport.port.port = '/dev/ttyACM3'
        async def close():
            pass
        transport.close = close
        channel.transport = transport
        seen = {}
        async def install(port, image, progress, state):
            seen.update(port=port, ready=channel.ready, transport=channel.transport)
            progress('正在写入 ota_0 50%')
            return state.finish('verified', 'ok')
        with patch('can_scope.usb_flash.install', install), patch('asyncio.sleep', return_value=None):
            await channel.handle('usbFlash', [test_image(), 3])
        self.assertEqual(seen, dict(port='/dev/ttyACM3', ready=False, transport=None))
        kinds = [k for k, _ in events]
        self.assertIn('otaProgress', kinds)
        result = [d for k, d in events if k == 'otaResult'][0]
        self.assertTrue(result['ok'])
        self.assertEqual(channel.commands.get_nowait()[0], 'reconnect')

    async def test_recovers_without_application_session_using_saved_identity(self):
        identity = dict(vid=0x303a, pid=0x1001, serial='AA:BB')
        channel, events = await self.channel(saved=dict(mode='usb', usb_port='/dev/ttyACM0', usb_identity=identity))
        seen = {}
        async def install(port, image, progress, state):
            seen['port'] = port
            return state.finish('verified', 'ok')
        async def resolve(value):
            seen['identity'] = value
            return '/dev/ttyACM5'
        with patch('can_scope.usb_flash.install', install), patch('can_scope.engine.resolve_usb', resolve), \
                patch('asyncio.sleep', return_value=None):
            await channel.handle('usbFlash', [test_image(), 4])
        self.assertEqual(seen, dict(identity=identity, port='/dev/ttyACM5'))
        self.assertTrue([d for k, d in events if k == 'otaResult'][0]['ok'])

    async def test_never_connected_usb_channel_is_rejected(self):
        channel, events = await self.channel(saved=dict(mode='usb'))
        with patch('can_scope.usb_flash.install') as install:
            await channel.handle('usbFlash', [test_image(), 5])
        install.assert_not_called()
        self.assertIn('未写入设备', [d for k, d in events if k == 'otaResult'][0]['message'])

    async def test_busy_rejects_second_request_with_usb_route(self):
        channel, events = await self.channel()
        channel.updating_firmware = True
        channel.submit('usbFlash', [test_image(), 9])
        result = [d for k, d in events if k == 'otaResult'][0]
        self.assertEqual((result['operation'], result['route']), (9, 'usb'))
        self.assertIn('未写入设备', result['message'])


class InstallTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_waits_for_running_write(self):
        import threading
        release = threading.Event()
        messages = []
        def slow(port, image, progress, state, cancel):
            state.phase = 'upload'
            release.wait(5)
            return state.finish('verified', 'done')
        state = usb_flash.UsbFlashState()
        with patch.object(usb_flash, 'flash', slow):
            task = asyncio.create_task(usb_flash.install('/dev/x', b'', messages.append, state))
            await asyncio.sleep(.05)
            task.cancel()
            await asyncio.sleep(.05)
            task.cancel()  # repeated cancel still waits and reports once
            await asyncio.sleep(.05)
            self.assertFalse(task.done())
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(state.outcome, 'verified')
        self.assertEqual(messages.count('正在完成已开始的 USB 写入，请勿拔线'), 1)

    async def test_cancel_while_queued_behind_other_channel_never_touches_device(self):
        calls, messages = [], []
        state = usb_flash.UsbFlashState()
        usb_flash._lock.acquire()  # another channel is flashing
        try:
            with patched(fake_cmds(calls)):
                task = asyncio.create_task(usb_flash.install('/dev/x', test_image(), messages.append, state))
                await asyncio.sleep(.15)
                task.cancel()
                await asyncio.sleep(.01)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 2)
        finally:
            usb_flash._lock.release()
        self.assertEqual(calls, [])
        self.assertEqual(state.outcome, 'cancelled_before_commit')
        self.assertIn('未写入', state.message)
        self.assertNotIn('正在完成已开始的 USB 写入，请勿拔线', messages)
        self.assertTrue(usb_flash._lock.acquire(blocking=False))
        usb_flash._lock.release()

    def test_cancel_after_preflight_stops_before_write(self):
        import threading
        calls = []
        cancel = threading.Event()
        cmds = fake_cmds(calls)
        original = cmds.read_flash.side_effect
        def read_then_cancel(*a, **k):
            cancel.set()
            return original(*a, **k)
        cmds.read_flash.side_effect = read_then_cancel
        state = usb_flash.UsbFlashState()
        with patched(cmds), self.assertRaises(usb_flash.CancelledBeforeWrite):
            usb_flash.flash('/dev/x', test_image(), lambda m: None, state, cancel)
        self.assertFalse([c for c in calls if c[0] in ('write', 'erase', 'reset')])
        self.assertIn(('close',), calls)
        self.assertFalse(state.written())


class DropTests(unittest.TestCase):
    def test_only_one_local_bin_is_accepted(self):
        from PySide6.QtCore import QMimeData, QUrl
        from can_scope.app import dropped_firmware
        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / 'can_scope_v2mini.BIN'
            good.write_bytes(b'x')
            other = Path(directory) / 'notes.txt'
            other.write_bytes(b'x')
            def mime(*urls):
                data = QMimeData()
                data.setUrls([QUrl.fromLocalFile(str(u)) if isinstance(u, Path) else QUrl(u) for u in urls])
                return data
            self.assertEqual(dropped_firmware(mime(good)), str(good))
            self.assertIsNone(dropped_firmware(mime(other)))
            self.assertIsNone(dropped_firmware(mime(good, good)))
            self.assertIsNone(dropped_firmware(mime('https://example.com/a.bin')))
            self.assertIsNone(dropped_firmware(mime(Path(directory) / 'missing.bin')))
            self.assertIsNone(dropped_firmware(QMimeData()))


class WindowRoutingTests(unittest.TestCase):
    def window(self, state):
        from types import SimpleNamespace
        calls = []
        window = SimpleNamespace(closing=False, removing_slot=None, ota_requests={}, ota_sequence=0,
                                 views={1: object()}, channel_states={1: state},
                                 channel_modes={1: state.get('transport')},
                                 runtime=SimpleNamespace(call=lambda *a: calls.append(a)))
        window.current_slot = lambda: 1
        window.confirm_action = lambda *a: True
        window.statusBar = lambda: Mock()
        return window, calls

    def test_drop_routes_by_connection(self):
        from can_scope.app import Window
        for transport, expected in (('wifi', 'update_firmware'), ('usb', 'flash_usb'), ('ble', 'flash_usb')):
            window, _ = self.window(dict(transport=transport, value='ready'))
            window.update_firmware, window.flash_usb = Mock(), Mock()
            Window.firmware_dropped(window, '/x.bin')
            getattr(window, expected).assert_called_once_with('/x.bin')

    def test_flash_usb_requires_usb_mode_and_sends_confirmed_bytes(self):
        from can_scope import app
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'can_scope_v2mini.bin'
            path.write_bytes(test_image())
            window, calls = self.window(dict(transport='ble', value='ready'))
            with patch.object(app.QMessageBox, 'information') as info:
                app.Window.flash_usb(window, str(path))
            info.assert_called_once()
            self.assertEqual(calls, [])
            window, calls = self.window(dict(transport='usb', value='ready'))
            app.Window.flash_usb(window, str(path))
            self.assertEqual(calls, [(1, 'usbFlash', [test_image(), 1])])
            self.assertEqual(window.ota_requests, {1: 1})
            window, calls = self.window(dict(transport='usb', value='idle'))
            app.Window.flash_usb(window, str(path))
            self.assertEqual(calls, [(1, 'usbFlash', [test_image(), 1])])

    def test_recovery_after_restart_uses_network_mode_event(self):
        # After a restart the page only receives networkMode, never state.
        from types import SimpleNamespace
        from can_scope import app
        window, calls = self.window({})
        window.channel_states, window.channel_modes, window.ready = {}, {}, set()
        app.Window.deliver(window, 1, 'networkMode', json.dumps(dict(mode='usb', busy=False)))
        self.assertEqual(window.channel_modes, {1: 'usb'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'can_scope_v2mini.bin'
            path.write_bytes(test_image())
            app.Window.flash_usb(window, str(path))
        self.assertEqual(calls, [(1, 'usbFlash', [test_image(), 1])])

    def test_switch_away_from_usb_blocks_flash(self):
        from can_scope import app
        window, calls = self.window(dict(transport='usb', value='idle'))
        window.ready = set()
        app.Window.deliver(window, 1, 'networkMode', json.dumps(dict(mode='ble', busy=False)))
        with patch.object(app.QMessageBox, 'information') as info:
            app.Window.flash_usb(window, '/x.bin')
        info.assert_called_once()
        self.assertEqual(calls, [])


class ModeSwitchTests(unittest.IsolatedAsyncioTestCase):
    async def test_switching_to_usb_reports_new_mode_in_state(self):
        events = []
        channel = Channel(lambda kind, data: events.append((kind, data)), dict(mode='ble'))
        await channel.handle('connectionMode', ['usb'])
        states = [d for k, d in events if k == 'state']
        self.assertEqual(states[-1]['transport'], 'usb')
        self.assertEqual([d['mode'] for k, d in events if k == 'networkMode'], ['usb'])


if __name__ == '__main__':
    unittest.main()
