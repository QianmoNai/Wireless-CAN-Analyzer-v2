"""Version numbers must agree across the Android app, the desktop app and their docs.

The 2.0.14 release was tagged from a commit that never reached main, so builds
from main reported 2.0.4 / 2.0.5 and kept offering an update they then refused.
This check keeps every version source in step on main.

Set CAN_RELEASE_TAG=v2.0.15 (or the tag being cut) to also check that the
source matches the release tag.
"""
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = '{http://schemas.android.com/apk/res/android}'


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


manifest = ET.parse(ROOT / 'android/app/src/main/AndroidManifest.xml').getroot()
app_version = manifest.get(ANDROID_NS + 'versionName')
version_code = int(manifest.get(ANDROID_NS + 'versionCode'))
match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)', app_version or '')
assert match, f'Android versionName is not X.Y.Z: {app_version!r}'
major, minor, patch = map(int, match.groups())
assert minor < 100 and patch < 100, app_version
expected_code = major * 10000 + minor * 100 + patch
assert version_code == expected_code, f'versionCode {version_code} should be {expected_code} for {app_version}'

desktop = re.search(r"^__version__\s*=\s*'([^']+)'", read('desktop/can_scope/__init__.py'), re.M)
assert desktop, 'desktop __version__ not found'
assert desktop.group(1) == app_version, f'desktop {desktop.group(1)} != Android {app_version}'

firmware = re.search(r'if\s*\(.*esp32c5.*\)\s*\n\s*set\(PROJECT_VER "([^"]+)"\)', read('firmware/CMakeLists.txt'), re.I)
assert firmware, 'ESP32-C5 PROJECT_VER not found in firmware/CMakeLists.txt'
firmware_version = firmware.group(1)

android_readme = read('android/README.md')
assert android_readme.startswith(f'# CAN Scope Android {app_version}\n'), 'android/README.md heading'
assert f'versionName={app_version}，versionCode={version_code}' in android_readme, 'android/README.md versionName/versionCode'
assert read('desktop/README.md').startswith(f'# CAN Scope Desktop {app_version}\n'), 'desktop/README.md heading'
for doc in ['README.md', 'README.zh-CN.md', 'desktop/README.md']:
    text = read(doc)
    assert app_version in text, f'{doc} does not mention app version {app_version}'
    assert firmware_version in text, f'{doc} does not mention firmware version {firmware_version}'
assert f'`versionCode` {version_code}' in read('README.md'), 'README.md versionCode'

tag = os.environ.get('CAN_RELEASE_TAG')
if tag:
    assert tag == f'v{app_version}', f'release tag {tag} does not match source version {app_version}'

print(f'Versions agree: Android/desktop {app_version} ({version_code}), ESP32-C5 firmware {firmware_version}')
