"""Firmware images from the project's published GitHub Releases.

Releases carry ``CAN-Scope-v2-firmware-esp32c5-<x.y.z>.zip`` (one top-level
folder with ``can_scope_v2mini.bin``, bootloader, partition table and flash
scripts) plus its SHA-256 (``<zip>.sha256`` or ``SHA256SUMS``). Only the C5
v2mini application image supports Wi-Fi OTA, so only that zip is used.

The zip is downloaded into memory, checked against the published SHA-256,
and the application image is taken out and validated exactly like a file the
user picked (``firmware_update.validate_image``). Nothing is written to disk.

Nothing here touches Qt; firmware_release_ui.py drives the dialogs.
"""
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import urllib.error
import zipfile

from . import app_update
from .app_update import UpdateError, Cancelled, parse_version, parse_checksums
from .firmware_update import SLOT_SIZE, image_metadata, validate_image

RELEASES_API = f'https://api.github.com/repos/{app_update.REPOSITORY}/releases?per_page=30'
RELEASE_PAGE = app_update.RELEASE_PAGE
PACKAGE = re.compile(r'^CAN-Scope-v2-firmware-esp32c5-(\d+\.\d+\.\d+)\.zip$')
IMAGE_NAME = 'can_scope_v2mini.bin'
MAX_PACKAGE = 16 * 1024 ** 2     # the 2.0.20 zip is under 1 MB
MAX_RELEASES_JSON = 8 * 1024 ** 2


def find_firmware(release):
    """The C5 firmware package of one release JSON object, or None.

    Raises UpdateError when the package exists but cannot be used safely
    (no published checksum, foreign download address, too large).
    """
    if not isinstance(release, dict) or release.get('draft') or release.get('prerelease'):
        return None
    assets = {}
    for asset in release.get('assets') or []:
        if isinstance(asset, dict) and isinstance(asset.get('name'), str):
            assets[asset['name']] = asset
    package = None
    for name, asset in assets.items():
        match = PACKAGE.fullmatch(name)
        if match and (package is None or parse_version(match.group(1)) > parse_version(package[1])):
            package = (asset, match.group(1))
    if package is None:
        return None
    asset, version = package
    tag = str(release.get('tag_name') or '')
    checksum = assets.get(asset['name'] + '.sha256') or assets.get('SHA256SUMS') or assets.get('SHA256SUMS.txt')
    if checksum is None:
        raise UpdateError(f'发布 {tag} 的固件没有 SHA-256 校验文件，为安全起见不自动下载。')
    for item in (asset, checksum):
        url = item.get('browser_download_url')
        if not isinstance(url, str) or not url.startswith(app_update.DOWNLOAD_PREFIX):
            raise UpdateError('发布附件地址不是本项目的 GitHub Release。')
    size = asset.get('size') if isinstance(asset.get('size'), int) else 0
    if size > MAX_PACKAGE:
        raise UpdateError('固件包超过 16 MB，已拒绝下载。')
    page = release.get('html_url')
    return {
        'version': version,
        'name': asset['name'],
        'url': asset['browser_download_url'],
        'size': size,
        'checksum_url': checksum['browser_download_url'],
        'tag': tag,
        'page': page if isinstance(page, str) and page.startswith('https://github.com/') else RELEASE_PAGE,
    }


def list_firmware(releases):
    """Usable firmware packages, newest firmware version first, one per version.

    Releases whose package is unusable are skipped as long as another release
    offers firmware; if none does, the first such problem is raised.
    """
    if not isinstance(releases, list):
        raise UpdateError('GitHub 返回的版本信息格式错误。')
    found = {}
    problem = None
    for release in releases:
        try:
            firmware = find_firmware(release)
        except UpdateError as exc:
            problem = problem or exc
            continue
        if firmware is None:
            continue
        # The API lists newest releases first: keep the newest one per version.
        found.setdefault(firmware['version'], firmware)
    if not found:
        if problem is not None:
            raise problem
        raise UpdateError('发布页上还没有可用于 Wi-Fi 升级的 ESP32-C5 固件包。')
    return sorted(found.values(), key=lambda item: parse_version(item['version']), reverse=True)


