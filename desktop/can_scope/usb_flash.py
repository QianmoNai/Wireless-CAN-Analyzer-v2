"""Wired USB flashing of the v2mini application image through the ESP32-C5 ROM.

The application firmware has no USB upgrade command, so this path does not
depend on it: esptool resets the native USB Serial/JTAG port into the ROM
download mode, reads the partition table on the device, writes the validated
application image to the first boot slot (factory, else ota_0) and erases
otadata so the bootloader starts that slot. esptool verifies the written
region by MD5 before the chip is reset. Only images that pass the same
``firmware_update.validate_image`` check as Wi-Fi OTA are accepted.
"""
import asyncio
import hashlib
import struct
import threading

from .firmware_update import OtaState, validate_image

PARTITION_TABLE = 0x8000
PARTITION_TABLE_SIZE = 0xc00
SECTOR = 0x1000
APP_ALIGN = 0x10000
OTADATA_SIZE = 0x2000
# The C5 v2mini has 4 MB flash; nothing may be written beyond 16 MB.
FLASH_LIMIT = 0x1000000
# Native USB Serial/JTAG ignores the baud rate; keep the ROM default.
BAUD = 115200
_lock = threading.Lock()


class UsbFlashState(OtaState):
    """OTA-compatible result payload with wired-flash wording."""

    def written(self):
        return self.phase in ('upload', 'commit', 'verify')

    def cancelled(self):
        return self.finish('cancelled_before_commit' if not self.written() else 'unknown_after_commit',
            '已取消；本次未写入设备' if not self.written() else
            '已取消等待；USB 写入结果未知，请保持连接后重新拖入固件')

    def failed(self, exc):
        detail = str(exc) or type(exc).__name__
        if not self.written():
            return self.finish('rejected' if isinstance(exc, ValueError) else 'failed_before_commit',
                               '本次未写入设备：' + detail)
        return self.finish('unknown_after_commit',
            'USB 烧录未完成，设备可能无法正常启动；请保持 USB 连接后重新拖入固件：' + detail)

    def payload(self):
        return dict(super().payload(), route='usb')


class CancelledBeforeWrite(Exception):
    """The request was cancelled before anything was written to flash."""


def parse_partitions(table):
    """Return (label, type, subtype, offset, size, flags) entries of an MD5-checked table.

    ESP-IDF appends an MD5 entry (0xEBEB, 14 x 0xFF, MD5 of all preceding
    entries). A table without it, or with a mismatch, is not trusted.
    """
    entries = []
    for start in range(0, len(table) - 31, 32):
        entry = table[start:start + 32]
        if entry[:2] == b'\xeb\xeb':
            if entry[2:16] != b'\xff' * 14 or hashlib.md5(table[:start]).digest() != entry[16:]:
                raise ValueError('设备分区表 MD5 校验失败，已停止烧录')
            return entries
        if entry[:2] != b'\xaa\x50':
            break
        kind, subtype, offset, size = struct.unpack_from('<BBII', entry, 2)
        label = entry[12:28].split(b'\0', 1)[0].decode('ascii', errors='replace')
        flags = struct.unpack_from('<I', entry, 28)[0]
        entries.append((label, kind, subtype, offset, size, flags))
    if not entries:
        raise ValueError('未在设备上读到有效分区表，请先按 docs/OTA.md 完整烧录一次')
    raise ValueError('设备分区表缺少 MD5 校验项，已停止烧录')


def plan(table, image_size):
    """Choose the boot slot and the otadata region from the device's table.

    Every write or erase range must lie after the partition table, inside a
    declared partition, and partitions may not overlap one another.
    """
    entries = parse_partitions(table)
    if any(flags & 1 for *_, flags in entries):
        raise ValueError('设备启用了加密分区，不支持通过 USB 拖入镜像烧录')
    spans = sorted((offset, offset + size, label) for label, _, _, offset, size, _ in entries)
    for offset, end, label in spans:
        if offset < PARTITION_TABLE + SECTOR or end <= offset or end > FLASH_LIMIT:
            raise ValueError(f'设备分区 {label} 地址范围异常，已停止烧录')
    for (_, end, first), (offset, _, second) in zip(spans, spans[1:]):
        if offset < end:
            raise ValueError(f'设备分区 {first} 与 {second} 重叠，已停止烧录')
    apps = {}
    for label, kind, subtype, offset, size, _ in entries:
        if kind == 0 and subtype in (0x00, 0x10):
            if subtype in apps:
                raise ValueError(f'设备分区表含重复的 {"factory" if subtype == 0 else "ota_0"} 分区，已停止烧录')
            apps[subtype] = (label, offset, size)
    target = apps.get(0x00) or apps.get(0x10)
    if target is None:
        raise ValueError('设备分区表中没有 factory 或 ota_0 应用分区')
    label, offset, size = target
    if offset % APP_ALIGN or size % SECTOR:
        raise ValueError(f'设备 {label} 分区未按 64 KiB 地址 / 4 KiB 大小对齐，已停止烧录')
    if image_size > size:
        raise ValueError(f'镜像 {image_size} 字节超过设备 {label} 分区 {size} 字节')
    otadata = [(o, s) for _, kind, subtype, o, s, _ in entries if kind == 1 and subtype == 0]
    if len(otadata) > 1:
        raise ValueError('设备分区表含多个 otadata 分区，已停止烧录')
    otadata = otadata[0] if otadata else None
    if otadata and (otadata[0] % SECTOR or otadata[1] != OTADATA_SIZE):
        raise ValueError('设备 otadata 分区不是两个对齐扇区，已停止烧录')
    return dict(label=label, offset=offset, size=size, otadata=otadata)


