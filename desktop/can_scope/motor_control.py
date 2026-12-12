"""Developer-mode motor commands and the device-side motor guard (watchdog).

Frame layouts follow docs/MOTOR_PROTOCOLS.md sources: DM MIT / position-speed /
speed / force-position (hybrid) control and FF×7 special commands from the
Damiao motor-sdk; DJI group
current/voltage frames from the C620 / C610 / GM6020 manuals. No GUI imports.
"""
import math
import struct

from .protocol import packet

GUARD_COMMAND = 0x24
GUARD_EVENT = 0x25
GUARD_ARM, GUARD_RENEW, GUARD_STOP = 1, 2, 3
GUARD_TIMEOUT_MS = 300
GUARD_REASONS = {
    0: '',
    1: '设备端看门狗：上位机心跳超时',
    2: '设备端看门狗：与上位机的连接已断开',
    3: '已按停止命令停止',
    4: '设备已切换到 UART 数据',
    5: '上一台电机的停止帧尚未发送完成',
}
GUARD_OK, GUARD_TRIPPED, GUARD_REJECTED, GUARD_DONE = 0, 1, 2, 3
GUARD_REASON_BUSY = 5

DM_MODE_OFFSETS = {'mit': 0, 'posvel': 0x100, 'velocity': 0x200, 'forcepos': 0x300}
DM_MODE_NAMES = {'mit': 'MIT', 'posvel': '位置速度', 'velocity': '速度', 'forcepos': '力位混合'}
DM_KP_MAX, DM_KD_MAX = 500.0, 5.0
# Force-position frame (motor-sdk control_pos_force): float position, then
# u16 speed limit ×100 and u16 current limit (per unit of the drive's maximum)
# ×10000, both 0–10000; so the speed limit is at most 100 rad/s.
DM_FORCEPOS_V_MAX, DM_FORCEPOS_SCALE_V, DM_FORCEPOS_SCALE_I = 100.0, 100, 10000
DM_SPECIAL = {'enable': 0xFC, 'disable': 0xFD, 'setZero': 0xFE, 'clearError': 0xFB}
# Group IDs for motor IDs 1–4 and 5–8 (GM6020: 1–4 and 5–7).
DJI_PROFILES = {
    'c620': dict(groups=(0x200, 0x1FF), limit=16384, max_id=8),
    'c610': dict(groups=(0x200, 0x1FF), limit=10000, max_id=8),
    # Voltage mode only. Manual v1.4 (2023.10) narrows v1.2's ±30000 to ±25000;
    # current mode uses other identifiers and is not offered.
    'gm6020': dict(groups=(0x1FF, 0x2FF), limit=25000, max_id=7),
}
STREAM_HZ = (1, 100)
# A host control loop (visual control page) sends every setpoint with a TTL:
# when the page stops updating, the session is released instead of the motor
# holding its last command.
SETPOINT_TTL_MS = (50, 2000)
DM_CTRL_MODE_RID = 0x0A
DM_PARAMETER_ID = 0x7FF


def dm_read_mode(raw):
    """Read request for the Damiao CTRL_MODE register: STD 0x7FF, [ID_L, ID_H, 33, 0A].

    Read only; the reply comes back on the motor's Master ID. Returns
    (channel, identifier, data)."""
    if not isinstance(raw, dict):
        raise ValueError('控制对象无效')
    profile, channel, identifier = raw.get('profile'), raw.get('canPort', 1), raw.get('id')
    if not isinstance(profile, str) or not profile.startswith('dm') or profile == 'dm_imu_l1':
        raise ValueError('只有达妙电机可以读取控制模式')
    if type(channel) is not int or channel not in (1, 2):
        raise ValueError('CAN 通道无效')
    if type(identifier) is not int or not 1 <= identifier <= 0x7FE:
        raise ValueError('达妙电机 ID 超出范围')
    return channel, DM_PARAMETER_ID, bytes([identifier & 0xFF, identifier >> 8, 0x33, DM_CTRL_MODE_RID])


def guard_arm(slot, channel, identifier, data, token):
    if not 0 <= slot < 4 or channel not in (1, 2) or not 1 <= identifier <= 0x7FF or len(data) != 8:
        raise ValueError('看门狗参数无效')
    p = bytearray(packet(GUARD_COMMAND, GUARD_ARM, slot | ((channel - 1) << 4), identifier, token=token))
    p[8:16] = bytes(data)
    return bytes(p)


def guard_renew(token=0):
    return packet(GUARD_COMMAND, GUARD_RENEW, token=token)


def guard_stop(token):
    return packet(GUARD_COMMAND, GUARD_STOP, token=token)


def guard_heartbeats(p):
    """Heartbeat summary of a trip event (status 1): u16@12 ms from the arm to
    the first renewal (0xFFFF none), u16@14 renewals. Older firmware leaves
    both zero, which no lease produces, and gets no summary."""
    first, renews = int.from_bytes(p[12:14], 'little'), int.from_bytes(p[14:16], 'little')
    if first == 0xFFFF:
        return '（设备记录：接管后未处理到任何心跳）'
    if not first and not renews:
        return ''
    return f'（设备记录：接管后 {first}{"+" if first == 0xFFFE else ""} ms 处理首条心跳，共处理 {renews} 条）'


def _number(values, key, low, high, label):
    value = values.get(key) if isinstance(values, dict) else None
    if type(value) not in (int, float) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(label + '无效')
    if not low <= value <= high:
        raise ValueError(f'{label}超出范围 {low:g} ～ {high:g}')
    return float(value)


