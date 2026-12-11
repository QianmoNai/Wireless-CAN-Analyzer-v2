"""Manual desktop software update.

The user either checks the latest published GitHub Release, or picks a local
package. Packages are the archives build.py makes:

* ``CAN-Scope-Desktop-<x.y.z>-Linux-x64.tar.gz``
* ``CAN-Scope-Desktop-<x.y.z>-Windows-x64.zip``

each holding one top-level ``CAN-Scope/`` folder. Downloads must match a
published SHA-256 (``<package>.sha256`` or ``SHA256SUMS``). The running
program cannot replace its own folder, so a small helper script waits for this
process to exit, swaps the folders (keeping the old one until the new one is in
place) and starts the new version.

Nothing here touches Qt; app.py drives the dialogs.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile

REPOSITORY = 'QianmoNai/Wireless-CAN-Analyzer-v2'
RELEASE_API = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
RELEASE_PAGE = f'https://github.com/{REPOSITORY}/releases/latest'
DOWNLOAD_PREFIX = f'https://github.com/{REPOSITORY}/releases/download/'
PACKAGE = re.compile(r'^CAN-Scope-Desktop-(\d+\.\d+\.\d+)-(Linux|Windows)-x64\.(tar\.gz|zip)$')
EXTENSION = {'Linux': 'tar.gz', 'Windows': 'zip'}
EXECUTABLE = {'Linux': 'CAN-Scope', 'Windows': 'CAN-Scope.exe'}
TOP = 'CAN-Scope'
MAX_PACKAGE = 1024 ** 3          # compressed download / local file
MAX_UNPACKED = 3 * 1024 ** 3     # sum of member sizes
MAX_MEMBERS = 50000
MAX_METADATA = 2 * 1024 ** 2     # release JSON and checksum files
STAGING_PREFIX = '.CAN-Scope-update-'
BACKUP_PREFIX = '.CAN-Scope-old-'


class UpdateError(Exception):
    """Message is shown to the user as is."""


class Cancelled(UpdateError):
    pass


def parse_version(text):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', (text or '').strip())
    return tuple(int(part) for part in match.groups()) if match else None


def platform_name(platform=None):
    platform = sys.platform if platform is None else platform
    if platform.startswith('linux'):
        return 'Linux'
    if platform == 'win32':
        return 'Windows'
    return None


def package_info(name):
    """(version, platform) for a correctly named package, else None."""
    match = PACKAGE.fullmatch(name or '')
    if not match or EXTENSION[match.group(2)] != match.group(3):
        return None
    return match.group(1), match.group(2)


def parse_checksums(text):
    """``<sha256>  <name>`` lines (``*name`` binary marker allowed)."""
    sums = {}
    for line in text.splitlines():
        match = re.fullmatch(r'\s*([0-9a-fA-F]{64})\s+\*?(\S.*?)\s*', line)
        if match:
            sums[match.group(2)] = match.group(1).lower()
    return sums


def find_update(release, current, platform):
    """Pick this platform's package from a GitHub release JSON object.

    Returns a dict with version, name, url, size, checksum_url, newer, page
    and notes. Raises UpdateError when the release has no usable package.
    """
    if not isinstance(release, dict) or release.get('draft') or release.get('prerelease'):
        raise UpdateError('没有找到已发布的正式版本。')
    if platform not in EXTENSION:
        raise UpdateError('当前系统没有桌面安装包，请手动下载。')
    assets = {}
    for asset in release.get('assets') or []:
        if isinstance(asset, dict) and isinstance(asset.get('name'), str):
            assets[asset['name']] = asset
    package = None
    for name, asset in assets.items():
        info = package_info(name)
        if info and info[1] == platform and (package is None or parse_version(info[0]) > parse_version(package[1])):
            package = (asset, info[0])
    if package is None:
        raise UpdateError(f'最新版本 {release.get("tag_name") or ""} 没有 {platform} 桌面安装包。'.replace('  ', ' '))
    asset, version = package
    checksum = assets.get(asset['name'] + '.sha256') or assets.get('SHA256SUMS') or assets.get('SHA256SUMS.txt')
    if checksum is None:
        raise UpdateError('该版本没有发布 SHA-256 校验文件，为安全起见不自动下载。')
    for item in (asset, checksum):
        url = item.get('browser_download_url')
        if not isinstance(url, str) or not url.startswith(DOWNLOAD_PREFIX):
            raise UpdateError('发布附件地址不是本项目的 GitHub Release。')
    size = asset.get('size') if isinstance(asset.get('size'), int) else 0
    if size > MAX_PACKAGE:
        raise UpdateError('安装包超过 1 GB，已拒绝下载。')
    return {
        'version': version,
        'name': asset['name'],
        'url': asset['browser_download_url'],
        'size': size,
        'checksum_url': checksum['browser_download_url'],
        'newer': parse_version(version) > parse_version(current),
        'page': release.get('html_url') if str(release.get('html_url', '')).startswith('https://github.com/') else RELEASE_PAGE,
        'tag': release.get('tag_name') or '',
        'notes': str(release.get('body') or '')[:2000],
    }


def _open(url, timeout, accept=None):
    from . import __version__
    headers = {'User-Agent': f'CAN-Scope-Desktop/{__version__}'}
    if accept:
        headers['Accept'] = accept
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def _read_limited(response, limit):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise UpdateError('服务器返回的数据过大。')
    return data


def fetch_latest(timeout=15, opener=None):
    opener = opener or _open
    try:
        with opener(RELEASE_API, timeout, 'application/vnd.github+json') as response:
            return json.loads(_read_limited(response, MAX_METADATA).decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError('GitHub 上还没有发布正式版本。') from exc
        if exc.code in (403, 429):
            raise UpdateError('GitHub 访问次数受限，请稍后再试，或下载安装包后选择本地升级。') from exc
        raise UpdateError(f'GitHub 返回错误 {exc.code}。') from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f'无法连接 GitHub：{getattr(exc, "reason", exc)}') from exc
    except (UnicodeError, ValueError) as exc:
        raise UpdateError('GitHub 返回的版本信息格式错误。') from exc


def fetch_checksum(update, timeout=15, opener=None):
    opener = opener or _open
    try:
        with opener(update['checksum_url'], timeout) as response:
            text = _read_limited(response, MAX_METADATA).decode('utf-8', 'replace')
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f'无法下载校验文件：{getattr(exc, "reason", exc)}') from exc
    digest = parse_checksums(text).get(update['name'])
    if digest is None:
        raise UpdateError('校验文件中没有该安装包的 SHA-256。')
    return digest


def download(update, destination, expected_sha256, progress=None, cancelled=None, timeout=30, opener=None):
    """Download to destination; deletes the file unless the hash matches."""
    opener = opener or _open
    destination = Path(destination)
    digest = hashlib.sha256()
    done = 0
    try:
        with opener(update['url'], timeout) as response, open(destination, 'wb') as out:
            total = int(response.headers.get('Content-Length') or update.get('size') or 0)
            if total > MAX_PACKAGE:
                raise UpdateError('安装包超过 1 GB，已拒绝下载。')
            while True:
                if cancelled and cancelled():
                    raise Cancelled('已取消下载。')
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > MAX_PACKAGE:
                    raise UpdateError('安装包超过 1 GB，已拒绝下载。')
                digest.update(chunk)
                out.write(chunk)
                if progress:
                    progress(done, total)
        if digest.hexdigest() != expected_sha256.lower():
            raise UpdateError('下载的安装包 SHA-256 与发布的不一致，已删除。请重试。')
    except (urllib.error.URLError, OSError) as exc:
        destination.unlink(missing_ok=True)
        raise UpdateError(f'下载失败：{getattr(exc, "reason", exc)}') from exc
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def _member_path(name):
    """Normalised relative POSIX path inside the archive, or None if unsafe."""
    name = name.replace('\\', '/')
    path = PurePosixPath(name)
    if not name or name.startswith('/') or re.match(r'^[A-Za-z]:', name) or '..' in path.parts:
        return None
    parts = [part for part in path.parts if part not in ('', '.')]
    if not parts or parts[0] != TOP:
        return None
    return PurePosixPath(*parts)


def _inside(link_parent, target):
    if target.startswith('/') or re.match(r'^[A-Za-z]:', target):
        return False
    depth = []
    for part in (*link_parent.parts, *PurePosixPath(target.replace('\\', '/')).parts):
        if part in ('', '.'):
            continue
        if part == '..':
            if not depth:
                return False
            depth.pop()
        else:
            depth.append(part)
    return bool(depth) and depth[0] == TOP


def inspect_package(path, platform):
    """Validate a package's layout without extracting it."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise UpdateError(f'无法读取安装包：{exc}') from exc
    if size > MAX_PACKAGE:
        raise UpdateError('安装包超过 1 GB。')
    executable = PurePosixPath(TOP, EXECUTABLE[platform])
    found = False
    total = 0
    count = 0
    try:
        if platform == 'Linux':
            if not tarfile.is_tarfile(path):
                raise UpdateError('这不是 Linux 桌面安装包（.tar.gz）。')
            with tarfile.open(path, 'r:gz') as archive:
                for member in archive:
                    count += 1
                    relative = _member_path(member.name)
                    if relative is None or count > MAX_MEMBERS:
                        raise UpdateError('安装包结构异常：只能包含一个 CAN-Scope 文件夹。')
                    if member.issym() or member.islnk():
                        parent = relative.parent if member.issym() else PurePosixPath()
                        if not _inside(parent, member.linkname):
                            raise UpdateError('安装包包含指向外部的链接，已拒绝。')
                    elif not (member.isfile() or member.isdir()):
                        raise UpdateError('安装包包含特殊文件，已拒绝。')
                    total += max(member.size, 0)
                    if relative == executable and member.isfile():
                        found = bool(member.mode & 0o100)
        else:
            if not zipfile.is_zipfile(path):
                raise UpdateError('这不是 Windows 桌面安装包（.zip）。')
            with zipfile.ZipFile(path) as archive:
                for member in archive.infolist():
                    count += 1
                    relative = _member_path(member.filename)
                    if relative is None or count > MAX_MEMBERS:
                        raise UpdateError('安装包结构异常：只能包含一个 CAN-Scope 文件夹。')
                    total += member.file_size
                    if relative == executable and not member.is_dir():
                        found = True
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError) as exc:
        raise UpdateError(f'安装包已损坏：{exc}') from exc
    if total > MAX_UNPACKED:
        raise UpdateError('安装包解压后超过 3 GB，已拒绝。')
    if not found:
        raise UpdateError(f'安装包中没有 {executable}，可能不是 {platform} 桌面版。')


