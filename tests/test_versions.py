"""Version numbers must agree across the Android app, the desktop app and their docs.

The 2.0.14 release was tagged from a commit that never reached main, so builds
from main reported 2.0.4 / 2.0.5 and kept offering an update they then refused.
This check keeps every version source in step on main.

The sources are the Android manifest, desktop ``__version__`` and the ESP32-C5
``PROJECT_VER``. Each current-version field in the docs (headings, the version
tables and their summary lines) is read on its own and must match its source;
older version notes elsewhere in the docs are left alone. The self-test at the
end rolls back one field at a time and checks that each rollback is caught.

Set CAN_RELEASE_TAG=v2.0.15 (or the tag being cut) to also check that the
source matches the release tag.
"""
import os
from pathlib import Path
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = '{http://schemas.android.com/apk/res/android}'
V = r'(\d+\.\d+\.\d+)'

# (doc, pattern, what each group must equal). app = Android/desktop version,
# code = Android versionCode, fw = ESP32-C5 firmware. Each pattern must match once.
FIELDS = [
    ('android/README.md', r'\A# CAN Scope Android ' + V + r'\n', ('app',)),
    ('android/README.md', r'versionName=' + V + r'，versionCode=(\d+)', ('app', 'code')),
    ('android/README.md', r'核对 ESP32-C5[^\n。]*?固件 ' + V, ('fw',)),
    ('desktop/README.md', r'\A# CAN Scope Desktop ' + V + r'\n', ('app',)),
    ('desktop/README.md', r'源码版本分别为桌面端 ' + V + r'、C5 固件 ' + V + r'、Android ' + V, ('app', 'fw', 'app')),
    ('desktop/README.md', r'ESP32-C5 ' + V + r' 免认证固件', ('fw',)),
    ('README.md', r'builds C5 firmware \*\*' + V + r'\*\*, desktop \*\*' + V + r'\*\*, and Android \*\*' + V + r'\*\*', ('fw', 'app', 'app')),
    ('README.md', r'^\| Firmware \|[^|\n]*\| \*\*' + V + r'\*\* on ESP32-C5', ('fw',)),
    ('README.md', r'^\| Android \|[^|\n]*\| \*\*' + V + r'\*\* \(`versionCode` (\d+)', ('app', 'code')),
    ('README.md', r'^\| Desktop \|[^|\n]*\| \*\*' + V + r'\*\* \|', ('app',)),
    ('README.zh-CN.md', r'当前源码为 C5 固件 ' + V + r'、桌面端 ' + V + r'、Android ' + V, ('fw', 'app', 'app')),
    ('README.zh-CN.md', r'^\| ESP32-C5 固件 \| \*\*' + V + r'\*\*', ('fw',)),
    ('README.zh-CN.md', r'^\| Android App \| \*\*' + V + r'\*\*（versionCode (\d+)）', ('app', 'code')),
    ('README.zh-CN.md', r'^\| Windows / Linux Desktop \| \*\*' + V + r'\*\* \|', ('app',)),
]
SOURCES = ['android/app/src/main/AndroidManifest.xml', 'desktop/can_scope/__init__.py', 'firmware/CMakeLists.txt']


def read(root, path):
    return (root / path).read_text(encoding='utf-8')


def sources(root):
    manifest = ET.parse(root / SOURCES[0]).getroot()
    app_version = manifest.get(ANDROID_NS + 'versionName')
    version_code = int(manifest.get(ANDROID_NS + 'versionCode'))
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', app_version or '')
    assert match, f'Android versionName is not X.Y.Z: {app_version!r}'
    major, minor, patch = map(int, match.groups())
    assert minor < 100 and patch < 100, app_version
    expected_code = major * 10000 + minor * 100 + patch
    assert version_code == expected_code, f'versionCode {version_code} should be {expected_code} for {app_version}'

    desktop = re.search(r"^__version__\s*=\s*'([^']+)'", read(root, SOURCES[1]), re.M)
    assert desktop, 'desktop __version__ not found'
    assert desktop.group(1) == app_version, f'desktop {desktop.group(1)} != Android {app_version}'

    firmware = re.search(r'if\s*\(.*esp32c5.*\)\s*\n\s*set\(PROJECT_VER "([^"]+)"\)', read(root, SOURCES[2]), re.I)
    assert firmware, 'ESP32-C5 PROJECT_VER not found in firmware/CMakeLists.txt'
    return {'app': app_version, 'code': str(version_code), 'fw': firmware.group(1)}


def doc_fields(root):
    """Every checked doc field: (doc, pattern index, kind, value, span)."""
    found = []
    for index, (doc, pattern, kinds) in enumerate(FIELDS):
        matches = list(re.finditer(pattern, read(root, doc), re.M))
        assert len(matches) == 1, f'{doc}: expected one current-version field for /{pattern}/, found {len(matches)}'
        for group, kind in enumerate(kinds, 1):
            found.append((doc, index, kind, matches[0].group(group), matches[0].span(group)))
    return found


def check(root):
    expected = sources(root)
    for doc, index, kind, value, _ in doc_fields(root):
        assert value == expected[kind], f'{doc}: {kind} is {value}, source says {expected[kind]} (/{FIELDS[index][1]}/)'
    return expected


def self_test():
    """Each single-field rollback in a copy of the docs must fail the check."""
    def copy():
        folder = Path(tempfile.mkdtemp())
        for path in SOURCES + sorted({doc for doc, _, _ in FIELDS}):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, folder / path)
        return folder

    def caught(folder, label):
        try:
            check(folder)
        except AssertionError:
            return
        finally:
            shutil.rmtree(folder)
        raise AssertionError(f'rollback not caught: {label}')

    count = 0
    for doc, _, kind, value, (start, end) in doc_fields(ROOT):
        folder = copy()
        text = read(folder, doc)
        wrong = '20004' if kind == 'code' else '2.0.4'
        if wrong == value:
            wrong = '1' if kind == 'code' else '0.0.1'
        (folder / doc).write_text(text[:start] + wrong + text[end:], encoding='utf-8')
        caught(folder, f'{doc} {kind} -> {wrong}')
        count += 1

    expected = sources(ROOT)
    # The four rollbacks from review on PR 56, written the way a stale doc would read.
    named = [
        ('android/README.md', f'和固件 {expected["fw"]}', '和固件 2.0.18'),
        ('README.zh-CN.md', f'| Android App | **{expected["app"]}**（versionCode {expected["code"]}）',
         '| Android App | **2.0.4**（versionCode 20004）'),
        ('README.md', f'| **{expected["app"]}** | Windows 10/11', '| **2.0.5** | Windows 10/11'),
        ('desktop/README.md', f'Android {expected["app"]}；', 'Android 2.0.4；'),
    ]
    for doc, old, new in named:
        folder = copy()
        text = read(folder, doc)
        assert text.count(old) == 1, f'{doc}: {old!r}'
        (folder / doc).write_text(text.replace(old, new), encoding='utf-8')
        caught(folder, f'{doc}: {new}')
        count += 1
    # An unchanged copy passes, so each rollback above fails for the field it touches.
    folder = copy()
    check(folder)
    shutil.rmtree(folder)
    return count


expected = check(ROOT)
tag = os.environ.get('CAN_RELEASE_TAG')
if tag:
    assert tag == f'v{expected["app"]}', f'release tag {tag} does not match source version {expected["app"]}'
rollbacks = self_test()

print(f'Versions agree: Android/desktop {expected["app"]} ({expected["code"]}), ESP32-C5 firmware {expected["fw"]}; '
      f'{len(doc_fields(ROOT))} doc fields checked, {rollbacks} single-field rollbacks caught')
