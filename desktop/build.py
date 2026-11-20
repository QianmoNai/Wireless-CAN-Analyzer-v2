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
subprocess.run([
    sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed',
    '--name', 'CAN-Scope', '--distpath', str(ROOT/'dist'), '--workpath', str(ROOT/'build'),
    '--specpath', str(ROOT/'build'), '--paths', str(ROOT),
    '--icon', str(ROOT/'assets/can_scope.ico'),
    '--add-data', str(ROOT.parent/'android/app/src/main/assets') + os.pathsep + 'assets',
    '--add-data', str(ROOT/'can_scope/desktop.js') + os.pathsep + 'can_scope',
    '--runtime-hook', str(ROOT/'pyi_rth_can_scope.py'),
    '--collect-submodules', 'bleak', '--collect-submodules', 'serial', str(ROOT/'main.py'),
], check=True, cwd=ROOT)
output = ROOT/'dist/CAN-Scope'
# PyInstaller may pick up an unrelated ICU pair from the build machine's PATH
# (for example, a Poppler runtime). Qt's Windows build uses the OS ICU pair, so
# shipping that unrelated pair causes Qt6Core.dll to fail during import.
for name in ('icuuc.dll', 'icudt78.dll'):
    candidate = output/'_internal'/name
    if candidate.exists():
        candidate.unlink()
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
