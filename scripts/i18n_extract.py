#!/usr/bin/env python3
"""List the Chinese UI strings that the English dictionary has to cover.

The shared pages, the desktop shell and the Android shell all keep their
Chinese source text; ``android/app/src/main/assets/i18n_en.js`` maps that text
to English at display time.  This script scans the sources for string
literals and page text that contain Chinese characters and prints the keys the
dictionary is expected to hold, so ``desktop/tests/test_i18n.py`` can fail
when new Chinese text lands without a translation.

Keys use the runtime's matching rules (see ``i18n.js``):

* plain text is matched as is (surrounding whitespace ignored);
* a value spliced in at run time (``${x}``, ``"..." + x``, ``f"{x}"``) becomes
  ``{s0}``, ``{s1}``... and the key is matched as a pattern.

Usage: ``python3 scripts/i18n_extract.py [--missing] [--json]``
(``--missing`` exits with status 1 while any string lacks an English entry.)
"""
from html.parser import HTMLParser
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'android/app/src/main/assets'
CJK = re.compile(r'[㐀-鿿豈-﫿]')
HOLE = '\x00'

# Files whose Chinese text never reaches a user-visible surface.
SKIP = {
    'desktop/can_scope/smoke.py',      # offline acceptance script, checks Chinese text on purpose
    'android/app/src/main/assets/i18n.js',
    'android/app/src/main/assets/i18n_en.js',
    'desktop/can_scope/i18n.py',       # the translator itself
    'android/app/src/main/java/dev/qianmo/canview/I18n.java',  # the translator itself
}
# Literals that are only compared against, never shown (keep this list short).
IGNORE_LITERALS = {'中文'}  # language button, marked translate="no"


def web_sources():
    yield from sorted(ASSETS.glob('*.html'))
    yield from sorted(ASSETS.glob('*.js'))
    yield from sorted((ROOT / 'desktop/can_scope').glob('*.js'))


def python_sources():
    yield from sorted((ROOT / 'desktop/can_scope').glob('*.py'))


def java_sources():
    yield from sorted((ROOT / 'android/app/src/main/java').rglob('*.java'))


# ---------------------------------------------------------------- lexers

