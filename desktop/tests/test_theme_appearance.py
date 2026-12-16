import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.app import (APPEARANCE_DEFAULTS, APPEARANCE_OPTIONS, IOS_PALETTES, HomeBridge, _channels, _contrast, accent_ink, accent_on,
                           composite, dark_surface_palette, glass_bar_colors, glass_bar_gradient, glass_chrome_rules, glass_wash,
                           normalize_appearance, plate_alpha)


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


    def test_glass_top_bar(self):
        # Same wash as interface.css and ThemeColors.java; off keeps the flat bars.
        self.assertEqual(glass_wash(normalize_appearance({})), 0.46)
        self.assertEqual(glass_wash(normalize_appearance({'glass': 'light'})), 0.30)
        self.assertEqual(glass_wash(normalize_appearance({'contrast': 'high'})), 0.22)
        self.assertIsNone(glass_bar_gradient(normalize_appearance({'glass': 'off'}), '#65E6CB', '#F2F2F7'))
        gradient = glass_bar_gradient(normalize_appearance({}), '#65E6CB', '#F2F2F7')
        # Left edge of the page top measured in Chromium: (189, 237, 230); middle is the plain background.
        self.assertIn('stop:0 #BEEEE7', gradient)
        self.assertIn('stop:0.5 #F2F2F7', gradient)
        self.assertTrue(gradient.startswith('qlineargradient(x1:0, y1:0, x2:1, y2:0'))


    def test_glass_bar_text_stays_readable(self):
        # Review on PR 55: on dark gray + strong glass the red 删除当前设备 fell from 4.09:1 to 2.23:1
        # (cyan) and 1.76:1 (white). Text colours stay; the plates under them get opaque enough.
        for name, surface in (('dark', 'gray'), ('dark', 'black'), ('dark', 'tinted'), ('light', 'black')):
            for accent in ('#65E6CB', '#FFFFFF', '#000000', '#AF52DE'):
                t = dict(IOS_PALETTES[name])
                if name == 'dark':
                    dark_surface_palette(t, surface, accent)
                t['accent'] = accent_ink(accent, t['bar'])
                colors = glass_bar_colors(normalize_appearance({}), accent, t['bg'])
                for texts, fill, lowest in (([t['ink'], t['muted'], t['accent']], t['bar'], 0.45), ([t['danger']], t['bar'], 0.45),
                                            ([t['muted']], t['track'], 0.45), ([t['accent']], t['surface'], 0.6)):
                    alpha = plate_alpha(texts, fill, colors, lowest)
                    for text in texts:
                        flat = min(4.5, _contrast(_channels(text), _channels(fill)))
                        for c in colors:
                            self.assertGreaterEqual(_contrast(_channels(text), _channels(composite(fill, alpha, c))), flat - 1e-9,
                                                    (name, surface, accent, text, fill, c))
                rules = glass_chrome_rules(t, normalize_appearance({}), accent)
                self.assertIn('QToolBar QToolButton#dangerAction {', rules)

    def test_reduced_transparency_turns_native_glass_off(self):
        t = dict(IOS_PALETTES['light'])
        self.assertEqual(glass_chrome_rules(t, normalize_appearance({'glass': 'off'}), '#65E6CB'), '')
        self.assertIn('qlineargradient', glass_chrome_rules(t, normalize_appearance({}), '#65E6CB'))
        self.assertIn('reducedTransparency', HomeBridge.METHODS)


class ReducedTransparencyChrome(unittest.TestCase):
    """The home page reports the system 降低透明度 switch; the Qt bars follow it at start,
    when it is turned on while running, and when it is turned off again (glass comes back)."""

    def test_follows_switch_and_restores(self):
        from PySide6.QtWidgets import QApplication, QMainWindow
        from can_scope.app import Window
        QApplication.instance() or QApplication([])

        class Shell(QMainWindow):
            apply_ios_theme = Window.apply_ios_theme
            set_system_reduced_transparency = Window.set_system_reduced_transparency
        shell = Shell()
        shell._ios_theme_mode, shell._ios_theme_accent = 'light', '#65E6CB'
        shell._ios_appearance = normalize_appearance({})
        shell.set_system_reduced_transparency(True)  # already on at start
        self.assertNotIn('qlineargradient', shell.styleSheet())
        shell.set_system_reduced_transparency(False)  # turned off: the saved 强 comes back
        self.assertIn('qlineargradient', shell.styleSheet())
        shell.set_system_reduced_transparency(True)  # turned on while running
        self.assertNotIn('qlineargradient', shell.styleSheet())
        self.assertEqual(shell._ios_appearance['glass'], 'strong', 'saved choice kept')
        # Reported from a device page (Bridge) through the shared app-setting path as well.
        from can_scope.app import apply_app_setting
        apply_app_setting(shell, 'reducedTransparency', [False])
        self.assertIn('qlineargradient', shell.styleSheet())
        with self.assertRaises(ValueError):
            apply_app_setting(shell, 'reducedTransparency', ['yes'])


if __name__ == '__main__':
    unittest.main()