def installed_folder():
    """Folder of the packaged program, or None when running from source."""
    if not getattr(sys, 'frozen', False):
        return None
    folder = Path(sys.executable).resolve().parent
    return folder if folder.name == TOP else None


def check_writable(folder):
    try:
        probe = tempfile.mkdtemp(prefix=STAGING_PREFIX + 'probe-', dir=folder.parent)
        os.rmdir(probe)
    except OSError as exc:
        raise UpdateError(f'没有权限写入 {folder.parent}，请把程序放在可写的文件夹，或手动解压新版本。') from exc


def remove_stale(parent):
    """Leftovers of an interrupted earlier update."""
    for prefix in (STAGING_PREFIX, BACKUP_PREFIX):
        for stale in Path(parent).glob(prefix + '*'):
            shutil.rmtree(stale, ignore_errors=True)


def extract(path, platform, folder):
    """Unpack beside the install folder (same file system, so the swap is a rename)."""
    inspect_package(path, platform)
    remove_stale(folder.parent)
    staging = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=folder.parent))
    try:
        if platform == 'Linux':
            with tarfile.open(path, 'r:gz') as archive:
                if hasattr(tarfile, 'data_filter'):
                    archive.extractall(staging, filter='data')
                else:  # inspect_package already rejected unsafe members
                    archive.extractall(staging)
        else:
            with zipfile.ZipFile(path) as archive:
                archive.extractall(staging)
        if not (staging/TOP/EXECUTABLE[platform]).is_file():
            raise UpdateError('解压后没有找到程序文件。')
    except UpdateError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    except (tarfile.TarError, zipfile.BadZipFile, OSError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise UpdateError(f'解压失败：{exc}') from exc
    return staging/TOP


RESULT_FILE = 'app-update-result.txt'
# Codes the helper writes for the next start of the program.
RESULTS = {
    'ok': None,
    'timeout': '上次软件更新没有完成：旧程序 2 分钟内没有退出，已保留原版本。',
    'busy': '上次软件更新没有完成：程序文件夹被占用（可能是杀毒软件或打开的资源管理器窗口），已保留原版本。',
    'swap': '上次软件更新没有完成：新版本无法放入程序文件夹，已恢复原版本。',
}

LINUX_HELPER = '''#!/bin/sh
# CAN Scope update helper: wait for the old program, swap folders, restart.
pid="$1"; target="$2"; staged="$3"; backup="$4"; result="$5"
cd "$(dirname -- "$target")" || cd /
waited=0
while kill -0 "$pid" 2>/dev/null; do
  sleep 0.2; waited=$((waited + 1))
  if [ "$waited" -gt 600 ]; then printf timeout > "$result"; exit 1; fi
done
status=busy
if mv -- "$target" "$backup"; then
  if mv -- "$staged" "$target"; then
    rm -rf -- "$backup"; status=ok
  else
    mv -- "$backup" "$target"; status=swap
  fi
fi
printf '%s' "$status" > "$result"
rm -rf -- "$(dirname -- "$staged")"
cd "$target" 2>/dev/null || exit 1
nohup "$target/CAN-Scope" >/dev/null 2>&1 &
rm -f -- "$0"
'''

WINDOWS_HELPER = r'''param([int]$ProcessId, [string]$Target, [string]$Staged, [string]$Backup, [string]$Result)
# CAN Scope update helper: wait for the old program, swap folders, restart.
# A folder that is any process's current directory cannot be renamed, so
# never stand inside the install folder.
Set-Location -LiteralPath (Split-Path -Parent $Target)
function Retry([scriptblock]$Action) {
  for ($i = 0; $i -lt 100; $i++) {
    try { & $Action; return $true } catch { Start-Sleep -Milliseconds 300 }
  }
  return $false
}
try { Wait-Process -Id $ProcessId -Timeout 120 -ErrorAction SilentlyContinue } catch {}
if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
  Set-Content -LiteralPath $Result -Value 'timeout' -NoNewline -ErrorAction SilentlyContinue
  exit 1
}
$status = 'busy'
if (Retry { Move-Item -LiteralPath $Target -Destination $Backup -ErrorAction Stop }) {
  # Freshly unpacked files are often held briefly by antivirus scans.
  if (Retry { Move-Item -LiteralPath $Staged -Destination $Target -ErrorAction Stop }) {
    Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction SilentlyContinue
    $status = 'ok'
  } else {
    [void](Retry { Move-Item -LiteralPath $Backup -Destination $Target -ErrorAction Stop })
    $status = 'swap'
  }
}
Set-Content -LiteralPath $Result -Value $status -NoNewline -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Split-Path -Parent $Staged) -Recurse -Force -ErrorAction SilentlyContinue
Start-Process -FilePath (Join-Path $Target 'CAN-Scope.exe') -WorkingDirectory $Target
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
'''


def helper_command(platform, folder, staged, result, pid=None):
    """Write the helper script and return the argv that runs it.

    result is the file the helper writes its outcome code to (see RESULTS).
    """
    pid = os.getpid() if pid is None else pid
    backup = folder.parent/(BACKUP_PREFIX + staged.parent.name[len(STAGING_PREFIX):])
    Path(result).unlink(missing_ok=True)
    if platform == 'Windows':
        handle, script = tempfile.mkstemp(prefix='can-scope-update-', suffix='.ps1')
        with os.fdopen(handle, 'w', encoding='utf-8-sig') as out:
            out.write(WINDOWS_HELPER)
        return ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
                '-File', script, '-ProcessId', str(pid), '-Target', str(folder),
                '-Staged', str(staged), '-Backup', str(backup), '-Result', str(result)]
    handle, script = tempfile.mkstemp(prefix='can-scope-update-', suffix='.sh')
    with os.fdopen(handle, 'w', encoding='utf-8') as out:
        out.write(LINUX_HELPER)
    os.chmod(script, 0o700)
    return ['/bin/sh', script, str(pid), str(folder), str(staged), str(backup), str(result)]


def take_result(result):
    """(code, message) left by the last helper run, removing it; None when absent."""
    path = Path(result)
    try:
        code = path.read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        return None
    path.unlink(missing_ok=True)
    return code, RESULTS.get(code, '上次软件更新结果未知，请在「更多」菜单重新检查。')


def start_helper(argv, cwd):
    options = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'close_fds': True}
    if os.name == 'nt':
        options['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
    else:
        options['start_new_session'] = True
    # PyInstaller points LD_LIBRARY_PATH at its own libraries; the helper and
    # the restarted program must not inherit the old folder's copy.
    env = dict(os.environ)
    original = env.pop('LD_LIBRARY_PATH_ORIG', None)
    if getattr(sys, 'frozen', False) and os.name != 'nt':
        if original is None:
            env.pop('LD_LIBRARY_PATH', None)
        else:
            env['LD_LIBRARY_PATH'] = original
    # Never inherit the install folder as the working directory (Windows
    # cannot rename a folder that is a process's current directory).
    subprocess.Popen(argv, env=env, cwd=str(cwd), **options)
