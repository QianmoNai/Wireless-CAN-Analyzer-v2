"""Offline Runtime checks for removing and recreating a desktop channel."""
from pathlib import Path
from types import SimpleNamespace
import asyncio
import json
import sys
import tempfile
import time
import unittest

from PySide6.QtCore import QCoreApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.app import Runtime
from can_scope.engine import Channel


class ChannelLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='can-scope-channel-lifecycle-')
        self.folder = Path(self.temp.name)
        self.events = []
        self.runtime = Runtime(self.folder)
        self.runtime.removed.connect(lambda slot, error, retired: self.events.append((slot, error, retired)))

    def tearDown(self):
        self.runtime.stop()
        self.temp.cleanup()

    def wait_for(self, predicate, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.qt.processEvents()
            if predicate():
                return
            time.sleep(.01)
        self.fail('timed out waiting for channel lifecycle event')

    def test_middle_channel_can_be_removed_and_recreated_without_losing_cache(self):
        saved = {'mode': 'wifi', 'name': '中间通道', 'address': 'wifi:192.0.2.2', 'ip': '192.0.2.2'}
        (self.folder / 'connection-2.json').write_text(json.dumps(saved), encoding='utf-8')
        for slot in (1, 2, 3):
            self.runtime.add(slot)
        self.runtime.call(2, 'networkState', [])
        self.runtime.remove(2)
        self.wait_for(lambda: self.events)
        self.assertEqual(self.events, [(2, '', True)])
        self.assertEqual(set(self.runtime.channels), {1, 3})
        self.assertEqual(json.loads((self.folder / 'connection-2.json').read_text()), saved)

        # The freed slot is reusable, and it must load its own cache rather
        # than inheriting the neighboring slot's connection.
        self.runtime.add(2)
        self.assertEqual(set(self.runtime.channels), {1, 2, 3})
        channel = self.runtime.channels[2]
        self.assertEqual(channel.name, '中间通道')
        self.assertEqual(channel.address, 'wifi:192.0.2.2')

    def test_disconnect_all_skips_ota_on_runtime_thread(self):
        from unittest.mock import Mock
        import threading
        for slot in (1,2):self.runtime.add(slot)
        done=threading.Event();calls=[]
        def setup():
            for slot,channel in self.runtime.channels.items():
                channel.enqueue=lambda name,args,slot=slot:calls.append((slot,name)) or True
            self.runtime.channels[1].updating_firmware=True
        self.runtime.loop.call_soon_threadsafe(setup)
        self.runtime.disconnect_all()
        self.runtime.loop.call_soon_threadsafe(done.set)
        self.assertTrue(done.wait(1))
        self.assertEqual(calls,[(2,'disconnect')])
        self.runtime.channels[1].updating_firmware=False

    def test_remove_signal_reports_firmware_update_guard(self):
        self.runtime.add(1)
        channel = self.runtime.channels[1]
        channel.updating_firmware = True
        self.runtime.remove(1)
        self.wait_for(lambda: self.events)
        self.assertEqual(self.events, [(1, '请等待固件升级完成后再删除设备', False)])
        self.assertIn(1, self.runtime.channels)

    def test_queued_update_blocks_retirement_then_slot_is_reusable(self):
        import threading
        self.runtime.add(1)
        channel = self.runtime.channels[1]
        done = threading.Event()
        async def block(name, args):
            await asyncio.Future()
        def queue():
            channel.handle = block
            channel.submit('networkInfo', [])
            channel.submit('firmwareUpdate', [b'unused', 7])
            done.set()
        self.runtime.loop.call_soon_threadsafe(queue)
        self.assertTrue(done.wait(1))
        self.runtime.remove(1)
        self.wait_for(lambda: self.events)
        self.assertFalse(self.events[-1][2])
        self.assertIs(self.runtime.channels[1], channel)
        self.runtime.call(1, 'disconnect', [])
        self.runtime.remove(1)
        self.wait_for(lambda: len(self.events) == 2)
        self.assertEqual(self.events[-1], (1, '', True))
        self.runtime.add(1)
        self.assertIsNot(self.runtime.channels[1], channel)

    def test_close_failure_reports_retired_instance(self):
        from unittest.mock import AsyncMock
        self.runtime.add(1)
        channel = self.runtime.channels[1]
        original = channel.close
        async def fail():
            await original()
            raise OSError('close failed')
        channel.close = fail
        self.runtime.remove(1)
        self.wait_for(lambda: self.events)
        self.assertTrue(self.events[-1][2])
        self.assertIsNot(self.runtime.channels[1], channel)


class TransportCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_remove_during_repeated_disconnect_finishes_transport_close(self):
        started, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def close_transport():
            started.set()
            await release.wait()
            closed.set()

        channel = Channel(lambda *_: None)
        channel.transport = SimpleNamespace(close=close_transport)
        channel.start()
        channel.submit('disconnect', [])
        await asyncio.wait_for(started.wait(), 1)
        channel.submit('disconnect', [])
        await asyncio.sleep(0)  # Deliver the first cancellation to the disconnect.
        removing = asyncio.create_task(channel.close())
        await asyncio.sleep(0)  # Removal cancels the same pending disconnect again.
        release.set()
        await asyncio.wait_for(removing, 1)
        self.assertTrue(closed.is_set())


if __name__ == '__main__':
    unittest.main()
