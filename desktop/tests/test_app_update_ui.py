import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QMainWindow  # noqa: E402
from can_scope import app_update, app_update_ui  # noqa: E402
from test_app_update import GOOD_TAR, make_tar  # noqa: E402


class FakeWindow(QMainWindow):
    def __init__(self, accept=True):
        super().__init__()
        self.closing = False
        self.folder = tempfile.mkdtemp()
        self.accept = accept
        self.confirmations = []

    def confirm_action(self, title, text, label, destructive=False):
        self.confirmations.append((text, destructive))
        return self.accept


class UpdaterFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, updater):
        deadline = time.time() + 10
        while updater.busy and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()
        self.assertFalse(updater.busy)

    def test_check_error_offers_release_page(self):
        window = FakeWindow()
        updater = app_update_ui.AppUpdater(window)
        updater.platform = 'Linux'
        with mock.patch.object(app_update, 'fetch_latest', side_effect=app_update.UpdateError('GitHub 上还没有发布正式版本。')), \
                mock.patch.object(updater, 'offer_release_page') as offer:
            updater.check()
            self.wait(updater)
        offer.assert_called_once_with('GitHub 上还没有发布正式版本。')

    def test_check_up_to_date(self):
        window = FakeWindow()
        updater = app_update_ui.AppUpdater(window)
        updater.platform = 'Linux'
        update = {'newer': False, 'tag': 'v2.0.5', 'version': '2.0.5'}
        with mock.patch.object(app_update, 'fetch_latest', return_value={}), \
                mock.patch.object(app_update, 'find_update', return_value=update), \
                mock.patch.object(app_update_ui.QMessageBox, 'information') as info:
            updater.check()
            self.wait(updater)
        self.assertIn('已是最新', info.call_args[0][2])

    def test_source_run_check_offers_page_only(self):
        window = FakeWindow()
        updater = app_update_ui.AppUpdater(window)
        update = {'newer': True, 'version': '9.0.0', 'page': 'https://github.com/x', 'size': 1, 'name': 'n', 'notes': ''}
        with mock.patch.object(app_update_ui.QMessageBox, 'exec') as shown, \
                mock.patch.object(updater, 'start_download') as download:
            updater.checked(update)
        shown.assert_called_once()
        download.assert_not_called()

    def test_reports_failed_update_once(self):
        window = FakeWindow()
        (Path(window.folder)/app_update.RESULT_FILE).write_text('busy')
        updater = app_update_ui.AppUpdater(window)
        with mock.patch.object(app_update_ui.QMessageBox, 'warning') as warning:
            self.app.processEvents()
            updater.report_last_result()
        self.assertIn('被占用', warning.call_args[0][2])
        self.assertFalse((Path(window.folder)/app_update.RESULT_FILE).exists())

    def test_source_run_does_not_install(self):
        window = FakeWindow()
        updater = app_update_ui.AppUpdater(window)
        updater.platform = 'Linux'
        with mock.patch.object(app_update_ui.QMessageBox, 'information') as info:
            updater.confirm_install(Path('/tmp/x.tar.gz'), '2.0.6')
        self.assertIn('源码运行', info.call_args[0][2])
        self.assertEqual(window.confirmations, [])

    def test_packaged_install_extracts_and_restarts(self):
        with tempfile.TemporaryDirectory() as root:
            install = Path(root)/'CAN-Scope'
            install.mkdir()
            package = Path(root)/'CAN-Scope-Desktop-1.0.0-Linux-x64.tar.gz'
            make_tar(package, GOOD_TAR)
            window = FakeWindow()
            updater = app_update_ui.AppUpdater(window)
            updater.platform = 'Linux'
            with mock.patch.object(app_update, 'installed_folder', return_value=install), \
                    mock.patch.object(app_update, 'helper_command', return_value=['helper']) as helper, \
                    mock.patch.object(app_update, 'start_helper') as start, \
                    mock.patch.object(window, 'close') as close, \
                    mock.patch.object(app_update_ui.QApplication, 'instance'):
                updater.confirm_install(package, '1.0.0')
                self.wait(updater)
            self.assertTrue(window.confirmations[0][1], 'downgrade is flagged')
            staged = helper.call_args[0][2]
            self.assertTrue((staged/'CAN-Scope').is_file())
            start.assert_called_once_with(['helper'], install.parent)
            self.assertEqual(helper.call_args[0][3], Path(window.folder)/app_update.RESULT_FILE)
            close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
