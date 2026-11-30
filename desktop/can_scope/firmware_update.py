"""Wi-Fi OTA for the C5 v2mini. Only the native file picker supplies the image."""
import asyncio
import hashlib
import struct
import time
from contextlib import asynccontextmanager
from pathlib import Path

from .protocol import PORT
from .transports import LanTransport, expect_lan_ready

SLOT_SIZE = 0x1f0000
PREFIX_SIZE = 288
# Stay below the C5 TLS receive record limit (8192 bytes).
CHUNK_SIZE = 4096
OTA_REJECTED = '设备拒绝镜像或写入失败，请检查分区和固件文件'


def read_image(path):
    with Path(path).open('rb') as source:
        image = source.read(SLOT_SIZE + 1)
    if not PREFIX_SIZE + 32 <= len(image) <= SLOT_SIZE:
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
        await transport.close()


async def expect(reader, code):
    if await asyncio.wait_for(reader.readexactly(4), 15) != code:
        raise ValueError(OTA_REJECTED)


async def install(saved, image, progress):
    expected_build = image[176:208]
    async with session(saved) as (reader, writer, running):
        if running == expected_build:
            return '设备已在运行所选固件'
        writer.write(struct.pack('<I', len(image)) + hashlib.sha256(image).digest() + image[:PREFIX_SIZE])
        await asyncio.wait_for(writer.drain(), 10)
        await expect_lan_ready(reader, b'SEND', 15, OTA_REJECTED)
        for start in range(PREFIX_SIZE, len(image), CHUNK_SIZE):
            chunk = image[start:start + CHUNK_SIZE]
            writer.write(chunk)
            await asyncio.wait_for(writer.drain(), 10)
            progress(f'正在传输固件 {(start + len(chunk)) * 100 // len(image)}%')
        await expect(reader, b'GOOD')
        progress('镜像已校验，等待设备重启')
        writer.write(b'BOOT')
        try:
            await asyncio.wait_for(writer.drain(), 5)
            await expect(reader, b'BOOT')
        except (OSError, asyncio.IncompleteReadError, TimeoutError):
            # The device can reboot before the receipt reaches the client.
            pass

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        await asyncio.sleep(1)
        try:
            async with session(saved) as (_, __, running):
                if running == expected_build:
                    return '升级完成，已通过 Wi-Fi 核对重启后的固件构建标识'
        except (OSError, asyncio.IncompleteReadError, TimeoutError):
            continue
    raise ConnectionError('未确认设备运行新固件，请检查设备网络、地址和启动状态')