class Lexer:
    """Small C-family lexer: strings, comments, everything else as text."""

    def __init__(self, src, lang):
        self.src, self.lang, self.i = src, lang, 0
        self.tokens = []  # (kind, value)  kind: 'str' | 'op' | 'word' | 'ws'

    def run(self):
        src, n = self.src, len(self.src)
        last_sig = ''
        while self.i < n:
            c = src[self.i]
            two = src[self.i:self.i + 2]
            if two == '//' and self.lang in ('js', 'java'):
                j = src.find('\n', self.i)
                self.i = n if j < 0 else j
                continue
            if two == '/*' and self.lang in ('js', 'java'):
                j = src.find('*/', self.i + 2)
                self.i = n if j < 0 else j + 2
                continue
            if c == '#' and self.lang == 'py':
                j = src.find('\n', self.i)
                self.i = n if j < 0 else j
                continue
            if self.lang == 'py' and self._py_string():
                last_sig = 'str'
                continue
            if c in '"\'' or (c == '`' and self.lang == 'js'):
                if self.lang == 'java' and c == "'":
                    j = self.i + 1
                    while j < n and src[j] != "'":
                        j += 2 if src[j] == '\\' else 1
                    self.i = j + 1
                    last_sig = 'word'
                    continue
                self.tokens.append(('str', self._quoted(c)))
                last_sig = 'str'
                continue
            if c == '/' and self.lang == 'js' and self._regex_allowed(last_sig):
                self._skip_regex()
                last_sig = 'word'
                continue
            if c.isspace():
                j = self.i
                while j < n and src[j].isspace():
                    j += 1
                self.tokens.append(('ws', src[self.i:j]))
                self.i = j
                continue
            if c.isalnum() or c in '_$':
                j = self.i
                while j < n and (src[j].isalnum() or src[j] in '_$'):
                    j += 1
                self.tokens.append(('word', src[self.i:j]))
                last_sig = src[self.i:j]
                self.i = j
                continue
            self.tokens.append(('op', c))
            last_sig = c
            self.i += 1
        return self.tokens

    def _regex_allowed(self, last):
        if last in ('', 'return', 'typeof', 'case', 'in', 'of', 'new', 'delete', 'void', 'throw'):
            return True
        return len(last) == 1 and last in '(,=:[!&|?{};+-*%<>~^'

    def _skip_regex(self):
        src, n = self.src, len(self.src)
        j, cls = self.i + 1, False
        while j < n:
            ch = src[j]
            if ch == '\\':
                j += 2
                continue
            if ch == '[':
                cls = True
            elif ch == ']':
                cls = False
            elif ch == '/' and not cls:
                j += 1
                break
            elif ch == '\n':
                break
            j += 1
        while j < n and src[j].isalpha():
            j += 1
        self.i = j

    def _quoted(self, q):
        src, n = self.src, len(self.src)
        j, out = self.i + 1, []
        while j < n:
            ch = src[j]
            if ch == '\\':
                out.append(self._escape(src[j + 1:j + 6]))
                j += 2 + (4 if src[j + 1] == 'u' and re.match(r'u[0-9a-fA-F]{4}', src[j + 1:j + 6]) else 0)
                continue
            if ch == q:
                j += 1
                break
            if q == '`' and src.startswith('${', j):
                depth, k = 1, j + 2
                while k < n and depth:
                    if src[k] == '{':
                        depth += 1
                    elif src[k] == '}':
                        depth -= 1
                    elif src[k] in '\'"`':
                        sub = Lexer(src, 'js')
                        sub.i = k
                        sub._quoted(src[k])
                        k = sub.i
                        continue
                    k += 1
                out.append(HOLE)
                j = k
                continue
            out.append(ch)
            j += 1
        self.i = j
        return ''.join(out)

    @staticmethod
    def _escape(seq):
        if not seq:
            return ''
        c = seq[0]
        if c == 'u' and re.match(r'u[0-9a-fA-F]{4}', seq):
            return chr(int(seq[1:5], 16))
        return {'n': '\n', 't': '\t', 'r': '\r', '0': '\0'}.get(c, c)

    def _py_string(self):
        m = re.match(r'([rRbBfFuU]{0,2})(\'\'\'|"""|\'|")', self.src[self.i:])
        if not m:
            return False
        prefix, quote = m.group(1).lower(), m.group(2)
        if self.i and (self.src[self.i - 1].isalnum() or self.src[self.i - 1] == '_') and prefix:
            return False
        j, n, out = self.i + m.end(), len(self.src), []
        raw, fmt = 'r' in prefix, 'f' in prefix
        while j < n:
            if self.src.startswith(quote, j):
                j += len(quote)
                break
            ch = self.src[j]
            if ch == '\\' and not raw:
                out.append(self._escape(self.src[j + 1:j + 6]))
                j += 2
                continue
            if fmt and ch == '{':
                if self.src.startswith('{{', j):
                    out.append('{')
                    j += 2
                    continue
                depth, k = 1, j + 1
                while k < n and depth:
                    if self.src[k] == '{':
                        depth += 1
                    elif self.src[k] == '}':
                        depth -= 1
                    elif self.src[k] in '\'"':
                        q2 = self.src[k]
                        k += 1
                        while k < n and self.src[k] != q2:
                            k += 1
                    k += 1
                out.append(HOLE)
                j = k
                continue
            if fmt and self.src.startswith('}}', j):
                out.append('}')
                j += 2
                continue
            out.append(ch)
            j += 1
        self.i = j
        self.tokens.append(('str', ''.join(out)))
        return True


def compose(tokens, lang):
    """Join literals linked by +, implicit concatenation or .append() chains."""
    return _compose([t for t in tokens if t[0] != 'ws'], lang)


def _compose(sig, lang):
    # A spliced-in operand such as (fd ? 'CAN FD，' + x : '经典 CAN') is one
    # value of the outer text, and its own literals are texts of their own.
    out, nested, i = [], [], 0
    while i < len(sig):
        if sig[i][0] != 'str':
            i += 1
            continue
        parts, j = [sig[i][1]], i + 1
        if i and sig[i - 1] == ('op', '+'):              # value + "text"
            parts.insert(0, HOLE)
        while j < len(sig):
            kind, value = sig[j]
            if kind == 'str' and lang == 'py' and sig[j - 1][0] == 'str':  # implicit concatenation
                parts.append(value)
                j += 1
                continue
            is_plus = kind == 'op' and value == '+'
            is_append = (lang == 'java' and kind == 'op' and value == ')' and j + 3 < len(sig)
                         and sig[j + 1] == ('op', '.') and sig[j + 2] == ('word', 'append')
                         and sig[j + 3] == ('op', '('))
            if not (is_plus or is_append):
                break
            j += 4 if is_append else 1
            if j < len(sig) and sig[j][0] == 'str' and not (j + 1 < len(sig) and sig[j + 1] == ('op', '.')):
                parts.append(sig[j][1])
                j += 1
                continue
            # Non-literal operand: skip it up to the next top-level joiner.
            operand, depth, first = j, 0, True
            while j < len(sig):
                if first:
                    first = False
                    kind, value = sig[j]
                    if kind == 'op' and value in '([{':
                        depth += 1
                    j += 1
                    continue
                kind, value = sig[j]
                if kind == 'op' and value in '([{':
                    depth += 1
                elif kind == 'op' and value in ')]}':
                    if depth == 0:
                        if (lang == 'java' and j + 3 < len(sig) and sig[j + 1] == ('op', '.')
                                and sig[j + 2] == ('word', 'append')):
                            break
                        break
                    depth -= 1
                elif depth == 0 and kind == 'op' and value in '+,;?:':
                    break
                elif depth == 0 and kind == 'str':
                    break
                j += 1
            nested.append(sig[operand:j])
            parts.append(HOLE)
        out.append(''.join(parts))
        i = j
    for operand in nested:
        out.extend(_compose(operand, lang))
    return out


