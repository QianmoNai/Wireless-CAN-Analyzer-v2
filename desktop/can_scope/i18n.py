"""Interface language for the desktop shell.

Chinese is the source text everywhere.  In English mode, ``tr()`` maps it
through the shared dictionary ``android/app/src/main/assets/i18n_en.js`` with
the same rules as ``i18n.js`` (pages) and ``I18n.java`` (Android), so a
message reads the same in a dialog and on a page.  Nothing here touches the
protocol: callers keep comparing and sending the Chinese/internal values.
"""
import json
import os
import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ASSETS = Path(sys._MEIPASS)/'assets' if hasattr(sys, '_MEIPASS') else SOURCE.parents[1]/'android/app/src/main/assets'
PREFERENCES = ('auto', 'zh', 'en')

CJK = re.compile(r'[㐀-鿿豈-﫿]')
DIGIT_TOKEN = re.compile(r'[A-Za-z0-9_.+\-:/%#×]*\d[A-Za-z0-9_.+\-:/%#×]*')
SPLIT_COARSE = re.compile(r'(\s*[；\n]\s*)')
SPLIT = re.compile(r'(\s*[：，。、！？]\s*|\s+·\s+|\s*[（）「」]\s*)')
SEP_MAP = {'：': ': ', '；': '; ', '，': ', ', '。': '. ', '、': ', ', '！': '! ', '？': '? ',
           '（': ' (', '）': ') ', '「': '"', '」': '"', '·': ' · '}
PLACEHOLDER = re.compile(r'\{s(\d+)\}')
EDGES = re.compile(r'^(\s*)(.*?)(\s*)$', re.S)
CJK_RUN = re.compile(r'[㐀-鿿豈-﫿]+')
LIST_MARK = re.compile(r'\s*[、，]\s*')


def load_dictionary(path=None):
    """Read the JSON object inside i18n_en.js."""
    text = Path(path or ASSETS/'i18n_en.js').read_text(encoding='utf-8')
    start = text.index('{', text.index('CAN_I18N_EN='))
    return json.loads(text[start:text.rindex('}') + 1])


def _digit_template(text):
    tokens = []

    def mark(m):
        tokens.append(m.group(0))
        return '{%d}' % (len(tokens) - 1)
    return DIGIT_TOKEN.sub(mark, text), tokens


