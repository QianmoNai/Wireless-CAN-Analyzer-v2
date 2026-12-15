"""Qt's own button text follows the interface language without piling up catalogues."""
import gc
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from can_scope import app  # noqa: E402

CATALOGUE = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) / 'qtbase_zh_CN.qm'


def cancel_text():
    return QCoreApplication.translate('QPlatformTheme', 'Cancel')


@unittest.skipUnless(CATALOGUE.exists(), 'Qt Chinese catalogue not installed')
class QtLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def tearDown(self):
        app.apply_qt_language('en')

    def live_translators(self):
        QCoreApplication.sendPostedEvents(None, 0)
        gc.collect()
        return [t for t in self.qapp.findChildren(QTranslator) if not t.isEmpty()]

    def test_buttons_follow_language(self):
        self.assertTrue(app.apply_qt_language('zh'))
        self.assertEqual(cancel_text(), '取消')
        self.assertTrue(app.apply_qt_language('en'))
        self.assertEqual(cancel_text(), 'Cancel')

    def test_repeated_switching_keeps_one_catalogue(self):
        for _ in range(32):
            app.apply_qt_language('zh')
            app.apply_qt_language('en')
        self.assertLessEqual(len(self.live_translators()), 1)
        app.apply_qt_language('zh')
        app.apply_qt_language('zh')
        self.assertEqual(cancel_text(), '取消')
        app.apply_qt_language('en')
        self.assertEqual(cancel_text(), 'Cancel')
        self.assertLessEqual(len(self.live_translators()), 1)


if __name__ == '__main__':
    unittest.main()
