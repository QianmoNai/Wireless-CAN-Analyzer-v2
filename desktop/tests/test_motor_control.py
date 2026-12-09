import asyncio
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import engine
from can_scope import motor_control as mc
from can_scope.engine import Channel
from can_scope.protocol import packet, u32

DM = dict(profile='dm4310', id=1, canPort=2, mode='mit', limits=dict(p=12.5, v=30, t=10), feedbackId=0x11)


class GuardTransport:
    """Answers motor-guard commands like firmware with the guard."""
    def __init__(self, channel, supported=True):
        self.channel, self.writes, self.supported = channel, [], supported
        self.fail = False

    async def write(self, p):
        if self.fail:
            raise ConnectionError('link lost')
        self.writes.append(p)
        if p[1] == mc.GUARD_COMMAND and self.supported and u32(p, 16):
            self.channel.receive(packet(mc.GUARD_EVENT, 0, 1 if p[2] == mc.GUARD_ARM else 0, token=u32(p, 16)))

    async def close(self):
        pass

    def frames(self):
        return [(u32(p, 4), p[8:8 + p[3]], (p[2] >> 5) + 1) for p in self.writes if p[1] == 0x10]

    def guards(self, op=None):
        return [p for p in self.writes if p[1] == mc.GUARD_COMMAND and (op is None or p[2] == op)]


class FrameTests(unittest.TestCase):
    def test_dm_mit_frame_and_stop(self):
        t = mc.Target(DM)
        identifier, data = t.setpoint(dict(p=0, v=0, kp=0, kd=0, t=0))
        self.assertEqual(identifier, 1)
        self.assertEqual(data, bytes([0x80, 0x00, 0x80, 0x00, 0x00, 0x00, 0x08, 0x00]))
        identifier, data = t.setpoint(dict(p=12.5, v=-30, kp=500, kd=5, t=10))
        self.assertEqual(data, bytes([0xFF, 0xFF, 0x00, 0x0F, 0xFF, 0xFF, 0xFF, 0xFF]))
        self.assertEqual(t.stop_frame(), (1, b'\xff' * 7 + b'\xfd'))
        self.assertEqual(t.enable_frame(), (1, b'\xff' * 7 + b'\xfc'))
        with self.assertRaises(ValueError):
            t.setpoint(dict(p=13, v=0, kp=0, kd=0, t=0))
        with self.assertRaises(ValueError):
            t.setpoint(dict(p=float('nan'), v=0, kp=0, kd=0, t=0))
        with self.assertRaises(ValueError):
            t.setpoint(dict(p=True, v=0, kp=0, kd=0, t=0))

    def test_dm_speed_modes_use_offset_ids(self):
        t = mc.Target(dict(DM, mode='velocity', id=3))
        self.assertEqual(t.setpoint(dict(v=-2.5)), (0x203, struct.pack('<f', -2.5)))
        self.assertEqual(t.stop_frame()[0], 0x203)
        t = mc.Target(dict(DM, mode='posvel', id=3))
        self.assertEqual(t.setpoint(dict(p=1.0, v=2.0)), (0x103, struct.pack('<ff', 1.0, 2.0)))
        with self.assertRaises(ValueError):
            t.setpoint(dict(p=1.0, v=-1))
        for bad in (dict(DM, mode='forcepos'), dict(DM, profile='dm_imu_l1'), dict(DM, profile='gm3510'),
                    dict(DM, canPort=3), dict(DM, id=0x7ff), dict(DM, limits=None)):
            with self.assertRaises(ValueError):
                mc.Target(bad)

    def test_dji_group_frames(self):
        t = mc.Target(dict(profile='c620', id=6, canPort=1))
        self.assertEqual(t.setpoint(dict(raw=-1000)), (0x1FF, bytes([0, 0, 0xFC, 0x18, 0, 0, 0, 0])))
        self.assertEqual(t.stop_frame(), (0x1FF, bytes(8)))
        self.assertIsNone(t.enable_frame())
        with self.assertRaises(ValueError):
            t.setpoint(dict(raw=16385))
        with self.assertRaises(ValueError):
            t.special('clearError')
        self.assertEqual(mc.Target(dict(profile='gm6020', id=2)).setpoint(dict(raw=1))[0], 0x1FF)
        self.assertEqual(mc.Target(dict(profile='gm6020', id=5)).setpoint(dict(raw=1))[0], 0x2FF)

    def test_guard_packets(self):
        p = mc.guard_arm(0, 2, 0x201, b'\xff' * 7 + b'\xfd', 9)
        self.assertEqual((p[1], p[2], p[3], u32(p, 4), u32(p, 16)), (0x24, 1, 0x10, 0x201, 9))
        self.assertEqual(p[8:16], b'\xff' * 7 + b'\xfd')
        self.assertEqual(mc.guard_renew(), packet(0x24, 2))
        self.assertEqual(mc.guard_stop(5), packet(0x24, 3, token=5))


class ControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.channel = Channel(lambda *x: self.events.append(x))
        self.transport = self.channel.transport = GuardTransport(self.channel)
        self.channel.ready = True
        self.channel.start()

    async def asyncTearDown(self):
        await self.channel.close()

    def control_events(self):
        return [d for kind, d in self.events if kind == 'motorControl']

    def errors(self):
        return [d['message'] for kind, d in self.events if kind == 'error']

    async def command(self, name, *args):
        await self.channel.control_command(name, list(args))

    async def arm(self, target=DM):
        await self.command('developerMode', True)
        await self.command('motorControl', dict(op='arm', key='k', target=target))

    async def test_requires_developer_mode_and_guard_ack(self):
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        self.assertIn('开发者模式', self.errors()[-1])
        self.assertFalse(self.transport.writes)
        await self.command('developerMode', True)
        self.transport.supported = False
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        self.assertIn('看门狗', self.errors()[-1])
        self.assertIsNone(self.channel.control)
        # Old firmware: the guard command was the only write; no motor frame.
        self.assertEqual(self.transport.frames(), [])

    async def test_arm_enables_and_streams_with_renewals(self):
        await self.arm()
        arm = self.transport.guards(mc.GUARD_ARM)[0]
        self.assertEqual((u32(arm, 4), arm[8:16], arm[3] >> 4), (1, b'\xff' * 7 + b'\xfd', 1))
        self.assertEqual(self.transport.frames(), [(1, b'\xff' * 7 + b'\xfc', 2)])
        self.assertTrue(self.control_events()[-1]['armed'])
        await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=1, kp=0, kd=1, t=0), hz=100))
        await asyncio.sleep(.35)
        sent = [f for f in self.transport.frames() if f[1][0] != 0xFF]
        self.assertGreaterEqual(len(sent), 15)
        self.assertGreaterEqual(len(self.transport.guards(mc.GUARD_RENEW)), 2)
        self.assertTrue(all(u32(p, 16) == 0 for p in self.transport.guards(mc.GUARD_RENEW)))
        await self.command('motorControl', dict(op='stop'))
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertEqual(self.transport.frames()[-1], (1, b'\xff' * 7 + b'\xfd', 2))
        count = len(self.transport.writes)
        await asyncio.sleep(.05)
        self.assertEqual(len(self.transport.writes), count)  # streaming and renewals end
        self.assertFalse(self.control_events()[-1]['armed'])

    async def test_disconnect_sends_stop_before_closing(self):
        await self.arm(dict(profile='c620', id=2, canPort=1))
        await self.channel.disconnect()
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertEqual(self.transport.frames()[-1], (0x200, bytes(8), 1))
        self.assertTrue(self.control_events()[-1]['stopSent'])

    async def test_lost_link_reports_device_guard_fallback(self):
        await self.arm()
        self.transport.fail = True
        await self.channel.disconnect('连接丢失')
        last = self.control_events()[-1]
        self.assertFalse(last['armed'] or last['stopSent'])
        self.assertIn('看门狗', last['message'])

    async def test_device_trip_and_disable_developer_mode(self):
        await self.arm()
        self.channel.receive(packet(mc.GUARD_EVENT, 1, 0, x=1))
        self.assertIsNone(self.channel.control)
        self.assertTrue(self.control_events()[-1]['tripped'])
        self.assertFalse([p for p in self.channel.controls if p[0][1] == mc.GUARD_EVENT])
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        await self.command('developerMode', False)
        self.assertIsNone(self.channel.control)
        self.assertEqual(self.transport.frames()[-1][1], b'\xff' * 7 + b'\xfd')
        await self.command('motorControl', dict(op='setpoint', values=dict(v=1), hz=0))
        self.assertIn('接管', self.errors()[-1])

    async def test_ui_silence_releases_control(self):
        await self.arm()
        self.channel.control['seen'] -= engine.CONTROL_UI_TIMEOUT + 1
        await asyncio.sleep(.05)
        self.assertIsNone(self.channel.control)
        self.assertIn('无响应', self.control_events()[-1]['message'])

    async def test_uart_switch_and_invalid_rate(self):
        await self.arm()
        await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=0, kp=0, kd=0, t=0), hz=500))
        self.assertIn('1–100', self.errors()[-1])
        self.channel.receive(packet(21, a=1, x=115200))
        self.assertIsNone(self.channel.control)

    async def test_submit_bypasses_command_queue(self):
        await self.arm()
        self.channel.busy = True  # e.g. Wi-Fi configuration in progress
        self.channel.submit('motorControl', [dict(op='stop')])
        await asyncio.sleep(.02)
        self.assertIsNone(self.channel.control)


if __name__ == '__main__':
    unittest.main()
