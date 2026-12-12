"""Wire encoding shared by the desktop transports; no GUI dependencies."""
import ipaddress
import re
import struct

class WriteRefused(Exception):
    """A gated transport write was refused under the transport's own lock,
    before any byte reached the link: the frame was definitely not sent."""


SERVICE = 'c0de0001-1212-efde-1523-785feabcd123'
WRITE = 'c0de0002-1212-efde-1523-785feabcd123'
NOTIFY = 'c0de0003-1212-efde-1523-785feabcd123'
BATCH_NOTIFY = 'c0de0006-1212-efde-1523-785feabcd123'
COMPACT_NOTIFY = 'c0de0007-1212-efde-1523-785feabcd123'
NETWORK = 'c0de0004-1212-efde-1523-785feabcd123'
PORT = 32323
UART_BAUDRATES = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
SETTINGS_COMMAND = 0x19
SETTINGS_EVENT = 22
BLE_PAIR_COMMAND = 0x1f
BLE_PAIR_EVENT = 25
# Classic packets keep the old low two flag bits.  v2 FD packets use a
# fragmentation envelope because the BLE/CUSB wire unit remains 20 bytes.
FRAME_CHANNEL_SHIFT = 5
FRAME_CHANNEL_MASK = 0x60
CAN_FD_COMMAND = 0x1e
# Type 3 byte2 bits 6+7: the device dropped a queued frame before it reached
# the bus (motor-guard stop or switch to UART). No real failure sets both.
TX_CANCELLED_FLAGS = 0xc0
TX_CANCELLED_STATUS = '已取消：设备在电机停机或切换 UART 时清空了发送队列，此帧未发送到总线'
CAN_FD_EVENT = 0x1d
CAN_FD_LENGTHS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
CAN_FD_MAX_DATA = 64


def u32(p, offset):
    return struct.unpack_from('<I', p, offset)[0]


def tx_cancelled(p):
    """A type 3 completion for a frame the device cancelled before sending."""
    return (p[2] & 0xfc) == TX_CANCELLED_FLAGS


def packet(kind, a=0, b=0, x=0, y=0, z=0, token=0):
    return struct.pack('<BBBBIIII', 1, kind, a, b, x, y, z, token)


def device_settings_command(network=None, data=None, baud=None, token=1):
    """None leaves a field unchanged; no fields queries the current settings."""
    if type(token) is not int or not 1 <= token <= 0xffffffff:
        raise ValueError('设置 token 须为非零 32 位整数')
    for value, allowed, label in ((network, range(5), '通信模式'), (data, (0, 1), '数据选择'),
                                  (baud, UART_BAUDRATES, 'UART 波特率')):
        if value is not None and (type(value) is not int or value not in allowed):
            raise ValueError('无效'+label)
    mask = int(network is not None) | (int(data is not None) << 1) | (int(baud is not None) << 2)
    return struct.pack('<BBBBBBHIII', 1, SETTINGS_COMMAND, int(bool(mask)), mask,
                       network or 0, data or 0, 0, baud or 0, 0, token)


def device_settings_status(p):
    if (len(p) != 20 or p[:2] != bytes((1, SETTINGS_EVENT)) or p[2] > 2
            or p[3] > 4 or p[4] > 1 or any(p[5:8]) or any(p[12:16])
            or u32(p, 8) not in UART_BAUDRATES or not u32(p, 16)):
        raise ValueError('设备设置响应无效')
    return dict(status=p[2], network=p[3], data=p[4], baud=u32(p, 8), token=u32(p, 16))


def ble_pairing_command(operation, token=1):
    if type(operation) is not int or operation not in (1, 2, 3, 4):
        raise ValueError('无效蓝牙授权操作')
    if type(token) is not int or not 1 <= token <= 0xffffffff:
        raise ValueError('蓝牙授权 token 须为非零 32 位整数')
    return struct.pack('<BBBBIIII', 1, BLE_PAIR_COMMAND, operation, 0, 0, 0, 0, token)


