import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.app import APPEARANCE_DEFAULTS, APPEARANCE_OPTIONS, accent_ink, accent_on, dark_surface_palette, normalize_appearance


class ThemeAppearanceTests(unittest.TestCase):
    def test_appearance_keeps_only_known_values(self):
        self.assertEqual(normalize_appearance({'radius': 'round', 'darkSurface': 'gray', 'x': 1}),
                         {'darkSurface': 'gray', 'radius': 'round', 'contrast': 'standard', 'glass': 'strong', 'fontSize': 'standard', 'density': 'standard', 'motion': 'standard'})
        self.assertEqual(normalize_appearance({'radius': '</style>'})['radius'], 'standard')
        self.assertEqual(normalize_appearance(None), {'darkSurface': 'black', 'radius': 'standard', 'contrast': 'standard', 'glass': 'strong', 'fontSize': 'standard', 'density': 'standard', 'motion': 'standard'})

    def test_new_options_round_trip(self):
        value = {'glass': 'strong', 'fontSize': 'large', 'density': 'compact', 'motion': 'reduced'}
        self.assertEqual({k: normalize_appearance(value)[k] for k in value}, value)
        bad = normalize_appearance({'glass': 'blur(99px)', 'fontSize': 'huge', 'density': 1, 'motion': None})
        self.assertEqual((bad['glass'], bad['fontSize'], bad['density'], bad['motion']), ('strong', 'standard', 'standard', 'standard'))
        self.assertEqual(normalize_appearance({'glass': 'off'})['glass'], 'off')

    def test_options_match_webview(self):
        js = (Path(__file__).resolve().parents[2]/'android/app/src/main/assets/monitor.js').read_text(encoding='utf-8')
        found = re.search(r'const APPEARANCE_OPTIONS=\{(.*?)\};', js).group(1)
        web = {k: tuple(re.findall(r"'([a-z]+)'", v)) for k, v in re.findall(r"(\w+):\[([^\]]*)\]", found)}
        self.assertEqual(web, dict(APPEARANCE_OPTIONS))
        self.assertIn("const APPEARANCE_DEFAULTS={glass:'strong'};", js)
        self.assertEqual(APPEARANCE_DEFAULTS, {'glass': 'strong'})

    def test_accent_roles_match_webview(self):
        self.assertEqual(accent_ink('#65E6CB', '#FFFFFF'), '#398172')
        self.assertEqual(accent_on('#65E6CB'), '#122925')
        self.assertEqual(accent_on('#007AFF'), '#FFFFFF')

    def test_dark_surface_palette(self):
        self.assertEqual(dark_surface_palette({}, 'gray', '#65E6CB')['bg'], '#1C1C1E')
        self.assertEqual(dark_surface_palette({}, 'tinted', '#65E6CB')['bg'], '#050C0A')
        self.assertEqual(dark_surface_palette({'bg': '#000000'}, 'black', '#65E6CB'), {'bg': '#000000'})


if __name__ == '__main__':
    unittest.main()
