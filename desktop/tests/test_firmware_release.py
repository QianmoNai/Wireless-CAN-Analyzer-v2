import hashlib
import http.client
import io
from pathlib import Path
import struct
import sys
import unittest
import urllib.error
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import app_update, firmware_release as fr  # noqa: E402

PREFIX = app_update.DOWNLOAD_PREFIX + 'v2.0.11/'
ZIP = 'CAN-Scope-v2-firmware-esp32c5-2.0.20.zip'


def image(version=b'2.0.20', build=b'new build'):
    data = bytearray(12304)
    data[0] = 0xe9
    data[12] = 23
    data[23] = 1
    struct.pack_into('<I', data, 32, 0xabcd5432)
    data[48:48 + len(version)] = version
    data[80:96] = b'can_scope_v2mini'
    data[176:208] = hashlib.sha256(build).digest()
    return bytes(data) + hashlib.sha256(data).digest()


def package(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def good_package(app=None):
    top = 'CAN-Scope-v2-firmware-esp32c5-2.0.20/'
    return package({top + 'can_scope_v2mini.bin': app or image(), top + 'bootloader/bootloader.bin': b'boot',
                    top + 'flash.sh': b'#!/bin/sh\n'})


def asset(name, size=10, prefix=PREFIX):
    return {'name': name, 'size': size, 'browser_download_url': prefix + name}


def release(*names, tag='v2.0.11', **extra):
    data = {'tag_name': tag, 'html_url': 'https://github.com/x/y/releases/tag/' + tag,
            'draft': False, 'prerelease': False,
            'assets': [asset(n, prefix=app_update.DOWNLOAD_PREFIX + tag + '/') for n in names]}
    data.update(extra)
    return data


class Response(io.BytesIO):
    def __init__(self, data, length=None):
        super().__init__(data)
        self.headers = {'Content-Length': str(len(data)) if length is None else length}


class Broken(Response):
    """The connection drops after the first chunk."""
    def read(self, size=-1):
        # A read for everything, or a later chunk, hits the dropped connection.
        if self.tell() or size is None or size < 0 or size > len(self.getvalue()):
            raise http.client.IncompleteRead(b'', 100)
        return super().read(10)


def opener_for(mapping):
    def opener(url, timeout, accept=None):
        value = mapping[url]
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, Response) else Response(value)
    return opener


class FindTests(unittest.TestCase):
    def test_picks_c5_zip_and_checksum(self):
        found = fr.find_firmware(release('CAN-Scope-Desktop-2.0.11-Linux-x64.tar.gz', ZIP, ZIP + '.sha256', 'SHA256SUMS'))
        self.assertEqual(found['version'], '2.0.20')
        self.assertEqual(found['name'], ZIP)
        self.assertTrue(found['checksum_url'].endswith(ZIP + '.sha256'))
        self.assertTrue(found['page'].startswith('https://github.com/'))

    def test_falls_back_to_sha256sums_and_requires_checksum(self):
        self.assertTrue(fr.find_firmware(release(ZIP, 'SHA256SUMS'))['checksum_url'].endswith('SHA256SUMS'))
        with self.assertRaises(fr.UpdateError):
            fr.find_firmware(release(ZIP))

    def test_ignores_drafts_prereleases_and_other_targets(self):
        self.assertIsNone(fr.find_firmware(release(ZIP, 'SHA256SUMS', draft=True)))
        self.assertIsNone(fr.find_firmware(release(ZIP, 'SHA256SUMS', prerelease=True)))
        self.assertIsNone(fr.find_firmware(release('CAN-Scope-v2-firmware-esp32s3-2.0.20.zip', 'SHA256SUMS')))

    def test_rejects_foreign_urls_and_oversize(self):
        foreign = release(ZIP, 'SHA256SUMS')
        foreign['assets'][0]['browser_download_url'] = 'https://example.com/' + ZIP
        with self.assertRaises(fr.UpdateError):
            fr.find_firmware(foreign)
        big = release(ZIP, 'SHA256SUMS')
        big['assets'][0]['size'] = fr.MAX_PACKAGE + 1
        with self.assertRaises(fr.UpdateError):
            fr.find_firmware(big)

    def test_list_is_newest_first_and_skips_releases_without_firmware(self):
        releases = [release('CAN-Scope-Desktop-2.0.12-Linux-x64.tar.gz', tag='v2.0.12'),
                    release(ZIP, 'SHA256SUMS', tag='v2.0.11'),
                    release('CAN-Scope-v2-firmware-esp32c5-2.0.21.zip', 'SHA256SUMS', tag='v2.0.13'),
                    release('CAN-Scope-v2-firmware-esp32c5-2.0.19.zip', tag='v2.0.10')]  # no checksum
        listed, skipped = fr.list_firmware(releases)
        self.assertEqual([item['version'] for item in listed], ['2.0.21', '2.0.20'])
        self.assertEqual([item['version'] for item in skipped], ['2.0.19'])
        with self.assertRaisesRegex(fr.UpdateError, '2.0.19'):
            fr.list_firmware([release('CAN-Scope-v2-firmware-esp32c5-2.0.19.zip')])
        with self.assertRaisesRegex(fr.UpdateError, '还没有'):
            fr.list_firmware([])
        with self.assertRaises(fr.UpdateError):
            fr.list_firmware({'message': 'Not Found'})


    def test_newer_release_without_checksum_is_reported_not_hidden(self):
        releases = [release(ZIP, tag='v2.0.11'),   # checksum files removed
                    release('CAN-Scope-v2-firmware-esp32c5-2.0.19.zip', 'SHA256SUMS', tag='v2.0.9'),
                    release('CAN-Scope-v2-firmware-esp32c5-2.0.18.zip', 'SHA256SUMS', tag='v2.0.5')]
        listed, skipped = fr.list_firmware(releases)
        self.assertEqual([item['version'] for item in listed], ['2.0.19', '2.0.18'])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]['version'], '2.0.20')
        self.assertIn('SHA-256', skipped[0]['message'])
        self.assertIn('v2.0.11', skipped[0]['message'])
        # The same version offered properly elsewhere is not reported as skipped.
        _, skipped = fr.list_firmware([release(ZIP, tag='v2.0.12'), release(ZIP, 'SHA256SUMS', tag='v2.0.11')])
        self.assertEqual(skipped, [])

