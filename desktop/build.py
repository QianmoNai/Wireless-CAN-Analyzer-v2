"""Build on each target OS; PyInstaller cannot cross-compile Windows on Linux."""
from pathlib import Path
import subprocess
import sys
import shutil
import tarfile
import hashlib
import os
from can_scope import __version__

ROOT = Path(__file__).resolve().parent
try:
    import PySide6
except ImportError:
    PySide6 = None

qt_options = []
if sys.platform == 'win32' and PySide6 is not None:
    qt_options.extend(['--additional-hooks-dir', str(ROOT / 'windows_hooks')])
    plugin_dir = Path(PySide6.__file__).resolve().parent / 'plugins' / 'platforms'
    for name in ('qwindows.dll', 'qminimal.dll', 'qoffscreen.dll', 'qdirect2d.dll'):
        plugin = plugin_dir / name
        if plugin.exists():
            qt_options.extend([
                '--add-binary',
                f'{plugin}{os.pathsep}PySide6/plugins/platforms',
            ])
subprocess.run([
    sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed',
    '--name', 'CAN-Scope', '--distpath', str(ROOT/'dist'), '--workpath', str(ROOT/'build'),
    '--specpath', str(ROOT/'build'), '--paths', str(ROOT),
    '--icon', str(ROOT/'assets/can_scope.ico'),
    '--add-data', str(ROOT.parent/'android/app/src/main/assets') + os.pathsep + 'assets',
    '--add-data', str(ROOT/'can_scope/desktop.js') + os.pathsep + 'can_scope',
    '--add-data', str(ROOT/'can_scope/motor_control.js') + os.pathsep + 'can_scope',
    '--add-data', str(ROOT/'can_scope/desktop_home.js') + os.pathsep + 'can_scope',
    '--runtime-hook', str(ROOT/'pyi_rth_can_scope.py'),
    '--collect-submodules', 'bleak', '--collect-submodules', 'serial',
    # esptool loads chip targets and stub flasher JSON at runtime (USB flashing).
    '--collect-all', 'esptool', '--collect-all', 'esp_pylib', str(ROOT/'main.py'),
    *qt_options,
], check=True, cwd=ROOT)
output = ROOT/'dist/CAN-Scope'
# PyInstaller may pick up an unrelated ICU pair from the build machine's PATH
# (for example, a Poppler runtime). Qt's Windows build uses the OS ICU pair, so
# shipping that unrelated pair causes Qt6Core.dll to fail during import.
for name in ('icuuc.dll', 'icudt78.dll'):
    candidate = output/'_internal'/name
    if candidate.exists():
        candidate.unlink()
if sys.platform == 'win32':
    from PySide6.QtCore import QLibraryInfo

    # The Windows wheel includes both release and debug Chromium data.
    # Drop only known debug twins when the release file is present.
    if not QLibraryInfo.isDebugBuild():
        resources = output / '_internal' / 'PySide6' / 'resources'
        for name in ('qtwebengine_devtools_resources.pak', 'qtwebengine_resources.pak',
                     'qtwebengine_resources_100p.pak', 'qtwebengine_resources_200p.pak',
                     'v8_context_snapshot.bin'):
            release = resources / name
            if release.is_file():
                release.with_suffix('.debug' + release.suffix).unlink(missing_ok=True)

    # The conda Python used on this workstation keeps OpenSSL beside the
    # interpreter rather than next to _ssl.pyd. PyInstaller collects _ssl.pyd
    # but can miss libssl, which makes the windowed executable hang before the
    # smoke runner can write its report. Copy only the runtime DLL when it is
    # available in the active Python distribution.
    ssl_candidates = [
        Path(sys.prefix) / 'Library' / 'bin' / 'libssl-3-x64.dll',
        Path(sys.prefix) / 'DLLs' / 'libssl-3-x64.dll',
    ]
    for candidate in ssl_candidates:
        if candidate.exists():
            shutil.copy2(candidate, output / candidate.name)
            break
# Drop what the app never loads: other UI languages, DevTools, QML, PDF and the
# Qt libraries nothing links against. See package_trim.py.
from package_trim import trim
trim(output, 'win32' if sys.platform == 'win32' else 'linux')
if sys.platform == 'linux':
    (output/'CAN-Scope').chmod(0o755)
    for helper in output.rglob('QtWebEngineProcess'):
        helper.chmod(0o755)
shutil.copy(ROOT.parent/'LICENSE', output/'LICENSE')
(output/'README.md').write_text((ROOT/'README.md').read_text('utf-8').replace('../docs/UART.md','UART.md').replace('../docs/USB.md','USB.md').replace('../docs/V2_HOSTS.md','V2_HOSTS.md'), encoding='utf-8')
shutil.copy(ROOT.parent/'docs/UART.md', output/'UART.md')
shutil.copy(ROOT.parent/'docs/USB.md', output/'USB.md')
shutil.copy(ROOT.parent/'docs/V2_HOSTS.md', output/'V2_HOSTS.md')
# Archive preserves execute bits even on filesystems that ignore chmod.
if sys.platform == 'linux':
    archive = ROOT/f'dist/CAN-Scope-Desktop-{__version__}-Linux-x64.tar.gz'
    def permissions(info):
        info.mode = 0o755 if info.isdir() or Path(info.name).name in ('CAN-Scope', 'QtWebEngineProcess') else 0o644
        return info
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(output, arcname='CAN-Scope', filter=permissions)
else:
    archive = Path(shutil.make_archive(str(ROOT/f'dist/CAN-Scope-Desktop-{__version__}-Windows-x64'), 'zip', ROOT/'dist', 'CAN-Scope'))
archive.with_suffix(archive.suffix+'.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n', encoding='ascii')
print(archive)