def _to_uint(value, limit_low, limit_high, bits):
    # Truncate like the official float_to_uint (SocketCAN / STM32 routines).
    span = limit_high - limit_low
    return int((value - limit_low) * ((1 << bits) - 1) / span)


def _round_half_up(value):
    """Java Math.round for value >= 0: half up, decided on the exact fraction.

    floor(value + 0.5) is not enough: 0.49999999999999994 + 0.5 rounds to 1.0
    in floating point, while Math.round gives 0."""
    whole = math.floor(value)
    return whole + (1 if value - whole >= 0.5 else 0)


def is_dm_special(data):
    """FF×7 followed by FB/FC/FD/FE: clear error, enable, disable, set zero."""
    return len(data) == 8 and data[:7] == b'\xff' * 7 and data[7] in (0xFB, 0xFC, 0xFD, 0xFE)


class Target:
    """One motor from the roster, validated again on the Python side."""

    def __init__(self, raw):
        if not isinstance(raw, dict):
            raise ValueError('控制对象无效')
        self.profile = raw.get('profile')
        self.channel = raw.get('canPort', 1)
        self.id = raw.get('id')
        if self.channel not in (1, 2) or type(self.channel) is not int:
            raise ValueError('CAN 通道无效')
        if type(self.id) is not int:
            raise ValueError('电机 ID 无效')
        if self.profile in DJI_PROFILES:
            self.family = 'dji'
            spec = DJI_PROFILES[self.profile]
            if not 1 <= self.id <= spec['max_id']:
                raise ValueError('大疆电机 ID 超出范围')
            self.limit = spec['limit']
            self.group = spec['groups'][(self.id - 1) // 4]
            self.slot = (self.id - 1) % 4
        elif isinstance(self.profile, str) and self.profile.startswith('dm') and self.profile != 'dm_imu_l1':
            self.family = 'dm'
            self.mode = raw.get('mode')
            if self.mode not in DM_MODE_OFFSETS:
                raise ValueError('该达妙模式暂不支持开发者控制（支持 MIT、位置速度、速度、力位混合）')
            if not 1 <= self.id <= 0x7FE or self.id + DM_MODE_OFFSETS[self.mode] > 0x7FE:
                raise ValueError('达妙电机 ID 超出范围')
            limits = raw.get('limits') or {}
            self.p_max = _number(limits, 'p', 1e-6, 1e6, 'P_MAX')
            self.v_max = _number(limits, 'v', 1e-6, 1e6, 'V_MAX')
            self.t_max = _number(limits, 't', 1e-6, 1e6, 'T_MAX')
        else:
            raise ValueError('该型号不支持开发者控制')

    @property
    def command_id(self):
        return self.group if self.family == 'dji' else self.id + DM_MODE_OFFSETS[self.mode]

    def special(self, action):
        if self.family != 'dm' or action not in DM_SPECIAL:
            raise ValueError('该电机不支持此操作')
        return self.command_id, bytes([0xFF] * 7 + [DM_SPECIAL[action]])

    def stop_frame(self):
        """DM: disable at the control ID. DJI: zero the whole 4-motor group."""
        return self.special('disable') if self.family == 'dm' else (self.group, bytes(8))

    def enable_frame(self):
        return self.special('enable') if self.family == 'dm' else None

    def setpoint(self, values):
        if self.family == 'dji':
            value = _number(values, 'raw', -self.limit, self.limit, '给定值')
            data = bytearray(8)
            struct.pack_into('>h', data, self.slot * 2, int(round(value)))
            return self.group, bytes(data)
        if self.mode == 'velocity':
            return self.command_id, struct.pack('<f', _number(values, 'v', -self.v_max, self.v_max, '速度'))
        if self.mode == 'posvel':
            position = _number(values, 'p', -self.p_max, self.p_max, '位置')
            speed = _number(values, 'v', 0, self.v_max, '速度上限')
            return self.command_id, struct.pack('<ff', position, speed)
        if self.mode == 'forcepos':
            position = _number(values, 'p', -self.p_max, self.p_max, '位置')
            speed = _number(values, 'v', 0, min(self.v_max, DM_FORCEPOS_V_MAX), '速度上限')
            current = _number(values, 'i', 0, 1, '电流上限（标幺值）')
            return self.command_id, struct.pack('<fHH', position, _round_half_up(speed * DM_FORCEPOS_SCALE_V),
                                                _round_half_up(current * DM_FORCEPOS_SCALE_I))
        p = _to_uint(_number(values, 'p', -self.p_max, self.p_max, '位置'), -self.p_max, self.p_max, 16)
        v = _to_uint(_number(values, 'v', -self.v_max, self.v_max, '速度'), -self.v_max, self.v_max, 12)
        kp = _to_uint(_number(values, 'kp', 0, DM_KP_MAX, 'Kp'), 0, DM_KP_MAX, 12)
        kd = _to_uint(_number(values, 'kd', 0, DM_KD_MAX, 'Kd'), 0, DM_KD_MAX, 12)
        t = _to_uint(_number(values, 't', -self.t_max, self.t_max, '扭矩'), -self.t_max, self.t_max, 12)
        data = bytes([p >> 8, p & 0xFF, v >> 4, ((v & 0xF) << 4) | (kp >> 8), kp & 0xFF,
                      kd >> 4, ((kd & 0xF) << 4) | (t >> 8), t & 0xFF])
        # Extreme setpoints can pack into a special command (e.g. set zero);
        # those only go out through their explicit buttons.
        if is_dm_special(data):
            raise ValueError('该给定的编码与达妙特殊指令（使能 / 失能 / 清错 / 设零）相同，已拒绝；请把任一数值稍微调小')
        return self.command_id, data