def _logger(progress):
    from esptool.logger import TemplateLogger

    class ProgressLogger(TemplateLogger):
        # esptool reports read and write progress through the same hook.
        stage_name = ''
        last = -1

        def print(self, *args, **kwargs):
            pass

        def note(self, message):
            pass

        def warning(self, message):
            pass

        def error(self, message):
            pass

        def stage(self, finish=False):
            pass

        def set_verbosity(self, verbosity):
            pass

        def progress_bar(self, cur_iter, total_iters, prefix='', suffix='', bar_length=30):
            if self.stage_name and total_iters:
                percent = min(100, cur_iter * 100 // total_iters)
                if percent != self.last:
                    self.last = percent
                    progress(f'{self.stage_name} {percent}%')

    return ProgressLogger()


def flash(port, image, progress, state=None, cancel=None):
    """Blocking: flash ``image`` over the native USB port. Run in a thread.

    ``cancel`` (a threading.Event) stops the job while it waits for another
    channel's flash or before the first flash write; once writing has begun
    the job always runs to a defined end.
    """
    state = state if state is not None else UsbFlashState()
    cancel = cancel if cancel is not None else threading.Event()
    validate_image(image)
    state.target_build = image[176:208].hex()
    def check():
        if cancel.is_set():
            raise CancelledBeforeWrite()
    while not _lock.acquire(timeout=.1):
        check()
    try:
        check()
        return _flash_locked(port, image, progress, state, check)
    finally:
        _lock.release()


def _flash_locked(port, image, progress, state, check):
    from esptool import cmds
    from esptool.logger import log
    from esp_pylib.logger import EspLog
    logger = _logger(progress)
    previous = EspLog.instance
    log.set_logger(logger)
    try:
        state.phase = 'connect'
        progress('正在让设备进入 ROM 下载模式')
        with cmds.detect_chip(port, BAUD, 'default-reset') as esp:
            check()
            if esp.CHIP_NAME != 'ESP32-C5':
                raise ValueError(f'检测到 {esp.CHIP_NAME}，此镜像只适用于 ESP32-C5 v2mini')
            esp = cmds.run_stub(esp)
            cmds.attach_flash(esp)
            state.phase = 'preflight'
            table = cmds.read_flash(esp, PARTITION_TABLE, PARTITION_TABLE_SIZE, no_progress=True)
            layout = plan(table, len(image))
            check()
            state.phase = 'upload'
            logger.stage_name, logger.last = f'正在写入 {layout["label"]}', -1
            # The image's own SHA-256 covers its header: never let esptool
            # rewrite flash mode, frequency or size for an app image.
            cmds.write_flash(esp, [(layout['offset'], image)], 'keep', 'keep', 'keep')
            logger.stage_name = ''
            state.phase = 'commit'
            state.commit_attempted = True
            if layout['otadata']:
                progress('已校验写入内容，正在清除启动选择')
                cmds.erase_region(esp, *layout['otadata'])
            state.commit_acknowledged = True
            progress('写入完成，正在重启设备')
            cmds.reset_chip(esp, 'hard-reset')
        state.phase = 'verify'
        return state.finish('verified', f'USB 烧录完成：已写入 {layout["label"]} 并通过 MD5 校验，设备已重启')
    finally:
        EspLog.instance = previous


async def install(port, image, progress, state=None):
    """Run ``flash``; cancellation stops it only before the first write.

    Once a write has begun, cancellation waits for the thread so the port is
    never released mid-sector, and the real outcome is kept.
    """
    state = state if state is not None else UsbFlashState()
    loop = asyncio.get_running_loop()
    cancel = threading.Event()
    def report(message):
        loop.call_soon_threadsafe(progress, message)
    pending = asyncio.create_task(asyncio.to_thread(flash, port, image, report, state, cancel))
    cancelled = told = False
    while True:
        try:
            await asyncio.shield(pending)
            break
        except asyncio.CancelledError:
            cancelled = True
            cancel.set()
            if pending.done():
                break
            if state.written() and not told:
                told = True
                progress('正在完成已开始的 USB 写入，请勿拔线')
        except CancelledBeforeWrite:
            break
        except Exception as exc:
            state.failed(exc)
            if not cancelled:
                raise
            break
    if cancelled and pending.done() and not pending.cancelled():
        exc = pending.exception()  # also marks a late failure as retrieved
        if exc is not None and not isinstance(exc, CancelledBeforeWrite):
            state.failed(exc)
    if cancelled:
        state.cancelled()
        raise asyncio.CancelledError
    return state.message


def flasher_available():
    """Packaging self-check: the C5 target and its stub flasher load offline."""
    try:
        from esptool.loader import StubFlasher
        from esptool.targets import CHIP_DEFS
        return bool(StubFlasher(CHIP_DEFS['esp32c5']).text)
    except Exception:
        return False
