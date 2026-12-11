import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import app_update  # noqa: E402

PREFIX = app_update.DOWNLOAD_PREFIX + 'v2.0.6/'


def asset(name, size=10):
    return {'name': name, 'size': size, 'browser_download_url': PREFIX + name}


def release(*names, **extra):
    data = {'tag_name': 'v2.0.6', 'html_url': 'https://github.com/x/y/releases/tag/v2.0.6',
            'body': 'notes', 'draft': False, 'prerelease': False, 'assets': [asset(n) for n in names]}
    data.update(extra)
    return data


class Response(io.BytesIO):
    def __init__(self, data, length=True):
        super().__init__(data)
        self.headers = {'Content-Length': str(len(data))} if length else {}


def opener_for(mapping):
    def opener(url, timeout, accept=None):
        value = mapping[url]
        if isinstance(value, Exception):
            raise value
        return Response(value)
    return opener


def make_tar(path, members):
    """members: list of (name, kind, payload/mode/linkname)."""
    with tarfile.open(path, 'w:gz') as tar:
        for name, kind, value in members:
            info = tarfile.TarInfo(name)
            if kind == 'file':
                data, mode = value
                info.size, info.mode = len(data), mode
                tar.addfile(info, io.BytesIO(data))
            elif kind == 'dir':
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(info)
            elif kind == 'sym':
                info.type, info.linkname = tarfile.SYMTYPE, value
                tar.addfile(info)
            elif kind == 'fifo':
                info.type = tarfile.FIFOTYPE
                tar.addfile(info)


GOOD_TAR = [('CAN-Scope', 'dir', None), ('CAN-Scope/CAN-Scope', 'file', (b'#!/bin/sh\n', 0o755)),
            ('CAN-Scope/_internal', 'dir', None), ('CAN-Scope/_internal/libx.so.1', 'file', (b'x', 0o644)),
            ('CAN-Scope/_internal/libx.so', 'sym', 'libx.so.1')]


