import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.app import accent_ink, accent_on, dark_surface_palette, normalize_appearance


class ThemeAppearanceTests(unittest.TestCase):
    def test_appearance_keeps_only_known_values(self):
        self.assertEqual(normalize_appearance({'radius': 'round', 'darkSurface': 'gray', 'x': 1}),
                         {'darkSurface': 'gray', 'radius': 'round', 'contrast': 'standard'})
        self.assertEqual(normalize_appearance({'radius': '</style>'})['radius'], 'standard')
        self.assertEqual(normalize_appearance(None), {'darkSurface': 'black', 'radius': 'standard', 'contrast': 'standard'})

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
