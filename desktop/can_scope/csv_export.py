"""Bounded CAN history export, shared by the Qt dialog and offline checks."""
import json
import csv
import os
from pathlib import Path
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

MAX_ROWS = 20000
MAX_BRIDGE_PAYLOAD = 4_000_000
HEADER = ['kind', 'channel', 'CAN_ID', 'EXT', 'RTR', 'FD', 'BRS', 'ESI', 'DLC', 'data', 'receivedAt', 'token']


def rows(payload):
    if type(payload) is str:
        if len(payload) > MAX_BRIDGE_PAYLOAD:
            raise ValueError('CAN 导出数据过大')
        value = json.loads(payload)
    else:
        value = payload
    compact = type(value) is dict
    if compact:
        if (set(value) != {'format', 'version', 'rows'} or value['format'] != 'can-scope-csv'
                or type(value['version']) is not int or value['version'] != 1):
            raise ValueError('CAN 导出格式版本无效')
        value = value['rows']
    if type(value) is not list or len(value) > MAX_ROWS:
        raise ValueError('CAN 导出最多 20000 条报文')
    result = []
    for frame in value:
        if compact:
            if type(frame) is not list or len(frame) != 12:
                raise ValueError('CAN 导出紧凑行无效')
            frame = dict(zip(('kind','channel','id','ext','rtr','fd','brs','esi','dlc','data','receivedAt','seq'), frame))
            for flag in ('ext', 'rtr', 'fd', 'brs', 'esi'):
                if type(frame[flag]) is not int or frame[flag] not in (0, 1):
                    raise ValueError('CAN 导出紧凑标志无效')
                frame[flag] = bool(frame[flag])
            data = frame['data']
            if type(data) is not str or len(data) > 128 or not re.fullmatch(r'(?:[0-9a-fA-F]{2})*', data):
                raise ValueError('CAN 导出 HEX 无效')
            frame['data'] = list(bytes.fromhex(data))
        if type(frame) is not dict:
            raise ValueError('CAN 导出报文无效')
        def integer(name, low, high, default=None):
            number = frame.get(name, default)
            if type(number) is not int or not low <= number <= high:
                raise ValueError('CAN 导出字段无效：'+name)
            return number
        kind = integer('kind', 1, 0x1e)
        channel = '' if 'channel' in frame and frame['channel'] is None else integer('channel', 1, 2, 1)
        fd = frame.get('fd', False); brs = frame.get('brs', False); esi = frame.get('esi', False)
        if type(fd) is not bool or type(brs) is not bool or type(esi) is not bool:
            raise ValueError('CAN FD 标志无效')
        ext, rtr = frame.get('ext'), frame.get('rtr')
        if type(ext) is not bool or type(rtr) is not bool:
            raise ValueError('CAN 导出帧类型无效')
        if (fd and rtr) or (not fd and (brs or esi)):
            raise ValueError('CAN 导出标志组合无效')
        identifier = integer('id', 0, 0x1fffffff if ext else 0x7ff)
        dlc = integer('dlc', 0, 15 if fd else 8)
        lengths = (0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64)
        expected = lengths[dlc] if fd else dlc
        data = frame.get('data')
        if (type(data) is not list or len(data) != (0 if rtr else expected)
                or any(type(byte) is not int or not 0 <= byte <= 255 for byte in data)):
            raise ValueError('CAN 导出数据字节无效')
        result.append([kind, channel, hex(identifier), int(ext), int(rtr), int(fd), int(brs), int(esi), dlc,
                       ' '.join(f'{byte:02X}' for byte in data),
                       integer('receivedAt', 0, 2**53-1, 0),
                       integer('seq', 0, 0xffffffff, 0)])
    return result


def write_atomic(path, payload):
    """Validate before touching the destination; failed writes retain the old file."""
    value = rows(payload)
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', newline='', encoding='utf-8-sig',
                                         dir=path.parent, prefix='.'+path.name+'-', delete=False) as stream:
            temporary = stream.name
            writer = csv.writer(stream)
            writer.writerow(HEADER)
            writer.writerows(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


class ExportWorker:
    """One active export, no pending queue. Close suppresses late UI callbacks."""
    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='CAN CSV')
        self._lock = threading.Lock()
        self._active = False
        self._closed = False

    @property
    def busy(self):
        with self._lock:
            return self._closed or self._active

    def submit(self, path, payload, completed):
        with self._lock:
            if self._closed or self._active:
                raise ValueError('CSV 导出正在进行或窗口已关闭')
            self._active = True
            try:
                future = self._pool.submit(write_atomic, path, payload)
            except BaseException:
                self._active = False
                raise
        def done(future):
            try:
                future.result()
                error = ''
            except Exception as exc:
                error = str(exc)
            with self._lock:
                self._active = False
                if not self._closed:
                    completed(str(path), error)
        future.add_done_callback(done)
        return future

    def close(self):
        with self._lock:
            self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)