class VersionAndAssets(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(app_update.parse_version('v2.0.10'), (2, 0, 10))
        self.assertEqual(app_update.parse_version('2.0.5'), (2, 0, 5))
        self.assertGreater(app_update.parse_version('2.0.10'), app_update.parse_version('2.0.9'))
        for bad in ('', None, '2.0', 'desktop-build-1', '2.0.5-rc1'):
            self.assertIsNone(app_update.parse_version(bad))

    def test_package_names(self):
        self.assertEqual(app_update.package_info('CAN-Scope-Desktop-2.0.6-Linux-x64.tar.gz'), ('2.0.6', 'Linux'))
        self.assertEqual(app_update.package_info('CAN-Scope-Desktop-2.0.6-Windows-x64.zip'), ('2.0.6', 'Windows'))
        self.assertIsNone(app_update.package_info('CAN-Scope-Desktop-2.0.6-Linux-x64.zip'))
        self.assertIsNone(app_update.package_info('CAN-Scope-v2-2.0.6.apk'))
        self.assertEqual(app_update.platform_name('linux'), 'Linux')
        self.assertEqual(app_update.platform_name('win32'), 'Windows')
        self.assertIsNone(app_update.platform_name('darwin'))

    def test_checksums(self):
        digest = 'a' * 64
        sums = app_update.parse_checksums(f'{digest}  one.zip\n{"B" * 64} *two.tar.gz\nbad line\n')
        self.assertEqual(sums, {'one.zip': digest, 'two.tar.gz': 'b' * 64})

    def test_find_update_picks_platform_and_hash(self):
        linux = 'CAN-Scope-Desktop-2.0.6-Linux-x64.tar.gz'
        data = release(linux, linux + '.sha256', 'CAN-Scope-Desktop-2.0.6-Windows-x64.zip', 'SHA256SUMS')
        update = app_update.find_update(data, '2.0.5', 'Linux')
        self.assertEqual((update['version'], update['name'], update['newer']), ('2.0.6', linux, True))
        self.assertTrue(update['checksum_url'].endswith('.sha256'))
        windows = app_update.find_update(data, '2.0.6', 'Windows')
        self.assertFalse(windows['newer'])
        self.assertTrue(windows['checksum_url'].endswith('SHA256SUMS'))

    def test_find_update_refusals(self):
        linux = 'CAN-Scope-Desktop-2.0.6-Linux-x64.tar.gz'
        cases = [release(linux),                                         # no checksum
                 release('CAN-Scope-v2-2.0.6.apk', 'SHA256SUMS'),       # no desktop package
                 release(linux, 'SHA256SUMS', draft=True),
                 release(linux, 'SHA256SUMS', prerelease=True)]
        foreign = release(linux, 'SHA256SUMS')
        foreign['assets'][0]['browser_download_url'] = 'https://example.com/' + linux
        cases.append(foreign)
        for data in cases:
            with self.assertRaises(app_update.UpdateError):
                app_update.find_update(data, '2.0.5', 'Linux')


class Network(unittest.TestCase):
    def test_fetch_latest_maps_errors(self):
        import urllib.error
        good = opener_for({app_update.RELEASE_API: json.dumps({'tag_name': 'v1'}).encode()})
        self.assertEqual(app_update.fetch_latest(opener=good)['tag_name'], 'v1')
        missing = opener_for({app_update.RELEASE_API: urllib.error.HTTPError(app_update.RELEASE_API, 404, 'x', {}, None)})
        with self.assertRaisesRegex(app_update.UpdateError, '还没有发布'):
            app_update.fetch_latest(opener=missing)
        offline = opener_for({app_update.RELEASE_API: urllib.error.URLError('offline')})
        with self.assertRaisesRegex(app_update.UpdateError, '无法连接'):
            app_update.fetch_latest(opener=offline)

    def test_download_verifies_hash_and_cancel(self):
        payload = b'package bytes' * 1000
        name = 'CAN-Scope-Desktop-2.0.6-Linux-x64.tar.gz'
        update = {'name': name, 'url': PREFIX + name, 'size': len(payload), 'checksum_url': PREFIX + 'SHA256SUMS'}
        digest = hashlib.sha256(payload).hexdigest()
        opener = opener_for({update['url']: payload, update['checksum_url']: f'{digest}  {name}\n'.encode()})
        self.assertEqual(app_update.fetch_checksum(update, opener=opener), digest)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/name
            seen = []
            app_update.download(update, target, digest, progress=lambda d, t: seen.append((d, t)), opener=opener)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(seen[-1], (len(payload), len(payload)))
            with self.assertRaisesRegex(app_update.UpdateError, 'SHA-256'):
                app_update.download(update, target, '0' * 64, opener=opener)
            self.assertFalse(target.exists())
            with self.assertRaises(app_update.Cancelled):
                app_update.download(update, target, digest, cancelled=lambda: True, opener=opener)
            self.assertFalse(target.exists())


class Packages(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_inspect_linux(self):
        good = self.root/'good.tar.gz'
        make_tar(good, GOOD_TAR)
        app_update.inspect_package(good, 'Linux')
        bad = {
            'traversal': GOOD_TAR + [('CAN-Scope/../evil', 'file', (b'x', 0o644))],
            'outside top': GOOD_TAR + [('other/file', 'file', (b'x', 0o644))],
            'absolute link': GOOD_TAR + [('CAN-Scope/link', 'sym', '/etc/passwd')],
            'escaping link': GOOD_TAR + [('CAN-Scope/link', 'sym', '../../etc/passwd')],
            'fifo': GOOD_TAR + [('CAN-Scope/pipe', 'fifo', None)],
            'no exec bit': [('CAN-Scope/CAN-Scope', 'file', (b'x', 0o644))],
            'no executable': [('CAN-Scope/README.md', 'file', (b'x', 0o644))],
        }
        for label, members in bad.items():
            path = self.root/f'{label}.tar.gz'
            make_tar(path, members)
            with self.assertRaises(app_update.UpdateError, msg=label):
                app_update.inspect_package(path, 'Linux')
        not_tar = self.root/'x.tar.gz'
        not_tar.write_bytes(b'not an archive')
        with self.assertRaises(app_update.UpdateError):
            app_update.inspect_package(not_tar, 'Linux')

    def test_inspect_windows(self):
        good = self.root/'good.zip'
        with zipfile.ZipFile(good, 'w') as z:
            z.writestr('CAN-Scope/CAN-Scope.exe', b'MZ')
            z.writestr('CAN-Scope/_internal/a.dll', b'x')
        app_update.inspect_package(good, 'Windows')
        for label, names in {'traversal': ['CAN-Scope/CAN-Scope.exe', 'CAN-Scope/../x'],
                             'drive': ['CAN-Scope/CAN-Scope.exe', 'C:/x'],
                             'missing exe': ['CAN-Scope/readme.txt']}.items():
            path = self.root/f'{label}.zip'
            with zipfile.ZipFile(path, 'w') as z:
                for name in names:
                    z.writestr(name, b'x')
            with self.assertRaises(app_update.UpdateError, msg=label):
                app_update.inspect_package(path, 'Windows')

    def test_extract_beside_install_folder(self):
        install = self.root/'apps'/'CAN-Scope'
        install.mkdir(parents=True)
        stale = self.root/'apps'/(app_update.STAGING_PREFIX + 'old')
        stale.mkdir()
        package = self.root/'pkg.tar.gz'
        make_tar(package, GOOD_TAR)
        staged = app_update.extract(package, 'Linux', install)
        self.assertEqual(staged.parent.parent, install.parent)
        self.assertTrue(os.access(staged/'CAN-Scope', os.X_OK))
        self.assertTrue((staged/'_internal/libx.so').is_symlink())
        self.assertFalse(stale.exists())
        app_update.check_writable(install)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux helper script')
    def test_linux_helper_swaps_and_restarts(self):
        apps = self.root/'apps'
        install = apps/'CAN-Scope'
        install.mkdir(parents=True)
        (install/'old.txt').write_text('old')
        marker = self.root/'started'
        package = self.root/'pkg.tar.gz'
        launcher = f'#!/bin/sh\npwd > "{marker}"\n'.encode()
        make_tar(package, [('CAN-Scope/CAN-Scope', 'file', (launcher, 0o755)), ('CAN-Scope/new.txt', 'file', (b'new', 0o644))])
        staged = app_update.extract(package, 'Linux', install)
        finished = subprocess.Popen(['true'])
        finished.wait()
        result = self.root/'result.txt'
        argv = app_update.helper_command('Linux', install, staged, result, pid=finished.pid)
        script = Path(argv[1])
        subprocess.run(argv, check=True, timeout=30, cwd=install)
        deadline = time.time() + 10
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual((install/'new.txt').read_text(), 'new')
        self.assertFalse((install/'old.txt').exists())
        self.assertEqual(marker.read_text().strip(), str(install))
        self.assertEqual([p.name for p in apps.iterdir()], ['CAN-Scope'])
        self.assertFalse(script.exists())
        self.assertEqual(app_update.take_result(result), ('ok', None))
        self.assertIsNone(app_update.take_result(result))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux helper script')
    def test_linux_helper_restores_and_reports_failed_swap(self):
        apps = self.root/'apps'
        install = apps/'CAN-Scope'
        install.mkdir(parents=True)
        (install/'CAN-Scope').write_text('#!/bin/sh\n')
        (install/'CAN-Scope').chmod(0o755)
        staged = apps/(app_update.STAGING_PREFIX + 'x')/'CAN-Scope'  # never created
        finished = subprocess.Popen(['true'])
        finished.wait()
        result = self.root/'result.txt'
        subprocess.run(app_update.helper_command('Linux', install, staged, result, pid=finished.pid), timeout=30)
        self.assertTrue((install/'CAN-Scope').exists())
        code, message = app_update.take_result(result)
        self.assertEqual(code, 'swap')
        self.assertIn('恢复原版本', message)

    def test_unknown_result_code(self):
        result = self.root/'result.txt'
        result.write_text('garbage')
        self.assertIn('未知', app_update.take_result(result)[1])

    def test_windows_helper_command(self):
        install = self.root/'CAN-Scope'
        staged = self.root/(app_update.STAGING_PREFIX + 'abc')/'CAN-Scope'
        argv = app_update.helper_command('Windows', install, staged, self.root/'r.txt', pid=42)
        try:
            self.assertEqual(argv[0], 'powershell.exe')
            self.assertIn('-ProcessId', argv)
            self.assertEqual(argv[argv.index('-Backup') + 1], str(self.root/(app_update.BACKUP_PREFIX + 'abc')))
            self.assertEqual(argv[argv.index('-Result') + 1], str(self.root/'r.txt'))
            script = Path(argv[argv.index('-File') + 1]).read_text(encoding='utf-8-sig')
            self.assertIn('Set-Location', script)
            self.assertEqual(script.count('Retry {'), 3)
        finally:
            Path(argv[argv.index('-File') + 1]).unlink()

    def test_source_run_has_no_install_folder(self):
        self.assertIsNone(app_update.installed_folder())


if __name__ == '__main__':
    unittest.main()
