"""Interface language: shared dictionary, desktop translator and system language."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'desktop'))
from can_scope import i18n  # noqa: E402

CJK = re.compile(r'[㐀-鿿豈-﫿]')


class TranslatorTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language('zh')

    def test_chinese_mode_shows_source_text(self):
        i18n.set_language('zh')
        self.assertEqual(i18n.tr('保存'), '保存')

    def test_shared_samples_match_pages_and_android(self):
        # tests/i18n_samples.json is also checked by tests/test_i18n.cjs and tests/I18nTest.java.
        samples = json.loads((ROOT / 'tests/i18n_samples.json').read_text(encoding='utf-8'))
        i18n.set_language('en')
        for source, english in samples.items():
            self.assertEqual(i18n.tr(source), english, source)
        self.assertIsNone(i18n.tr(None))

    def test_raw_values_keep_their_spelling(self):
        # File names, device names and paths are inserted with raw(): never translated,
        # and the invisible marks around them do not reach the window in either language.
        text = f'安装包：{i18n.raw("fw、保存.zip")}，未知大小'
        i18n.set_language('en')
        self.assertEqual(i18n.tr(text), 'Package: fw、保存.zip, Unknown size')
        self.assertEqual(i18n.tr(i18n.raw('保存')), '保存')
        i18n.set_language('zh')
        self.assertEqual(i18n.tr(text), '安装包：fw、保存.zip，未知大小')

    def test_every_entry_translates(self):
        dictionary = i18n.load_dictionary()
        translator = i18n.Translator(dictionary)
        for key, value in dictionary.items():
            self.assertTrue(value and not CJK.search(value), key)
            self.assertEqual(sorted(re.findall(r'\{s\d+\}', key)), sorted(re.findall(r'\{s\d+\}', value)), key)
            for fill in ('12', 'abc'):
                out = translator(re.sub(r'\{s\d+\}', fill, key))
                self.assertFalse(CJK.search(out), f'{key} -> {out}')

    def test_every_interface_string_has_english(self):
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/i18n_extract.py'), '--missing'],
                                capture_output=True, text=True, encoding='utf-8', env=env)
        # Lists "file<TAB>key" for each Chinese string that has no English entry in i18n_en.js.
        self.assertEqual((result.returncode, result.stdout), (0, ''), result.stdout)


class LanguageChoiceTests(unittest.TestCase):
    def test_preference_and_resolution(self):
        self.assertEqual(i18n.normalize_preference('en'), 'en')
        self.assertEqual(i18n.normalize_preference('fr'), 'auto')
        self.assertEqual(i18n.resolve('auto', 'en'), 'en')
        self.assertEqual(i18n.resolve('zh', 'en'), 'zh')
        self.assertEqual(i18n.resolve('en', 'zh'), 'en')

    def test_system_language_from_qt_ui_languages(self):
        self.assertEqual(i18n.system_language(['zh-Hans-CN', 'en-US'], {}), 'zh')
        self.assertEqual(i18n.system_language(['zh-TW'], {}), 'zh')
        self.assertEqual(i18n.system_language(['de-DE', 'zh-CN'], {}), 'en')
        self.assertEqual(i18n.system_language([], {}), 'zh')
        self.assertEqual(i18n.system_language(['en-US'], {'CAN_SCOPE_LANG': 'zh'}), 'zh')
        self.assertEqual(i18n.system_language(['zh-CN'], {'CAN_SCOPE_LANG': 'en'}), 'en')

    @unittest.skipIf(sys.platform == 'win32', 'Windows reports the language through Qt only')
    def test_locale_variables_decide_on_linux_and_macos(self):
        self.assertEqual(i18n.system_language(['en-US'], {'LANG': 'zh_CN.UTF-8'}), 'zh')
        self.assertEqual(i18n.system_language(['zh-CN'], {'LANG': 'en_GB.UTF-8'}), 'en')
        self.assertEqual(i18n.system_language(['zh-CN'], {'LC_ALL': 'fr_FR.UTF-8', 'LANG': 'zh_CN.UTF-8'}), 'en')
        # Build machines and CI run with C/POSIX locales: keep the original Chinese.
        self.assertEqual(i18n.system_language(['en-US'], {'LANG': 'C.UTF-8'}), 'zh')
        self.assertEqual(i18n.system_language(['en-US'], {'LC_ALL': 'POSIX'}), 'zh')


if __name__ == '__main__':
    unittest.main()