class FetchTests(unittest.TestCase):
    def test_network_errors_become_messages(self):
        for error, text in ((urllib.error.URLError('offline'), '无法连接'),
                            (urllib.error.HTTPError(fr.RELEASES_API, 403, 'limited', {}, None), '受限'),
                            (urllib.error.HTTPError(fr.RELEASES_API, 500, 'oops', {}, None), '500')):
            with self.assertRaisesRegex(fr.UpdateError, text):
                fr.fetch_releases(opener=opener_for({fr.RELEASES_API: error}))
        with self.assertRaisesRegex(fr.UpdateError, '格式'):
            fr.fetch_releases(opener=opener_for({fr.RELEASES_API: b'not json'}))
        self.assertEqual(fr.fetch_releases(opener=opener_for({fr.RELEASES_API: b'[]'})), [])

    def test_fetch_image_checks_sha256_and_extracts(self):
        data = good_package()
        firmware = fr.find_firmware(release(ZIP, ZIP + '.sha256'))
        digest = hashlib.sha256(data).hexdigest()
        mapping = {firmware['url']: data, firmware['checksum_url']: f'{digest}  {ZIP}\n'.encode()}
        seen = []
        self.assertEqual(fr.fetch_image(firmware, progress=lambda d, t: seen.append((d, t)),
                                        opener=opener_for(mapping)), image())
        self.assertEqual(seen[-1], (len(data), len(data)))
        mapping[firmware['checksum_url']] = f'{"0" * 64}  {ZIP}\n'.encode()
        with self.assertRaisesRegex(fr.UpdateError, 'SHA-256'):
            fr.fetch_image(firmware, opener=opener_for(mapping))
        mapping[firmware['checksum_url']] = f'{digest}  other.zip\n'.encode()
        with self.assertRaises(fr.UpdateError):
            fr.fetch_image(firmware, opener=opener_for(mapping))

    def test_cancel_and_download_failure(self):
        data = good_package()
        firmware = fr.find_firmware(release(ZIP, ZIP + '.sha256'))
        digest = hashlib.sha256(data).hexdigest()
        with self.assertRaises(fr.Cancelled):
            fr.download(firmware, digest, cancelled=lambda: True, opener=opener_for({firmware['url']: data}))
        with self.assertRaisesRegex(fr.UpdateError, '下载固件失败'):
            fr.download(firmware, digest, opener=opener_for({firmware['url']: urllib.error.URLError('reset')}))


    def test_interrupted_or_malformed_transfers_have_chinese_messages(self):
        data = good_package()
        firmware = fr.find_firmware(release(ZIP, ZIP + '.sha256'))
        digest = hashlib.sha256(data).hexdigest()
        for response, text in ((Broken(data), '连接中断'), (Response(data, length='abc'), '长度异常'),
                               (Response(data, length='-5'), '长度异常')):
            with self.subTest(text), self.assertRaisesRegex(fr.UpdateError, text):
                fr.download(firmware, digest, opener=opener_for({firmware['url']: response}))
        with self.assertRaisesRegex(fr.UpdateError, '连接中断'):
            fr.fetch_checksum(firmware, opener=opener_for({firmware['checksum_url']: Broken(b'x' * 100)}))
        with self.assertRaisesRegex(fr.UpdateError, '连接中断'):
            fr.fetch_releases(opener=opener_for({fr.RELEASES_API: Broken(b'[' * 100)}))

class ExtractTests(unittest.TestCase):
    def test_valid_package(self):
        self.assertEqual(fr.extract_image(good_package(), '2.0.20'), image())
        self.assertEqual(fr.extract_image(package({'can_scope_v2mini.bin': image()})), image())

    def test_rejects_bad_packages(self):
        cases = {
            'missing': package({'x/other.bin': image()}),
            'two images': package({'a/can_scope_v2mini.bin': image(), 'b/can_scope_v2mini.bin': image()}),
            'too deep': package({'a/b/can_scope_v2mini.bin': image()}),
            'deeper copy': package({'pkg/can_scope_v2mini.bin': image(),
                                    'pkg/backup/can_scope_v2mini.bin': image(b'2.0.19', b'old')}),
            'case copy': package({'pkg/can_scope_v2mini.bin': image(), 'pkg/x/CAN_SCOPE_V2MINI.BIN': image()}),
            'not ota image': package({'a/can_scope_v2mini.bin': b'\0' * 4096}),
            'corrupt': b'PK\x03\x04 not really a zip',
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(fr.UpdateError):
                fr.extract_image(data)

    def test_version_mismatch(self):
        with self.assertRaisesRegex(fr.UpdateError, '镜像内版本'):
            fr.extract_image(good_package(image(version=b'2.0.19')), '2.0.20')

    def test_oversized_member(self):
        data = package({'a/can_scope_v2mini.bin': b'\0' * (fr.SLOT_SIZE + 1)})
        with self.assertRaisesRegex(fr.UpdateError, '分区'):
            fr.extract_image(data)


if __name__ == '__main__':
    unittest.main()
