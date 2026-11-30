"""Exercise direct Wi-Fi connections and OTA across the reboot boundary."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import os
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import firmware_update as ota
from can_scope.transports import LanApprovalError, expect_lan_ready


def test_image():
    data = bytearray(12304)
    data[0] = 0xe9
    data[12] = 23
    data[23] = 1
    struct.pack_into('<I', data, 32, 0xabcd5432)
    data[80:96] = b'can_scope_v2mini'
    data[176:208] = hashlib.sha256(b'new build').digest()
    return bytes(data) + hashlib.sha256(data).digest()


class ImageTests(unittest.TestCase):
    def test_image_checks_before_connecting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'app.bin'
            data = test_image()
            path.write_bytes(data)
            self.assertEqual(ota.read_image(path), data)
            for offset in (0, 12, 32, 80, -1):
                damaged = bytearray(data)
                damaged[offset] ^= 1
                path.write_bytes(damaged)
                with self.assertRaises(ValueError):
                    ota.read_image(path)


class GreetingTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_greetings(self):
        for code in (b'OK01', b'SEND'):
            reader = asyncio.StreamReader()
            approval = Mock()
            for byte in code + b'next':
                reader.feed_data(bytes([byte]))
            await expect_lan_ready(reader, code, 5, 'rejected', approval_pending=approval)
            approval.assert_not_called()
            self.assertEqual(await reader.readexactly(4), b'next')

    async def test_legacy_wait_is_rejected_without_waiting_for_approval(self):
        for answer in (b'WAIT', b'FAIL', TimeoutError(), ConnectionResetError(),
                       asyncio.IncompleteReadError(b'O', 4)):
            with self.subTest(answer=answer):
                approval = Mock()
                reader = Mock(readexactly=AsyncMock(side_effect=[b'WAIT', answer]))
                with self.assertRaises(LanApprovalError):
                    await expect_lan_ready(reader, b'OK01', 5, 'rejected', approval_pending=approval)
                self.assertEqual(reader.readexactly.await_count, 1)
                approval.assert_not_called()

    async def test_ota_sends_body_directly_after_image_prefix(self):
        image = test_image()
        sessions = []
        writer = Mock(drain=AsyncMock())
        notices = []

        @asynccontextmanager
        async def session(_):
            reader = asyncio.StreamReader()
            sessions.append(reader)
            if len(sessions) == 1:
                reader.feed_data(b'SENDGOODBOOT')
                yield reader, writer, bytes(32)
            else:
                yield reader, writer, image[176:208]

        def progress(message):
            if 'K1' in message:
                self.assertEqual(writer.write.call_count, 1)
            notices.append(message)

        with patch.object(ota, 'session', session), patch.object(ota.asyncio, 'sleep', AsyncMock()):
            result = await ota.install({}, image, progress)
        self.assertIn('升级完成', result)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sum('K1' in message for message in notices), 0)
        writes = [call.args[0] for call in writer.write.call_args_list]
        self.assertEqual(writes[0][36:], image[:ota.PREFIX_SIZE])
        self.assertEqual(b''.join(writes[1:-1]), image[ota.PREFIX_SIZE:])
        self.assertEqual(writes[-1], b'BOOT')

    async def test_ota_disconnect_after_wait_never_sends_image_body(self):
        image = test_image()
        reader = asyncio.StreamReader()
        reader.feed_data(b'WAIT')
        reader.feed_eof()
        writer = Mock(drain=AsyncMock())

        @asynccontextmanager
        async def session(_):
            yield reader, writer, bytes(32)

        with patch.object(ota, 'session', Mock(side_effect=session)) as opened:
            with self.assertRaises(LanApprovalError):
                await ota.install({}, image, lambda _: None)
            opened.assert_called_once_with({})
        self.assertEqual(writer.write.call_count, 1)
        self.assertEqual(writer.write.call_args.args[0][36:], image[:ota.PREFIX_SIZE])


@unittest.skipUnless(shutil.which('openssl') and not os.getenv('CAN_TEST_NO_KEY_FILES'),
                     'requires OpenSSL for a temporary TLS server certificate')
class TransferTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        directory = Path(self.directory.name)
        cert, key = directory/'cert.pem', directory/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=ota-test','-keyout',str(key),'-out',str(cert)],
                       check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        self.image = test_image()
        self.running = bytes(32)
        self.uploads = 0
        self.commits = 0
        self.reject = False
        self.server = await asyncio.start_server(self.peer, '127.0.0.1', 0, ssl=ctx)
        self.saved = dict(ip='127.0.0.1', id=None, token='12'*32,
                          fp=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest())
        self.port = patch.object(ota, 'PORT', self.server.sockets[0].getsockname()[1])
        self.port.start()

    async def asyncTearDown(self):
        self.port.stop()
        self.server.close()
        await self.server.wait_closed()
        self.directory.cleanup()

    async def peer(self, r, w):
        try:
            auth = await r.readexactly(36)
            if auth != b'OTA1' + bytes(32):
                return
            w.write(b'OTA1' + self.running)
            await w.drain()
            header = await r.readexactly(36)
            length, = struct.unpack('<I', header[:4])
            prefix = await r.readexactly(ota.PREFIX_SIZE)
            w.write(b'SEND')
            body = prefix + await r.readexactly(length - len(prefix))
            self.uploads += 1
            if self.reject or body != self.image or hashlib.sha256(body).digest() != header[4:]:
                w.write(b'FAIL')
                return
            w.write(b'GOOD')
            if await r.readexactly(4) == b'BOOT':
                self.commits += 1
                self.running = self.image[176:208]
                # Simulate a reboot which loses the final receipt.
        except asyncio.IncompleteReadError:
            pass
        finally:
            w.close()
            await w.wait_closed()

    async def test_commit_once_and_verify_running_build(self):
        await ota.install(self.saved, self.image, lambda message: None)
        await ota.install(self.saved, self.image, lambda message: None)
        self.assertEqual((self.uploads,self.commits),(1,1))

    async def test_rejected_upload_keeps_old_build(self):
        self.reject = True
        with self.assertRaises(ValueError):
            await ota.install(self.saved, self.image, lambda message: None)
        self.assertEqual((self.uploads,self.commits,self.running),(1,0,bytes(32)))
