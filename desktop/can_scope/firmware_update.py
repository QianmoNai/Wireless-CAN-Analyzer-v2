"""Wi-Fi OTA for the C5 v2mini. Only the native file picker supplies the image."""
import asyncio
import hashlib
import struct
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, asdict
from pathlib import Path

from .protocol import PORT
from .transports import LanTransport, LanApprovalError, expect_lan_ready

SLOT_SIZE = 0x1f0000
PREFIX_SIZE = 288
# Stay below the C5 TLS receive record limit (8192 bytes).
CHUNK_SIZE = 4096
VERIFY_SECONDS = 60
OTA_REJECTED = '设备拒绝镜像或写入失败，请检查分区和固件文件'


@dataclass
class OtaState:
    phase: str = 'preflight'
    commit_attempted: bool = False
    commit_acknowledged: bool = False
    old_build: str = ''
    target_build: str = ''
    observed_build: str = ''
    outcome: str = ''
    message: str = ''

    def finish(self, outcome, message):
        if not self.outcome:
            self.outcome, self.message = outcome, message
        return self.message

    def cancelled(self):
        return self.finish('unknown_after_commit' if self.commit_attempted else 'cancelled_before_commit',
            '已取消等待；启动切换结果未知，请重新扫描并核对固件构建' if self.commit_attempted else
            '已取消；本次未提交启动切换，请核对设备连接状态')

    def failed(self, exc):
        return self.finish('unknown_after_commit' if self.commit_attempted else
            'rejected' if isinstance(exc, (ValueError, LanApprovalError)) else 'failed_before_commit',
            ('启动切换结果未知，请重新扫描并核对固件构建：' if self.commit_attempted else
             '本次未提交启动切换：') + (str(exc) or type(exc).__name__))

    def payload(self):
        return dict(asdict(self), ok=self.outcome in ('already_current', 'verified'), busy=not bool(self.outcome))


def image_metadata(image):
    return dict(version=image[48:80].split(b'\0', 1)[0].decode('utf-8', errors='replace'),
                build=image[176:208].hex(), size=len(image))


def read_image(path):
    with Path(path).open('rb') as source:
        image = source.read(SLOT_SIZE + 1)
    return validate_image(image)


def validate_image(image):
    if type(image) is not bytes or not PREFIX_SIZE + 32 <= len(image) <= SLOT_SIZE:
        raise ValueError('镜像长度超出 v2mini 应用分区范围')
    if (image[0] != 0xE9 or image[12:14] != b'\x17\x00' or image[23] != 1 or
            image[32:36] != struct.pack('<I', 0xABCD5432) or
            image[80:112] != b'can_scope_v2mini'.ljust(32, b'\0')):
        raise ValueError('请选择支持 OTA 的 ESP32-C5 v2mini 应用镜像 can_scope_v2mini.bin')
    if hashlib.sha256(image[:-32]).digest() != image[-32:]:
        raise ValueError('应用镜像 SHA-256 校验失败')
    return image


@asynccontextmanager
async def session(saved):
    transport = LanTransport(None, None)
    try:
        reader = await transport.open_authenticated(saved['ip'], None, None,
                                                    PORT, saved.get('id'), b'OTA1')
        try:
            if await asyncio.wait_for(reader.readexactly(4), 5) != b'OTA1':
                raise ValueError('设备未接受 OTA 握手')
        except asyncio.IncompleteReadError as exc:
            raise ConnectionError('设备未接受 OTA 会话。旧版固件需先通过 USB 安装 OTA 版本。') from exc
        build = await asyncio.wait_for(reader.readexactly(32), 5)
        yield reader, transport.writer, build
    finally:
        closing = asyncio.create_task(transport.close())
        cancelled = False
        while not closing.done():
            try:
                await asyncio.shield(closing)
            except asyncio.CancelledError:
                cancelled = True
        closing.result()
        if cancelled:
            raise asyncio.CancelledError


async def expect(reader, code):
    if await asyncio.wait_for(reader.readexactly(4), 15) != code:
        raise ValueError(OTA_REJECTED)


async def install(saved, image, progress, state=None):
    state = state if state is not None else OtaState()
    try:
        return await _install(saved, image, progress, state)
    except asyncio.CancelledError:
        state.cancelled()
        raise
    except Exception as exc:
        state.failed(exc)
        raise


async def _install(saved, image, progress, state):
    validate_image(image)
    expected_build = image[176:208]
    state.target_build = expected_build.hex()
    state.phase = 'connect'
    async with session(saved) as (reader, writer, running):
        state.old_build = state.observed_build = running.hex()
        if running == expected_build:
            return state.finish('already_current', '设备已在运行所选固件')
        state.phase = 'upload'
        writer.write(struct.pack('<I', len(image)) + hashlib.sha256(image).digest() + image[:PREFIX_SIZE])
        await asyncio.wait_for(writer.drain(), 10)
        await expect_lan_ready(reader, b'SEND', 15, OTA_REJECTED)
        for start in range(PREFIX_SIZE, len(image), CHUNK_SIZE):
            chunk = image[start:start + CHUNK_SIZE]
            writer.write(chunk)
            await asyncio.wait_for(writer.drain(), 10)
            progress(f'正在传输固件 {(start + len(chunk)) * 100 // len(image)}%')
        state.phase = 'validate'
        await expect(reader, b'GOOD')
        progress('镜像已校验，准备提交启动切换')
        state.phase = 'commit'
        # A write can reach the peer even when drain/receipt fails or is cancelled.
        state.commit_attempted = True
        writer.write(b'BOOT')
        try:
            await asyncio.wait_for(writer.drain(), 5)
            await expect(reader, b'BOOT')
            state.commit_acknowledged = True
        except (OSError, asyncio.IncompleteReadError, TimeoutError):
            pass

    state.phase = 'verify'
    state.observed_build = ''
    progress('已确认启动切换，正在核对设备构建' if state.commit_acknowledged else
             '已尝试启动切换但未收到完整确认，正在核对设备构建')
    deadline = time.monotonic() + VERIFY_SECONDS
    while time.monotonic() < deadline:
        await asyncio.sleep(1)
        try:
            # Only the saved address: no automatic discovery or BOOT retry.
            async with session(saved) as (_, __, running):
                state.observed_build = running.hex()
                if running == expected_build:
                    return state.finish('verified', '升级完成，已通过 Wi-Fi 核对重启后的完整固件构建标识')
        except (OSError, asyncio.IncompleteReadError, TimeoutError, ValueError, LanApprovalError):
            continue
    if state.observed_build == state.old_build:
        return state.finish('unverified_old_build',
            '未确认升级：观察到旧构建，可能未切换或已回退；请重新扫描并核对固件构建')
    return state.finish('unknown_after_commit',
        '启动切换后结果未知，请重新扫描并核对设备地址和完整固件构建')