# ---------------------------------------------------------------- html

class PageText(HTMLParser):
    ATTRS = ('title', 'placeholder', 'aria-label', 'alt', 'data-swipe-label', 'data-short', 'label')

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts, self.scripts, self._in = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self._in = tag
        for key, value in attrs:
            if value is None:
                continue
            if key in self.ATTRS:
                self.texts.append(value)
            elif key.startswith('on'):
                self.scripts.append(value)

    def handle_endtag(self, tag):
        if tag == self._in:
            self._in = None

    def handle_data(self, data):
        if self._in == 'script':
            self.scripts.append(data)
        elif self._in is None:
            self.texts.append(data)


# ---------------------------------------------------------------- keys

SEPARATORS = re.compile(r'^[\s：；，。、！？·\-—:;,.!?()（）「」"“”…]+|[\s：；，、·\-—:;,(（「“]+$')


def to_key(text):
    """Strip edge whitespace/joiners and turn splice holes into {sN}."""
    text = SEPARATORS.sub('', text)
    count = 0

    def hole(_):
        nonlocal count
        count += 1
        return '{s%d}' % (count - 1)
    # Two holes next to each other carry no text between them; merge them.
    text = re.sub(HOLE + '+', HOLE, text)
    return re.sub(HOLE, hole, text)


def strip_docstrings(src):
    """Blank out docstrings; they are not UI text."""
    import ast
    lines = src.splitlines(keepends=True)
    for node in ast.walk(ast.parse(src)):
        body = getattr(node, 'body', None)
        if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)):
            for n in range(body[0].lineno - 1, body[0].end_lineno):
                lines[n] = '\n'
    return ''.join(lines)


def extract():
    found = {}

    def add(text, where):
        if not CJK.search(text):
            return
        if re.search(r'<(?:[a-zA-Z][a-zA-Z0-9-]*[\s>/]|/[a-zA-Z])', text):
            # Markup built in script: take its text nodes and attributes.
            page = PageText()
            page.feed(text.replace(HOLE, '\ue000'))
            for part in page.texts:
                add(' '.join(part.replace('\ue000', HOLE).split()), where)
            return
        key = to_key(text)
        if not CJK.search(key) or key in IGNORE_LITERALS:
            return
        found.setdefault(key, where)

    def js_strings(code, where):
        for text in compose(Lexer(code, 'js').run(), 'js'):
            add(text, where)

    for path in web_sources():
        rel = path.relative_to(ROOT).as_posix()
        if rel in SKIP:
            continue
        src = path.read_text(encoding='utf-8')
        if path.suffix == '.html':
            page = PageText()
            page.feed(src)
            for text in page.texts:
                add(' '.join(text.split()), rel)
            for code in page.scripts:
                js_strings(code, rel)
        else:
            js_strings(src, rel)
    for path in python_sources():
        rel = path.relative_to(ROOT).as_posix()
        if rel in SKIP:
            continue
        src = path.read_text(encoding='utf-8')
        src = strip_docstrings(src)
        for text in compose(Lexer(src, 'py').run(), 'py'):
            add(text, rel)
    for path in java_sources():
        rel = path.relative_to(ROOT).as_posix()
        if rel in SKIP:
            continue
        for text in compose(Lexer(path.read_text(encoding='utf-8'), 'java').run(), 'java'):
            add(text, rel)
    return found


def load_dictionary(path=ASSETS / 'i18n_en.js'):
    """Read the JSON object inside the dictionary script."""
    text = path.read_text(encoding='utf-8')
    start, end = text.index('{', text.index('CAN_I18N_EN=')), text.rindex('}')
    return json.loads(text[start:end + 1])


def main(argv):
    found = extract()
    if '--missing' in argv:
        known = load_dictionary()
        found = {k: v for k, v in found.items() if k not in known}
    if '--json' in argv:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    else:
        for key, where in sorted(found.items(), key=lambda kv: (kv[1], kv[0])):
            print(f'{where}\t{json.dumps(key, ensure_ascii=False)}')
        print(f'{len(found)} strings', file=sys.stderr)
    return 1 if '--missing' in argv and found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