def ble_pairing_status(p):
    if (len(p) != 20 or p[:2] != bytes((1, BLE_PAIR_EVENT)) or p[2] > 0x13 or
            p[3] > 1 or any(p[12:16]) or not u32(p, 16)):
        raise ValueError('蓝牙授权响应无效')
    return dict(status=p[2], active=bool(p[3]), passkey=u32(p, 4), remaining=u32(p, 8), token=u32(p, 16))


def ipv4(value):
    return str(ipaddress.IPv4Address(value))


def secret(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-fA-F]{64}', value):
        raise ValueError('缺少有效的设备凭据，请先通过蓝牙读取网络状态')
    return bytes.fromhex(value)


def can_command(identifier, data, extended=False, remote=False, dlc=None, token=1, channel=1,
                fd=False, brs=False, esi=False):
    if type(identifier) is not int or not 0 <= identifier <= (0x1fffffff if extended else 0x7ff):
        raise ValueError('CAN ID 超出所选帧类型的范围')
    if type(channel) is not int or channel not in (1, 2):
        raise ValueError('CAN 通道必须为 1 或 2')
    data = bytes(data)
    if fd:
        return can_fd_packets(identifier, data, extended=extended, remote=remote, dlc=dlc,
                              token=token, channel=channel, brs=brs, esi=esi)
    dlc = len(data) if dlc is None else dlc
    if type(dlc) is not int or not 0 <= dlc <= 8 or len(data) > 8:
        raise ValueError('经典 CAN DLC 必须为 0–8')
    if (remote and data) or (not remote and dlc != len(data)):
        raise ValueError('数据长度与 DLC 不一致；远程帧不能携带数据')
    flags = int(extended) | (int(remote) << 1) | ((channel - 1) << FRAME_CHANNEL_SHIFT)
    p = bytearray(packet(0x10, flags, dlc, identifier, token=token))
    p[8:8+len(data)] = data
    return bytes(p)


