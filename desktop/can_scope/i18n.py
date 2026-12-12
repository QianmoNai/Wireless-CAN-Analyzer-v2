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
# Every clause break at once, for joining neighbouring pieces back into a known sentence.
SPLIT_ALL = re.compile(r'(\s*[。！？]\s+·\s+|\s*[；\n]\s*|\s*[：，。、！？]\s*|\s+·\s+|\s*[（）「」]\s*)')
MERGE = 6
SEP_MAP = {'：': ': ', '；': '; ', '，': ', ', '。': '. ', '、': ', ', '！': '! ', '？': '? ',
           '（': ' (', '）': ') ', '「': '"', '」': '"', '·': ' · '}
PLACEHOLDER = re.compile(r'\{s(\d+)\}')
EDGES = re.compile(r'^(\s*)(.*?)(\s*)$', re.S)
CJK_RUN = re.compile(r'[㐀-鿿豈-﫿]+')
LIST_MARK = re.compile(r'\s*[、，]\s*')
LIST_ONLY = re.compile(r'^[A-Za-z0-9#+\-]+(?:\s*[、，]\s*[A-Za-z0-9#+\-]+)+$')
# User data (file names, paths, device names) is wrapped in the Unicode
# isolates U+2068…U+2069 by raw(); it is never translated, and tr() removes
# the isolates before the text is shown.
RAW = re.compile('\u2068[^\u2068\u2069]*\u2069')
RAW_BASE, RAW_MAX = 0xE100, 0x1700
RAW_SENTINEL = re.compile('[\ue100-\uf7ff]')


def load_dictionary(path=None):
    """Read the JSON object inside i18n_en.js."""
    text = Path(path or ASSETS/'i18n_en.js').read_text(encoding='utf-8')
    start = text.index('{', text.index('CAN_I18N_EN='))
    return json.loads(text[start:text.rindex('}') + 1])


def _holes(literal, char):
    # A value at either end may be empty ('' + '位置为…'); one inside may not.
    out = re.escape(literal[0])
    for i, part in enumerate(literal[1:], 1):
        edge = (i == 1 and literal[0] == '') or (i == len(literal) - 1 and part == '')
        out += '(' + char + ('*?' if edge else '+?') + ')' + re.escape(part)
    return out


def _tidy_empty(text, lead):
    # An empty value at an end leaves its spacing behind: " position is…" -> "Position is…".
    out = re.sub(r'^[\s·]+|[\s·]+$', '', re.sub(r'[ \t]{2,}', ' ', text))
    return out[:1].upper() + out[1:] if lead else out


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
                strict = re.compile('^' + _holes(literal, '[^；\n]') + '$', re.S)
                loose = re.compile('^' + _holes(literal, '.') + '$', re.S)
                self.patterns.append((len(''.join(literal)), strict, loose, hint, order, value, literal[0] == ''))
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
        if '\u2068' in text:
            kept = []

            def keep(m):
                if len(kept) >= RAW_MAX:
                    return m.group(0)
                kept.append(m.group(0))
                return chr(RAW_BASE + len(kept) - 1)
            masked = RAW.sub(keep, text)
            if kept:
                if not CJK.search(masked):
                    return text
                return RAW_SENTINEL.sub(lambda m: kept[ord(m.group(0)) - RAW_BASE] if ord(m.group(0)) - RAW_BASE < len(kept) else m.group(0),
                                        self._plain(masked))
        return self._plain(text)

    def _plain(self, text):
        lead, core, tail = EDGES.match(text).groups()
        return lead + self._core(core) + tail

    def _pattern(self, core, strict):
        for _, re_strict, re_loose, hint, order, out, lead in self.patterns:
            if hint and hint not in core:
                continue
            m = (re_strict if strict else re_loose).match(core)
            if m:
                def fill(p):
                    i = int(p.group(1))
                    return self._fill(m.group(order.index(i) + 1)) if i in order else p.group(0)
                text = PLACEHOLDER.sub(fill, out)
                return _tidy_empty(text, lead and m.group(1) == '') if '' in m.groups() else text
        return None

    def _fill(self, value):
        # A spliced-in value keeps its own spelling (a file name such as
        # "fw、a.bin" stays as it is); only a translated value, or a plain list
        # such as "1、2", gets English list commas.
        out = self.translate(value)
        if CJK.search(out):
            return out
        return LIST_MARK.sub(', ', out) if out != value or LIST_ONLY.match(value) else out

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
        if found is not None and not CJK.search(found):
            return found
        # A known sentence that holds a clause break of its own, joined to other
        # pieces: "已识别 v2 C5 · v1 通信协议兼容 · 双路 CAN".
        merged = self._merge(core)
        return merged if merged is not None else split

    def _known(self, text):
        """Dictionary text for a whole piece (exact or with its numbers), else None."""
        found = self.exact.get(text)
        if found is not None:
            return found
        template, tokens = _digit_template(text)
        if tokens:
            found = self.digit.get(template)
            if found is not None:
                return re.sub(r'\{(\d+)\}', lambda m: tokens[int(m.group(1))] if int(m.group(1)) < len(tokens) else m.group(0), found)
        return None

    def _merge(self, core):
        parts = SPLIT_ALL.split(core)
        if len(parts) < 5:
            return None
        pieces, i, joined_any = [], 0, False
        while i < len(parts):
            if i % 2:
                pieces.append(parts[i])
                i += 1
                continue
            for j in range(min(len(parts) - 1, i + 2 * (MERGE - 1)), i, -2):
                joined = ''.join(parts[i:j + 1]).strip()
                found = self._known(joined)
                # A sentence's own full stop may sit in the break that follows it: "…固件。 · 双路 CAN".
                end = parts[j + 1].lstrip()[:1] if j + 1 < len(parts) else ''
                if found is None and end in ('。', '！', '？'):
                    found = self._known(joined + end)
                    if found is not None:
                        parts[j + 1] = parts[j + 1].lstrip()[1:]
                if found is not None:
                    pieces.append(found)
                    i, joined_any = j + 1, True
                    break
            else:
                pieces.append(self.translate(parts[i]))
                i += 1
        if not joined_any:
            return None
        out = self._assemble(pieces)
        return out if not CJK.search(out) else None

    def _split(self, core):
        parts = SPLIT_COARSE.split(core)
        if len(parts) == 1:
            parts = SPLIT.split(core)
        if len(parts) == 1:
            return core
        return self._assemble([part if i % 2 else self.translate(part) for i, part in enumerate(parts)])

    @staticmethod
    def _assemble(parts):
        """Join translated pieces (even places) with English forms of the breaks between them."""
        out = []
        for i, part in enumerate(parts):
            if i % 2 == 0:
                out.append(part)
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


def raw(value):
    """Mark user data (a file name, path or device name) so tr() leaves it as it is."""
    return '\u2068' + str(value).replace('\u2068', '').replace('\u2069', '') + '\u2069'


def tr(text):
    """Text for display in the current language (Chinese source unchanged in zh)."""
    if _language == 'en':
        text = translator()(text)
    if isinstance(text, str) and ('\u2068' in text or '\u2069' in text):
        text = text.replace('\u2068', '').replace('\u2069', '')
    return text