class Translator:
    def __init__(self, dictionary):
        self.exact, self.digit, self.patterns, self.cache = {}, {}, [], {}
        for key, value in dictionary.items():
            if not isinstance(value, str) or not value:
                continue
            if PLACEHOLDER.search(key):
                literal = PLACEHOLDER.split(key)[::2]
                order = [int(n) for n in PLACEHOLDER.findall(key)]
                runs = CJK_RUN.findall(' '.join(literal))
                hint = max(runs, key=len) if runs else ''
                strict = re.compile('^' + '([^；\n]+?)'.join(map(re.escape, literal)) + '$', re.S)
                loose = re.compile('^' + '(.+?)'.join(map(re.escape, literal)) + '$', re.S)
                self.patterns.append((len(''.join(literal)), strict, loose, hint, order, value))
                continue
            self.exact[key] = value
            template, tokens = _digit_template(key)
            if not tokens or template in self.digit:
                continue
            out, start = value, 0
            for i, token in enumerate(tokens):
                at = out.find(token, start)
                if at < 0:
                    break
                mark = '{%d}' % i
                out = out[:at] + mark + out[at + len(token):]
                start = at + len(mark)
            else:
                self.digit[template] = out
        # Stable sort: longest literal text first, dictionary order otherwise.
        self.patterns.sort(key=lambda p: -p[0])

    def __call__(self, text):
        if not isinstance(text, str) or not CJK.search(text):
            return text
        out = self.cache.get(text)
        if out is None:
            out = self.translate(text)
            if len(self.cache) > 4000:
                self.cache.clear()
            self.cache[text] = out
        return out

    def translate(self, text):
        if not isinstance(text, str) or not CJK.search(text):
            return text
        lead, core, tail = EDGES.match(text).groups()
        return lead + self._core(core) + tail

    def _pattern(self, core, strict):
        for _, re_strict, re_loose, hint, order, out in self.patterns:
            if hint and hint not in core:
                continue
            m = (re_strict if strict else re_loose).match(core)
            if m:
                def fill(p):
                    i = int(p.group(1))
                    return self._fill(m.group(order.index(i) + 1)) if i in order else p.group(0)
                return PLACEHOLDER.sub(fill, out)
        return None

    def _fill(self, value):
        # A spliced-in value such as "1、2" reads as "1, 2" once it holds no Chinese.
        out = self.translate(value)
        return out if CJK.search(out) else LIST_MARK.sub(', ', out)

    def _core(self, core):
        if not CJK.search(core):
            return core
        found = self.exact.get(core)
        if found is not None:
            return found
        template, tokens = _digit_template(core)
        if tokens:
            found = self.digit.get(template)
            if found is not None:
                return re.sub(r'\{(\d+)\}', lambda m: tokens[int(m.group(1))] if int(m.group(1)) < len(tokens) else m.group(0), found)
        found = self._pattern(core, True)
        if found is not None:
            return found
        split = self._split(core)
        if not CJK.search(split):
            return split
        found = self._pattern(core, False)
        return found if found is not None and not CJK.search(found) else split

    def _split(self, core):
        parts = SPLIT_COARSE.split(core)
        if len(parts) == 1:
            parts = SPLIT.split(core)
        if len(parts) == 1:
            return core
        out = []
        for i, part in enumerate(parts):
            if i % 2 == 0:
                out.append(self.translate(part))
                continue
            mark, lines = part.strip(), part.count('\n')
            if not mark:
                out.append('\n' * lines if lines else part)
            else:
                mapped = SEP_MAP.get(mark, part)
                out.append(mapped.rstrip() + '\n' * lines if lines else mapped)
        text = ''.join(out)
        text = re.sub(r' +([,.;:!?)])', r'\1', text)
        text = re.sub(r'\( +', '(', text)
        text = re.sub(r'[ \t]{2,}', ' ', text)
        text = re.sub(r'[ \t]+\n', '\n', text)
        text = re.sub(r'\n[ \t]+', '\n', text)
        return text.strip()


def normalize_preference(value):
    return value if value in PREFERENCES else 'auto'


def system_language(ui_languages=None, environ=None):
    """'zh' or 'en' for the operating system's interface language.

    On Linux and macOS the locale variables decide when they name a language;
    an unset, ``C`` or ``POSIX`` locale (build machines, CI) keeps Chinese,
    the product's original language.  Otherwise ``ui_languages`` (Qt's
    ``QLocale.system().uiLanguages()``) decides.
    """
    env = os.environ if environ is None else environ
    forced = env.get('CAN_SCOPE_LANG', '').strip().lower()
    if forced in ('zh', 'en'):
        return forced
    if sys.platform != 'win32':
        for name in ('LC_ALL', 'LC_MESSAGES', 'LANG'):
            value = env.get(name, '').strip()
            if value:
                lang = value.split('.')[0].split('@')[0]
                if lang in ('C', 'POSIX'):
                    return 'zh'
                return 'zh' if lang.lower().startswith('zh') else 'en'
        if not ui_languages:
            return 'zh'
    for lang in ui_languages or ():
        lang = str(lang).strip()
        if not lang or lang in ('C', 'POSIX'):
            continue
        return 'zh' if lang.lower().startswith('zh') else 'en'
    return 'zh'


def resolve(preference, system):
    preference = normalize_preference(preference)
    return system if preference == 'auto' else preference


_translator = None
_language = 'zh'


def translator():
    global _translator
    if _translator is None:
        try:
            _translator = Translator(load_dictionary())
        except (OSError, ValueError):
            _translator = Translator({})
    return _translator


def set_language(language):
    global _language
    _language = 'en' if language == 'en' else 'zh'


def language():
    return _language


def tr(text):
    """Text for display in the current language (Chinese source unchanged in zh)."""
    if _language != 'en':
        return text
    return translator()(text)
