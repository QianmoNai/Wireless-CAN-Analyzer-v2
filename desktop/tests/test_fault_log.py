"""Background errors are logged, reported to the window and recovered from."""
from pathlib import Path
import asyncio
import logging
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import engine, fault_log
from can_scope.engine import Channel

RESTARTED = '后台任务出错，已自动恢复；详情已写入日志'
GAVE_UP = '后台任务反复出错，已停止自动恢复；请删除设备后重新添加。详情已写入日志'


class LogFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='can-scope-fault-log-')
        self.before = list(fault_log.LOG.handlers)

    def tearDown(self):
        for handler in fault_log.LOG.handlers[:]:
            if handler not in self.before:
                fault_log.LOG.removeHandler(handler)
                handler.close()
        self.temp.cleanup()

    def test_errors_go_to_a_rotating_file_in_the_app_folder(self):
        path = fault_log.setup(self.temp.name)
        self.assertEqual(path, Path(self.temp.name) / 'logs' / 'can-scope.log')
        # Calling it again must not add a second handler (duplicate lines).
        self.assertEqual(fault_log.setup(self.temp.name), path)
        handlers = [h for h in fault_log.LOG.handlers if h not in self.before]
        self.assertEqual(len(handlers), 1)
        self.assertIsInstance(handlers[0], logging.handlers.RotatingFileHandler)
        self.assertGreater(handlers[0].backupCount, 0)
        try:
            raise RuntimeError('boom in test')
        except RuntimeError:
            fault_log.LOG.exception('worker failed')
        handlers[0].flush()
        text = path.read_text(encoding='utf-8')
        self.assertIn('worker failed', text)
        self.assertIn('RuntimeError: boom in test', text)

    def test_unwritable_folder_is_not_fatal(self):
        blocker = Path(self.temp.name) / 'file'
        blocker.write_text('x')
        self.assertIsNone(fault_log.setup(blocker))


class HookTests(unittest.TestCase):
    def setUp(self):
        self.records = []
        handler = logging.Handler()
        handler.emit = self.records.append
        self.handler = handler
        fault_log.LOG.addHandler(handler)
        self.level = fault_log.LOG.level
        fault_log.LOG.setLevel(logging.INFO)

    def tearDown(self):
        fault_log.LOG.removeHandler(self.handler)
        fault_log.LOG.setLevel(self.level)

    def test_thread_exception_is_logged_and_reported(self):
        notices = []
        previous = sys.excepthook, threading.excepthook
        stderr, sys.stderr = sys.stderr, None   # windowed build: no console
        restore = fault_log.install_hooks(lambda: notices.append(1))
        try:
            worker = threading.Thread(target=lambda: 1 / 0, name='test worker')
            worker.start()
            worker.join()
            try:
                raise ValueError('slot failed')
            except ValueError:
                sys.excepthook(*sys.exc_info())
        finally:
            restore()
            sys.stderr = stderr
        self.assertEqual((sys.excepthook, threading.excepthook), previous)
        self.assertEqual(len(notices), 2)
        self.assertEqual([r.exc_info[0] for r in self.records], [ZeroDivisionError, ValueError])
        self.assertIn('test worker', self.records[0].getMessage())

    def test_loop_handler_logs_and_reports(self):
        notices = []
        loop = asyncio.new_event_loop()
        try:
            loop.set_exception_handler(fault_log.loop_handler(lambda: notices.append(1)))
            async def fail():
                raise OSError('callback failed')
            async def main():
                task = asyncio.create_task(fail(), name='orphan')
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                loop.call_exception_handler(dict(message='Task exception was never retrieved', exception=task.exception(), task=task))
            loop.run_until_complete(main())
        finally:
            loop.close()
        self.assertEqual(notices, [1])
        self.assertIs(self.records[0].exc_info[0], OSError)
        self.assertIn('orphan', self.records[0].getMessage())