def fetch_releases(timeout=15, opener=None):
    opener = opener or app_update._open
    try:
        with opener(RELEASES_API, timeout, 'application/vnd.github+json') as response:
            return json.loads(app_update._read_limited(response, MAX_RELEASES_JSON).decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise UpdateError('GitHub 访问次数受限，请稍后再试，或下载固件后选择本地文件升级。') from exc
        raise UpdateError(f'GitHub 返回错误 {exc.code}。') from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f'无法连接 GitHub：{getattr(exc, "reason", exc)}') from exc
    except (UnicodeError, ValueError) as exc:
        raise UpdateError('GitHub 返回的版本信息格式错误。') from exc


def download(firmware, expected_sha256, progress=None, cancelled=None, timeout=30, opener=None):
    """The package bytes, only if they match the published SHA-256."""
    opener = opener or app_update._open
    digest = hashlib.sha256()
    data = bytearray()
    try:
        with opener(firmware['url'], timeout) as response:
            total = int(response.headers.get('Content-Length') or firmware.get('size') or 0)
            if total > MAX_PACKAGE:
                raise UpdateError('固件包超过 16 MB，已拒绝下载。')
            while True:
                if cancelled and cancelled():
                    raise Cancelled('已取消下载。')
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                data += chunk
                if len(data) > MAX_PACKAGE:
                    raise UpdateError('固件包超过 16 MB，已拒绝下载。')
                digest.update(chunk)
                if progress:
                    progress(len(data), total)
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f'下载固件失败：{getattr(exc, "reason", exc)}') from exc
    if digest.hexdigest() != expected_sha256.lower():
        raise UpdateError('下载的固件包 SHA-256 与发布的不一致，已丢弃。请重试。')
    return bytes(data)


def extract_image(package, version=None):
    """The validated can_scope_v2mini.bin from a firmware zip (bytes)."""
    try:
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            members = []
            for member in archive.infolist():
                parts = [p for p in PurePosixPath(member.filename.replace('\\', '/')).parts if p not in ('', '.')]
                # can_scope_v2mini.bin at the top or inside the one package folder.
                if parts and parts[-1] == IMAGE_NAME and len(parts) <= 2 and '..' not in parts and not member.is_dir():
                    members.append(member)
            if len(members) != 1:
                raise UpdateError(f'固件包里没有唯一的 {IMAGE_NAME}，可能不是 v2mini 固件包。')
            member = members[0]
            if member.file_size > SLOT_SIZE:
                raise UpdateError('固件包里的应用镜像超出 v2mini 应用分区范围。')
            with archive.open(member) as source:
                image = source.read(SLOT_SIZE + 1)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, RuntimeError, NotImplementedError) as exc:
        raise UpdateError(f'固件包已损坏：{exc}') from exc
    try:
        image = validate_image(image)
    except ValueError as exc:
        raise UpdateError(f'发布的固件不能用于 Wi-Fi 升级：{exc}') from exc
    embedded = image_metadata(image)['version']
    if version is not None and embedded != version:
        raise UpdateError(f'固件包名称是 {version}，但镜像内版本是 {embedded or "未知"}，已拒绝。')
    return image


def fetch_checksum(firmware, timeout=15, opener=None):
    return app_update.fetch_checksum(firmware, timeout, opener)


def fetch_image(firmware, progress=None, cancelled=None, opener=None):
    """Checksum, download and extraction in one call (for a worker thread)."""
    digest = fetch_checksum(firmware, opener=opener)
    if cancelled and cancelled():
        raise Cancelled('已取消下载。')
    package = download(firmware, digest, progress, cancelled, opener=opener)
    return extract_image(package, firmware['version'])


__all__ = ['UpdateError', 'Cancelled', 'find_firmware', 'list_firmware', 'fetch_releases',
           'download', 'extract_image', 'fetch_checksum', 'fetch_image', 'parse_checksums']
