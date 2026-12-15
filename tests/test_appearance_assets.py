"""Static checks for the shared appearance options (glass, text size, density, motion)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT/'android/app/src/main/assets'


def styles(path):
    text = path.read_text(encoding='utf-8')
    if path.suffix == '.html':
        return ''.join(re.findall(r'<style>(.*?)</style>', text, re.S)) + ''.join(re.findall(r'style="([^"]*)"', text))
    if path.suffix == '.js':
        return ''.join(re.findall(r'font(?:-size)?:[^;`\'"]*', text))
    return text


# Every text size in the shared UI follows the user's 字号 choice.
for path in [ASSETS/'interface.css', ASSETS/'index.html', ASSETS/'home.html', ASSETS/'uart.js', ASSETS/'uart_waveform.js']:
    css = styles(path)
    fixed = [m for m in re.findall(r'font-size:\s*[^;}"]+', css) if 'font-scale' not in m and 'inherit' not in m and 'em' not in m.split(':', 1)[1]]
    fixed += [m for m in re.findall(r'\bfont:\s*[0-9.]+px[^;}"]*', css)]
    assert not fixed, f'{path.name}: text size ignores --font-scale: {fixed[:5]}'

css = (ASSETS/'interface.css').read_text(encoding='utf-8')
assert 'html[data-font-size="small"] { --font-scale: 0.9; }' in css
assert 'html[data-font-size="large"] { --font-scale: 1.15; }' in css
# Glass is opt-in: every blur rule added for it is scoped to html[data-glass].
glass = css[css.index('/* Frosted glass'):css.index('.accent-custom.active > span')]
for rule in re.findall(r'([^{}]+)\{[^{}]*backdrop-filter', glass):
    top = re.sub(r'\([^()]*\)', '()', rule)
    assert all('html[data-glass' in sel for sel in top.split(',') if sel.strip()), rule
assert 'html[data-motion="reduced"] *' in css and 'html[data-density="compact"]' in css

# Each option in monitor.js has a control in 应用设置 > 外观, default value first.
js = (ASSETS/'monitor.js').read_text(encoding='utf-8')
options = {k: re.findall(r"'([a-z]+)'", v) for k, v in re.findall(r"(\w+):\[([^\]]*)\]", re.search(r'const APPEARANCE_OPTIONS=\{(.*?)\};', js).group(1))}
html = (ASSETS/'index.html').read_text(encoding='utf-8')
for key, values in options.items():
    for value in values:
        button = re.search(rf'<button[^>]*data-appearance-key="{key}" data-appearance-value="{value}" aria-pressed="(\w+)"', html)
        assert button, (key, value)
        assert button.group(1) == ('true' if value == values[0] else 'false'), (key, value)
home = (ASSETS/'home.js').read_text(encoding='utf-8')
defaults = dict(re.findall(r"(\w+):'([a-z]+)'", re.search(r'defaults=\{(.*?)\}', home).group(1)))
assert defaults == {k: v[0] for k, v in options.items()}, defaults
# Glass starts at 强 everywhere (the web page, desktop and Android normalise the same way); 深色背景 explains itself in a light interface.
assert "const APPEARANCE_DEFAULTS={glass:'strong'};" in js
assert "v.glass===undefined?'strong'" in home
assert 'id="darkSurfaceHint"' in html and '#darkSurfaceControl.theme-inactive' in css
# The phone bottom bar is never taken out of fixed positioning (it used to scroll away on short screens).
assert not re.search(r'\.app > \.tabs \{[^}]*position:\s*static', css)
print('PASS: text sizes scale, glass is opt-in, every appearance option has a control and matching home defaults.')