class WorkerRestartTests(unittest.TestCase):
    def run_channel(self, failures):
        """Start a channel whose flush worker fails ``failures`` times, then runs normally."""
        events = []
        calls = []

        async def scenario():
            channel = Channel(lambda kind, data: events.append((kind, data)))
            real_flush_once = channel.flush_once

            def flaky_flush_once():
                calls.append(1)
                if len(calls) <= failures:
                    raise RuntimeError(f'flush failure {len(calls)}')
                real_flush_once()
            channel.flush_once = flaky_flush_once
            channel.start()
            # A worker that recovers is called again after its last failure;
            # one that is given up stops after WORKER_RESTARTS + 1 calls.
            target = failures + 2 if failures <= engine.WORKER_RESTARTS else engine.WORKER_RESTARTS + 1
            for _ in range(200):
                await asyncio.sleep(.03)
                if len(calls) >= target:
                    break
            await asyncio.sleep(.2)
            names = sorted(task.get_name() for task in channel.tasks if not task.done())
            await channel.close()
            self.assertTrue(all(task.done() for task in channel.tasks))
            return names

        names = asyncio.run(scenario())
        errors = [data['message'] for kind, data in events if kind == 'error']
        return names, errors, calls

    def test_failed_worker_is_restarted_and_reported(self):
        names, errors, calls = self.run_channel(failures=2)
        self.assertEqual(errors, [RESTARTED, RESTARTED])
        self.assertIn('channel flush', names)
        self.assertGreater(len(calls), 2)

    def test_worker_that_keeps_failing_is_given_up(self):
        names, errors, calls = self.run_channel(failures=99)
        self.assertEqual(errors, [RESTARTED] * engine.WORKER_RESTARTS + [GAVE_UP])
        self.assertNotIn('channel flush', names)
        self.assertEqual(len(calls), engine.WORKER_RESTARTS + 1)
        # The other workers keep running.
        self.assertIn('channel owner', names)

    def test_closing_cancels_without_reports(self):
        events = []

        async def scenario():
            channel = Channel(lambda kind, data: events.append((kind, data)))
            channel.start()
            await asyncio.sleep(.05)
            await channel.close()
        asyncio.run(scenario())
        self.assertNotIn('error', [kind for kind, _ in events])


class OwnerGivenUpTests(unittest.TestCase):
    def test_queued_and_later_upgrades_are_released(self):
        events = []

        async def scenario():
            channel = Channel(lambda kind, data: events.append((kind, data)))

            async def broken_owner():
                await asyncio.sleep(0)
                raise RuntimeError('owner failed')
            channel.owner = broken_owner
            # Queued before the worker gives up: an upgrade that never started.
            channel.submit('usbFlash', ['firmware.bin', 7])
            self.assertTrue(channel.ota_queued)
            channel.start()
            for _ in range(100):
                await asyncio.sleep(.02)
                if channel.owner_stopped:
                    break
            self.assertTrue(channel.owner_stopped)
            self.assertFalse(channel.ota_queued)
            self.assertTrue(channel.commands.empty())
            # Submitted after the worker stopped: refused at once, nothing stays queued.
            channel.submit('firmwareUpdate', ['firmware.bin', 8])
            self.assertFalse(channel.ota_queued)
            self.assertTrue(channel.commands.empty())
            channel.submit('networkState', [])
            channel.submit('subscribe', [])
            channel.submit('subscribe', [])
            await channel.close()

        asyncio.run(scenario())
        results = [data for kind, data in events if kind == 'otaResult']
        self.assertEqual([r['operation'] for r in results], [7, 8])
        self.assertTrue(all('后台任务已停止，升级未开始' in r['message'] for r in results))
        errors = [data['message'] for kind, data in events if kind == 'error']
        self.assertIn(GAVE_UP, errors)
        # Repeated refusals are reported once, not once per command.
        self.assertEqual(errors.count('后台任务已停止，请删除设备后重新添加'), 1)


class DeliveryFailureTests(unittest.TestCase):
    def test_failed_send_releases_its_lane_only(self):
        sent = []
        calls = []

        def emit(kind, data):
            calls.append(kind)
            if len(calls) == 2:   # the first data batch never reaches the page
                raise RuntimeError('signal failed')
            sent.append(data['delivery'])

        channel = Channel(emit)
        channel.deliver_batch('control', [])          # still waiting for its receipt
        with self.assertRaises(RuntimeError):
            channel.deliver_batch('data', [{'hex': '00'}])
        self.assertFalse(channel.ui_pending)
        self.assertTrue(channel.control_pending)
        self.assertEqual(list(channel.deliveries.values()), ['control'])
        # The next data batch goes out instead of waiting forever.
        channel.deliver_batch('data', [{'hex': '01'}])
        self.assertTrue(channel.ui_pending)
        self.assertEqual(sorted(channel.deliveries.values()), ['control', 'data'])
        self.assertEqual(len(sent), 2)


if __name__ == '__main__':
    unittest.main()