def can_fd_packets(identifier, data, extended=False, remote=False, dlc=None, token=1,
                   channel=1, brs=True, esi=False, command=True):
    """Encode a CAN-FD frame as bounded 20-byte packets.

    Bytes 8..15 carry fragment metadata and four payload bytes; bytes 16..19
    carry the request token.  This keeps every existing transport and its
    session/CRC framing unchanged while allowing all 16 legal FD DLC values.
    """
    if type(identifier) is not int or not 0 <= identifier <= (0x1fffffff if extended else 0x7ff):
        raise ValueError('CAN ID 超出所选帧类型的范围')
    if type(channel) is not int or channel not in (1, 2):
        raise ValueError('CAN 通道必须为 1 或 2')
    if type(token) is not int or not 1 <= token <= 0xffffffff:
        raise ValueError('CAN FD token 必须为非零 32 位整数')
    if remote:
        if data or dlc not in (None, 0):
            raise ValueError('CAN FD 远程帧不能携带数据')
        dlc = 0
    else:
        if len(data) > CAN_FD_MAX_DATA:
            raise ValueError('CAN FD 数据最多 64 字节')
        dlc = CAN_FD_LENGTHS.index(len(data)) if dlc is None else dlc
        if type(dlc) is not int or not 0 <= dlc < len(CAN_FD_LENGTHS) or len(data) != CAN_FD_LENGTHS[dlc]:
            raise ValueError('CAN FD DLC 必须映射到 0/1..8/12/16/20/24/32/48/64 字节')
    if type(brs) is not bool or type(esi) is not bool:
        raise ValueError('BRS/ESI 必须为布尔值')
    flags = int(extended) | (int(remote) << 1) | (1 << 2) | (int(brs) << 3) | (int(esi) << 4)
    flags |= (channel - 1) << FRAME_CHANNEL_SHIFT
    payload = bytes(data)
    count = max(1, (len(payload) + 3) // 4)
    result = []
    kind = CAN_FD_COMMAND if command else CAN_FD_EVENT
    for index in range(count):
        p = bytearray(packet(kind, flags, dlc, identifier, token=token))
        p[8] = index
        p[9] = count
        p[10] = len(payload)
        p[11] = channel
        p[12:16] = payload[index * 4:index * 4 + 4].ljust(4, b'\0')
        result.append(bytes(p))
    return result


def decode_can_fd_fragment(p):
    if type(p) is not bytes or len(p) != 20 or p[0] != 1 or p[1] not in (CAN_FD_COMMAND, CAN_FD_EVENT):
        raise ValueError('CAN FD 分片格式错误')
    flags, dlc, identifier = p[2], p[3], u32(p, 4)
    if not flags & 4 or (p[1] == CAN_FD_COMMAND and flags & 0xc0) or p[8] >= p[9] or not 1 <= p[9] <= 16 or p[10] > 64:
        raise ValueError('CAN FD 分片字段无效')
    if dlc >= len(CAN_FD_LENGTHS) or CAN_FD_LENGTHS[dlc] != p[10] or p[11] not in (1, 2):
        raise ValueError('CAN FD DLC/长度无效')
    if identifier > (0x1fffffff if flags & 1 else 0x7ff):
        raise ValueError('CAN FD ID 无效')
    return {'kind': p[1], 'flags': flags, 'ext': bool(flags & 1), 'rtr': bool(flags & 2),
            'fd': True, 'brs': bool(flags & 8), 'esi': bool(flags & 16),
            'channel': p[11], 'dlc': dlc, 'id': identifier, 'index': p[8],
            'count': p[9], 'length': p[10], 'data': bytes(p[12:16]), 'token': u32(p, 16)}


def setting_command(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-fA-F]{40}', value):
        raise ValueError('设置报文格式错误')
    p = bytes.fromhex(value)
    if p[0] != 1:
        raise ValueError('不支持的协议版本')
    if p[1] == 0x19 and u32(p, 16) and p[6:8] == bytes(2) and p[12:16] == bytes(4):
        # Remote settings share the firmware's strict unused-field rules.
        if p[2] == 0 and not any(p[3:16]):
            return p
        mask = p[3]
        # Hosts may only change CAN/UART selection (2) and UART baud (4);
        # the network-mode bit (1) is left to the device itself.
        if p[2] == 1 and mask in (2, 4, 6):
            network = p[4] == 0
            data = p[5] <= 1 if mask & 2 else p[5] == 0
            baud = u32(p, 8) in (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600) if mask & 4 else u32(p, 8) == 0
            if network and data and baud:
                return p
    if p[1] == BLE_PAIR_COMMAND and 1 <= p[2] <= 4 and not p[3] and not any(p[4:16]) and u32(p, 16):
        return p
    if p[1] == 0x18 and 1 <= p[2] <= 12 and not p[3] and not any(p[4+p[2]:16]) and u32(p,16):
        return p
    if p[1] == 0x12 and p[2:4] == b'\0\0' and p[8:16] == bytes(8) and u32(p, 4) in (125000, 250000, 500000, 1000000):
        return p
    if p[1] == 0x13 and 1 <= p[2] <= 16 and not p[3] and not any(p[4+p[2]:]):
        name = p[4:4+p[2]].decode('utf8')
        if name.strip() and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in name):
            return p
    raise ValueError('不允许的设置报文')


def wifi_commands(operation, ssid='', password='', transaction=1):
    # 2 (device SCAN) and 7 (scan page) are retired: the host scans instead.
    if operation not in (1, 5, 6):
        raise ValueError('无效配网操作')
    if operation != 5:
        return [bytes([operation]) + bytes(19)]
    name, key = ssid.encode('utf8'), password.encode('ascii')
    if not 1 <= len(name) <= 32 or b'\0' in name:
        raise ValueError('Wi-Fi 名称须为 1–32 UTF-8 字节')
    if key and not (re.fullmatch(rb'[\x20-\x7e]{8,63}', key) or re.fullmatch(rb'[0-9a-fA-F]{64}', key)):
        raise ValueError('Wi-Fi 密码须为 8–63 ASCII 字符或 64 位十六进制密钥')
    result = [bytes([3, transaction, len(name), len(key)]) + bytes(16)]
    content = name + key
    for start in range(0, len(content), 16):
        part = content[start:start+16]
        result.append(bytes([4, transaction, start, len(part)]) + part.ljust(16, b'\0'))
    return result + [bytes([5, transaction]) + bytes(18)]
