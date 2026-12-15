import asyncio
import struct
import sys
import unittest
import unittest.mock
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope import engine
from can_scope import motor_control as mc
from can_scope.engine import Channel
from can_scope.protocol import WriteRefused, packet, u32

DM = dict(profile='dm4310', id=1, canPort=2, mode='mit', limits=dict(p=12.5, v=30, t=10), feedbackId=0x11)


class GuardTransport:
    """Answers motor-guard commands like firmware with the guard."""
    def __init__(self, channel, supported=True):
        self.channel, self.writes, self.supported = channel, [], supported
        self.fail = False
        self.busy_arms = 0
        self.fail_renew = False   # the first renewal write fails
        self.trip_after_arm = False  # a timeout trip follows the arm reply in one batch
        self.reject_renew = False  # the device refuses the first renewal
        self.held_renew = None  # set to a list: the first renewal's OK is held there for the test to deliver

    async def write(self, p, gate=None):
        if self.fail:
            raise ConnectionError('link lost')
        if gate is not None and not gate():
            raise WriteRefused()
        if self.fail_renew and p[1] == mc.GUARD_COMMAND and p[2] == mc.GUARD_RENEW:
            self.fail_renew = False
            raise ConnectionError('link lost')
        self.writes.append(p)
        if p[1] == mc.GUARD_COMMAND and self.supported and u32(p, 16):
            if p[2] == mc.GUARD_ARM and self.busy_arms:
                self.busy_arms -= 1
                reply = bytearray(packet(mc.GUARD_EVENT, mc.GUARD_REJECTED, 0, token=u32(p, 16)))
                reply[4] = mc.GUARD_REASON_BUSY
                self.channel.receive(bytes(reply))
                return
            if p[2] == mc.GUARD_RENEW and self.held_renew is not None:
                ok = packet(mc.GUARD_EVENT, 0, 1, token=u32(p, 16))
                self.held_renew.append(lambda: self.channel.receive(ok))
                self.held_renew = None
                return
            if p[2] == mc.GUARD_RENEW and self.reject_renew:
                # The lease already expired: the device answers TRIPPED, and
                # its asynchronous trip event comes later.
                self.reject_renew = False
                reply = bytearray(packet(mc.GUARD_EVENT, mc.GUARD_TRIPPED, 0, token=u32(p, 16)))
                reply[4] = 1
                reply[12:16] = (310).to_bytes(2, 'little') + bytes(2)
                self.channel.receive(bytes(reply))
                return
            self.channel.receive(packet(mc.GUARD_EVENT, 0, 1 if p[2] != mc.GUARD_STOP else 0, token=u32(p, 16)))
            if p[2] == mc.GUARD_ARM and self.trip_after_arm:
                self.trip_after_arm = False
                trip = bytearray(packet(mc.GUARD_EVENT, mc.GUARD_TRIPPED, 0, x=1))
                trip[12:14] = b'\xff\xff'
                self.channel.receive(bytes(trip))

    async def close(self):
        pass

    def frames(self):
        return [(u32(p, 4), p[8:8 + p[3]], (p[2] >> 5) + 1) for p in self.writes if p[1] == 0x10]

    def guards(self, op=None):
        return [p for p in self.writes if p[1] == mc.GUARD_COMMAND and (op is None or p[2] == op)]


class FakeLanWriter:
    """StreamWriter stand-in: bytes reach the "device" on write(); drain()
    can be held open by the test or fail once."""
    def __init__(self, guard):
        self.guard, self.hold, self.fail_drain_after = guard, None, None
    def write(self, p):
        asyncio.get_running_loop().create_task(self.guard.write(bytes(p)))
    async def drain(self):
        if self.hold is not None:
            await self.hold.wait()
        if self.fail_drain_after is not None:
            delay, self.fail_drain_after = self.fail_drain_after, None
            await asyncio.sleep(delay)
            raise ConnectionError('drain failed')
    def close(self):
        pass


class SingleWriteTransport(GuardTransport):
    """Like BlueZ: a second write while one is in flight fails with InProgress."""
    def __init__(self, channel):
        super().__init__(channel)
        self.in_flight = False
        self.collisions = 0

    async def write(self, p, gate=None):
        if self.in_flight:
            self.collisions += 1
            raise RuntimeError('org.bluez.Error.InProgress')
        self.in_flight = True
        try:
            await asyncio.sleep(.009)  # a slow connection event keeps the link busy
            await super().write(p, gate)
        finally:
            self.in_flight = False


class FrameTests(unittest.TestCase):
    def test_dm_mit_frame_and_stop(self):
        t = mc.Target(DM)
        identifier, data = t.setpoint(dict(p=0, v=0, kp=0, kd=0, t=0))
        self.assertEqual(identifier, 1)
        # Truncating quantisation like the official float_to_uint.
        self.assertEqual(data, bytes([0x7F, 0xFF, 0x7F, 0xF0, 0x00, 0x00, 0x07, 0xFF]))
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

    def test_mit_setpoint_never_encodes_a_special_command(self):
        t = mc.Target(DM)
        top = dict(p=12.5, v=30, kp=500, kd=5)
        # T_MAX maps to 0xFFF; the low byte of t selects the special code.
        for code in (0xFB, 0xFC, 0xFD, 0xFE):
            t_value = (0xF00 | code) * 20 / 4095 - 10 + 1e-9
            with self.subTest(code=hex(code)):
                with self.assertRaisesRegex(ValueError, '特殊指令'):
                    t.setpoint(dict(top, t=t_value))
        # Neighbouring frames FA and FF are ordinary setpoints.
        for code in (0xFA, 0xFF):
            t_value = min(10, (0xF00 | code) * 20 / 4095 - 10 + 1e-9)
            _, data = t.setpoint(dict(top, t=t_value))
            self.assertEqual(data, b'\xff' * 7 + bytes([code]))

    def test_dm_speed_modes_use_offset_ids(self):
        t = mc.Target(dict(DM, mode='velocity', id=3))
        self.assertEqual(t.setpoint(dict(v=-2.5)), (0x203, struct.pack('<f', -2.5)))
        self.assertEqual(t.stop_frame()[0], 0x203)
        t = mc.Target(dict(DM, mode='posvel', id=3))
        self.assertEqual(t.setpoint(dict(p=1.0, v=2.0)), (0x103, struct.pack('<ff', 1.0, 2.0)))
        with self.assertRaises(ValueError):
            t.setpoint(dict(p=1.0, v=-1))
        for bad in (dict(DM, mode='hybrid'), dict(DM, profile='dm_imu_l1'), dict(DM, profile='gm3510'),
                    dict(DM, canPort=3), dict(DM, id=0x7ff), dict(DM, limits=None)):
            with self.assertRaises(ValueError):
                mc.Target(bad)

    def test_dm_force_position_frame(self):
        # motor-sdk control_pos_force: float position, u16 speed ×100, u16 current per unit ×10000.
        t = mc.Target(dict(DM, mode='forcepos', id=3))
        self.assertEqual(t.setpoint(dict(p=0.12, v=1.5, i=0.2)), (0x303, struct.pack('<fHH', 0.12, 150, 2000)))
        self.assertEqual(t.stop_frame(), (0x303, b'\xff' * 7 + b'\xfd'))
        self.assertEqual(t.enable_frame(), (0x303, b'\xff' * 7 + b'\xfc'))
        # Half up, like Math.round on Android.
        self.assertEqual(t.setpoint(dict(p=0, v=0.125, i=0.00005))[1][4:], struct.pack('<HH', 13, 1))
        self.assertEqual(t.setpoint(dict(p=-12.5, v=30, i=1))[1][4:], struct.pack('<HH', 3000, 10000))
        # Just below half a unit: 0 like Java Math.round (floor(x + 0.5) would give 1).
        self.assertEqual(t.setpoint(dict(p=0, v=0.004999999999999999, i=0.000049999999999999996))[1][4:], bytes(4))
        self.assertEqual(t.setpoint(dict(p=0, v=0.005, i=0.00005))[1][4:], struct.pack('<HH', 1, 1))
        for bad in (dict(p=0, v=-0.1, i=0.1), dict(p=0, v=30.1, i=0.1), dict(p=0, v=1, i=1.01), dict(p=0, v=1, i=-0.1),
                    dict(p=12.6, v=1, i=0.1), dict(p=0, v=1)):
            with self.assertRaises(ValueError):
                t.setpoint(bad)
        # The u16 speed field caps the limit at 100 rad/s even when V_MAX is larger.
        wide = mc.Target(dict(DM, mode='forcepos', id=3, limits=dict(p=12.5, v=200, t=10)))
        self.assertEqual(wide.setpoint(dict(p=0, v=100, i=0))[1][4:6], struct.pack('<H', 10000))
        with self.assertRaises(ValueError):
            wide.setpoint(dict(p=0, v=100.01, i=0))
        with self.assertRaises(ValueError):
            mc.Target(dict(DM, mode='forcepos', id=0x4FF))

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
        gm6020 = mc.Target(dict(profile='gm6020', id=1))
        self.assertEqual(gm6020.setpoint(dict(raw=-25000))[1][:2], struct.pack('>h', -25000))
        for raw in (25001, -25001, 30000):
            with self.assertRaises(ValueError):
                gm6020.setpoint(dict(raw=raw))

    def test_guard_packets(self):
        p = mc.guard_arm(0, 2, 0x201, b'\xff' * 7 + b'\xfd', 9)
        self.assertEqual((p[1], p[2], p[3], u32(p, 4), u32(p, 16)), (0x24, 1, 0x10, 0x201, 9))
        self.assertEqual(p[8:16], b'\xff' * 7 + b'\xfd')
        self.assertEqual(mc.guard_renew(), packet(0x24, 2))
        self.assertEqual(mc.guard_stop(5), packet(0x24, 3, token=5))

    def test_guard_trip_heartbeat_summary(self):
        trip = bytearray(packet(mc.GUARD_EVENT, mc.GUARD_TRIPPED, 0, x=1))
        self.assertEqual(mc.guard_heartbeats(trip), '')  # older firmware: no summary
        trip[12:16] = b'\xff\xff\x00\x00'
        self.assertIn('未处理到任何心跳', mc.guard_heartbeats(trip))
        trip[12:16] = (210).to_bytes(2, 'little') + (37).to_bytes(2, 'little')
        self.assertIn('210 ms 处理首条心跳，共处理 37 条', mc.guard_heartbeats(trip))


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

    async def test_first_renewal_follows_the_arm_reply_before_enable(self):
        await self.arm()
        kinds = [(p[1], p[2]) for p in self.transport.writes]
        # Arm, then the first renewal at once, then the DM enable frame.
        self.assertEqual(kinds[:2], [(mc.GUARD_COMMAND, mc.GUARD_ARM), (mc.GUARD_COMMAND, mc.GUARD_RENEW)])
        self.assertEqual(kinds[2][0], 0x10)
        self.assertGreater(self.channel.control['renew_at'], time.monotonic())

    async def test_failed_first_renewal_ends_the_takeover_without_enable(self):
        self.transport.fail_renew = True
        await self.arm()
        self.assertIsNone(self.channel.control)
        self.assertIn('首条心跳发送失败', self.errors()[-1])
        self.assertFalse(self.control_events()[-1]['armed'])
        # No motor frame at all, the lease is withdrawn with a guard stop.
        self.assertEqual(self.transport.frames(), [])
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        await asyncio.sleep(.15)
        self.assertFalse(self.transport.guards(mc.GUARD_RENEW))

    async def test_failed_first_renewal_on_a_lost_link(self):
        self.transport.fail_renew = True
        real = self.transport.write
        async def write(p):
            if p[1] == mc.GUARD_COMMAND and p[2] == mc.GUARD_RENEW:
                self.transport.fail = True  # the link is gone from here on
            return await real(p)
        self.transport.write = write
        await self.arm()
        self.assertIsNone(self.channel.control)
        self.assertIn('首条心跳发送失败', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])  # nothing reached the motor
        self.assertFalse(self.control_events()[-1]['armed'])

    async def test_first_renewal_refused_by_the_device_cancels_before_the_late_trip(self):
        # The write succeeds, the device answers TRIPPED, and its async trip
        # notice only arrives afterwards: no armed report, no enable.
        self.transport.reject_renew = True
        await self.arm()
        self.assertIsNone(self.channel.control)
        self.assertIn('设备拒绝首条心跳', self.errors()[-1])
        self.assertIn('310 ms 处理首条心跳', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])
        self.assertFalse(any(e.get('armed') for e in self.control_events()))
        self.channel.receive(packet(mc.GUARD_EVENT, mc.GUARD_TRIPPED, 0, x=1))  # the late notice
        self.assertIsNone(self.channel.control)
        self.assertEqual(self.transport.frames(), [])

    async def test_late_ok_after_the_lease_window_cancels_and_cannot_restart(self):
        held = self.transport.held_renew = []
        task = asyncio.create_task(self.arm())
        while not held:
            await asyncio.sleep(.005)
        await asyncio.sleep(engine.FIRST_RENEW_REPLY_SECONDS + .1)  # the device's lease ran out meanwhile
        held[0]()  # a valid OK, but too late
        await task
        self.assertIsNone(self.channel.control)
        self.assertIn('首条心跳未在 250 ms 内得到设备确认', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        # Then the trip notice arrives in a second batch: still nothing.
        self.channel.receive(packet(mc.GUARD_EVENT, mc.GUARD_TRIPPED, 0, x=1))
        await asyncio.sleep(.15)
        self.assertIsNone(self.channel.control)
        self.assertEqual(self.transport.frames(), [])
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_ok_older_than_the_window_is_refused(self):
        real = self.transport.write
        async def slow_write(p):
            if p[1] == mc.GUARD_COMMAND and p[2] == mc.GUARD_RENEW and u32(p, 16):
                await asyncio.sleep(engine.FIRST_RENEW_REPLY_SECONDS + .02)  # e.g. a slow GATT write response
            return await real(p)
        self.transport.write = slow_write
        await self.arm()
        self.assertIsNone(self.channel.control)
        self.assertIn('首条心跳确认过晚', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])

    async def test_stop_while_the_first_renewal_awaits_its_ok(self):
        for name, args, said in (('motorControl', [dict(op='stop')], '已停止'),
                                 ('developerMode', [False], '开发者模式已关闭')):
            with self.subTest(name=name):
                self.transport.writes.clear()
                await self.command('developerMode', True)
                held = self.transport.held_renew = []
                self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
                while not held:
                    await asyncio.sleep(.005)
                self.channel.submit(name, args)  # waits for the control lock
                await asyncio.sleep(.03)
                held[0]()  # a fresh, valid OK after the stop
                await asyncio.sleep(.15)
                self.assertIsNone(self.channel.control)
                self.assertEqual(self.transport.frames(), [])  # no enable, no setpoint, no direct stop needed
                self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
                self.assertFalse(self.control_events()[-1]['armed'])
                self.assertIn(said, self.control_events()[-1]['message'])
                self.assertFalse(any(e.get('armed') for e in self.control_events()[-3:]))

    async def test_stop_submitted_in_the_same_turn_as_the_arm(self):
        await self.command('developerMode', True)
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        self.channel.submit('motorControl', [dict(op='stop')])
        await asyncio.sleep(.15)
        self.assertIsNone(self.channel.control)
        self.assertNotIn(0xFC, [f[1][-1] for f in self.transport.frames()])
        self.assertFalse(any(e.get('armed') for e in self.control_events()))
        # A later arm is not affected by that stop.
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        await asyncio.sleep(.1)
        self.assertIsNotNone(self.channel.control)

    async def write_lock_held(self, seconds):
        async with self.channel.write_lock:
            await asyncio.sleep(seconds)

    async def test_stop_while_the_enable_waits_for_the_write_lock(self):
        await self.command('developerMode', True)
        held = self.transport.held_renew = []
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        while not held:
            await asyncio.sleep(.005)
        busy = asyncio.create_task(self.write_lock_held(.05))  # another transport write
        await asyncio.sleep(0)
        held[0]()  # fresh OK: the enable now waits for the write lock
        await asyncio.sleep(.01)
        self.channel.submit('motorControl', [dict(op='stop')])
        await busy
        await asyncio.sleep(.1)
        frames = [f[1][-1] for f in self.transport.frames()]
        self.assertNotIn(0xFC, frames)  # never enable after the stop
        self.assertIsNone(self.channel.control)
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_timely_ok_but_enable_held_past_the_window_is_not_sent(self):
        await self.command('developerMode', True)
        held = self.transport.held_renew = []
        task = asyncio.create_task(self.command('motorControl', dict(op='arm', key='k', target=DM)))
        while not held:
            await asyncio.sleep(.005)
        busy = asyncio.create_task(self.write_lock_held(.32))  # e.g. a slow GATT write
        await asyncio.sleep(0)
        held[0]()  # timely OK
        await busy
        await task
        await asyncio.sleep(.05)
        self.assertNotIn(0xFC, [f[1][-1] for f in self.transport.frames()])
        self.assertIsNone(self.channel.control)
        self.assertIn('租约确认已过期', self.errors()[-1])
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    def use_lan(self):
        """The real LanTransport (its own write lock, shared with its heartbeat) over a fake stream."""
        from can_scope.transports import LanTransport
        lan = LanTransport(self.channel.receive, lambda message: None)
        lan.writer = FakeLanWriter(self.transport)
        self.channel.transport = lan
        return lan

    async def lan_heartbeat_holding_the_lock(self, lan, hold):
        lan.writer.hold = hold
        task = asyncio.create_task(lan.write(bytes([1, 0x7f]) + bytes(18)))
        await asyncio.sleep(0)
        return task

    async def test_lan_stop_while_the_enable_waits_on_the_transport_lock(self):
        await self.command('developerMode', True)
        lan = self.use_lan()
        held = self.transport.held_renew = []
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        while not held:
            await asyncio.sleep(.005)
        hold = asyncio.Event()
        beat = await self.lan_heartbeat_holding_the_lock(lan, hold)
        held[0]()  # fresh OK: the enable passes the Channel lock and waits on the LAN lock
        await asyncio.sleep(.05)
        self.channel.submit('motorControl', [dict(op='stop')])
        await asyncio.sleep(.02)
        lan.writer.hold = None
        hold.set()
        await beat
        await asyncio.sleep(.1)
        self.assertNotIn(0xFC, [f[1][-1] for f in self.transport.frames()])
        self.assertIsNone(self.channel.control)
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_lan_enable_held_past_the_window_on_the_transport_lock(self):
        await self.command('developerMode', True)
        lan = self.use_lan()
        held = self.transport.held_renew = []
        task = asyncio.create_task(self.command('motorControl', dict(op='arm', key='k', target=DM)))
        while not held:
            await asyncio.sleep(.005)
        hold = asyncio.Event()
        beat = await self.lan_heartbeat_holding_the_lock(lan, hold)
        held[0]()  # timely OK
        await asyncio.sleep(.371)
        lan.writer.hold = None
        hold.set()
        await beat
        await task
        await asyncio.sleep(.05)
        self.assertNotIn(0xFC, [f[1][-1] for f in self.transport.frames()])
        self.assertIsNone(self.channel.control)
        self.assertIn('租约确认已过期', self.errors()[-1])
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_enable_handed_to_the_transport_then_failing_is_result_unknown(self):
        await self.command('developerMode', True)
        lan = self.use_lan()
        lan.writer.fail_drain_after = None
        real = lan.writer.write
        def write(p):
            real(p)
            if p[1] == 0x10 and p[-5] == 0xFC:  # the enable frame reached the link
                lan.writer.fail_drain_after = .321
        lan.writer.write = write
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        await asyncio.sleep(.05)
        frames = [f[1][-1] for f in self.transport.frames()]
        self.assertEqual(frames[:1], [0xFC])  # it did go out
        self.assertIn(0xFD, frames)  # so the direct disable follows
        self.assertIn('结果未知', self.errors()[-1])
        self.assertNotIn('未发送使能', self.errors()[-1])
        release = [e for e in self.control_events() if 'stopSent' in e][-1]
        self.assertTrue(release['stopSent'])  # the release says what it sent
        self.assertIsNone(self.channel.control)

    def use_usb(self, queue_delay):
        """The real UsbTransport over a fake open port; every worker-thread write
        first waits queue_delay, like a busy default thread pool."""
        from can_scope import usb_transport
        usb = usb_transport.UsbTransport(self.channel.receive, lambda message: None)
        class Port:
            is_open = True
            def __init__(self):
                self.frames = []
            def write(self, frame):
                self.frames.append(bytes(frame))
                return len(frame)
            def close(self):
                self.is_open = False
        usb.port = Port()
        real = usb_transport.asyncio.to_thread
        async def queued(func, *args):
            await asyncio.sleep(queue_delay)
            return await real(func, *args)
        patcher = unittest.mock.patch.object(usb_transport.asyncio, 'to_thread', queued)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.channel.transport = usb
        return usb

    @staticmethod
    def usb_sent(usb, last_byte):
        return any(b'\xff' * 7 + bytes([last_byte]) in f for f in usb.port.frames)

    async def test_usb_enable_queued_in_the_worker_past_the_window(self):
        await self.command('developerMode', True)
        held = self.transport.held_renew = []
        task = asyncio.create_task(self.command('motorControl', dict(op='arm', key='k', target=DM)))
        while not held:
            await asyncio.sleep(.005)
        usb = self.use_usb(.32)
        held[0]()  # timely OK; the enable passes the event-loop checks, then waits for a worker
        await task
        self.assertFalse(self.usb_sent(usb, 0xFC))
        self.assertFalse(usb.failed)  # refused before writing: the link stays up
        self.assertIsNone(self.channel.control)
        self.assertIn('租约确认已过期', self.errors()[-1])
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_usb_stop_while_the_enable_waits_for_a_worker(self):
        await self.command('developerMode', True)
        held = self.transport.held_renew = []
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        while not held:
            await asyncio.sleep(.005)
        usb = self.use_usb(.1)
        held[0]()
        await asyncio.sleep(.02)
        self.channel.submit('motorControl', [dict(op='stop')])
        await asyncio.sleep(.5)
        self.assertFalse(self.usb_sent(usb, 0xFC))
        self.assertTrue(self.usb_sent(usb, 0xFD))  # the release's direct disable
        self.assertFalse(usb.failed)
        self.assertIsNone(self.channel.control)
        self.assertFalse(any(e.get('armed') for e in self.control_events()))

    async def test_unknown_enable_with_a_failed_release_claims_no_stop(self):
        await self.command('developerMode', True)
        lan = self.use_lan()
        real = lan.writer.write
        broken = []
        def write(p):
            if broken:
                raise ConnectionError('link lost')  # the stop writes that follow fail too
            real(p)
            if p[1] == 0x10 and p[-5] == 0xFC:
                lan.writer.fail_drain_after = .01
                broken.append(True)
        lan.writer.write = write
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        await asyncio.sleep(.05)
        self.assertEqual([f[1][-1] for f in self.transport.frames()], [0xFC])
        self.assertIn('结果未知', self.errors()[-1])
        self.assertNotIn('发出停止', self.errors()[-1])
        release = [e for e in self.control_events() if 'stopSent' in e][-1]
        self.assertFalse(release['stopSent'])
        self.assertIn('未能发出停止指令', release['message'])
        self.assertIsNone(self.channel.control)

    async def test_first_renewal_is_confirmed_before_enable(self):
        await self.arm()
        renew = self.transport.guards(mc.GUARD_RENEW)[0]
        self.assertNotEqual(u32(renew, 16), 0)  # answered by the device
        self.assertTrue(self.control_events()[-1]['armed'])

    async def test_trip_in_the_same_batch_as_the_arm_reply_cancels(self):
        self.transport.trip_after_arm = True
        await self.arm()
        self.assertIsNone(self.channel.control)
        self.assertIn('接管确认后保护立即触发', self.errors()[-1])
        self.assertIn('未处理到任何心跳', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])
        self.assertFalse(self.transport.guards(mc.GUARD_RENEW))
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertFalse(self.control_events()[-1]['armed'])
        # The next takeover is not affected.
        await self.arm()
        self.assertIsNotNone(self.channel.control)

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
        # Only the first renewal asks for an answer; periodic ones stay silent.
        self.assertTrue(all(u32(p, 16) == 0 for p in self.transport.guards(mc.GUARD_RENEW)[1:]))
        await self.command('motorControl', dict(op='stop'))
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertEqual(self.transport.frames()[-1], (1, b'\xff' * 7 + b'\xfd', 2))
        count = len(self.transport.writes)
        await asyncio.sleep(.05)
        self.assertEqual(len(self.transport.writes), count)  # streaming and renewals end
        self.assertFalse(self.control_events()[-1]['armed'])

    async def test_read_mode_sends_ctrl_mode_read(self):
        await self.command('motorControl', dict(op='readMode', target=DM))
        self.assertIn('开发者模式', self.errors()[-1])
        self.assertEqual(self.transport.frames(), [])
        await self.command('developerMode', True)
        await self.command('motorControl', dict(op='readMode', target=DM))
        self.assertEqual(self.transport.frames(), [(0x7FF, bytes([1, 0, 0x33, 0x0A]), 2)])
        self.assertEqual(u32(self.transport.writes[-1], 16), 0)
        await self.command('motorControl', dict(op='readMode', target=dict(DM, id=0x123, canPort=1)))
        self.assertEqual(self.transport.frames()[-1], (0x7FF, bytes([0x23, 0x01, 0x33, 0x0A]), 1))
        for bad in (dict(profile='c620', id=1), dict(profile='dm_imu_l1', id=1), dict(DM, id=0x7FF), dict(DM, canPort=3)):
            with self.subTest(bad=bad):
                count = len(self.transport.frames())
                await self.command('motorControl', dict(op='readMode', target=bad))
                self.assertEqual(len(self.transport.frames()), count)

    async def test_setpoint_ttl_releases_and_quiet_suppresses_reports(self):
        await self.arm()
        events = len(self.control_events())
        await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=0, kp=0, kd=0, t=0.5), hz=50, quiet=True, ttl=150))
        self.assertEqual(len(self.control_events()), events, 'quiet setpoints send no report')
        for _ in range(3):
            await asyncio.sleep(.08)
            await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=0, kp=0, kd=0, t=0.5), hz=50, quiet=True, ttl=150))
        self.assertIsNotNone(self.channel.control, 'renewed TTL keeps control')
        await asyncio.sleep(.3)
        self.assertIsNone(self.channel.control)
        self.assertIn('150 ms 未更新给定', self.control_events()[-1]['message'])
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        self.assertEqual(self.transport.frames()[-1], (1, b'\xff' * 7 + b'\xfd', 2))
        await self.arm()
        for ttl in (10, 5000, 1.5):
            with self.subTest(ttl=ttl):
                await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=0, kp=0, kd=0, t=0), hz=50, ttl=ttl))
                self.assertIn('50–2000', self.errors()[-1])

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

    async def test_arm_waits_for_previous_stop_frame(self):
        self.transport.busy_arms = 2
        await self.arm()
        self.assertEqual(len(self.transport.guards(mc.GUARD_ARM)), 3)
        self.assertTrue(self.channel.control)
        self.transport.busy_arms = 1000
        await self.command('motorControl', dict(op='arm', key='k', target=dict(DM, id=2)))
        self.assertIsNone(self.channel.control)
        self.assertIn('停止帧尚未发送完成', self.errors()[-1])

    async def test_device_trip_and_disable_developer_mode(self):
        await self.arm()
        self.channel.receive(packet(mc.GUARD_EVENT, 1, 0, x=1))
        self.assertIsNone(self.channel.control)
        trip = self.control_events()[-1]
        self.assertTrue(trip['tripped'])
        self.assertIn('等待发送结果', trip['message'])
        self.assertNotIn('已自动发送', trip['message'])
        self.assertNotIn('设备记录', trip['message'])  # older firmware sends no summary
        await self.arm()
        summary = bytearray(packet(mc.GUARD_EVENT, 1, 0, x=1))
        summary[12:16] = b'\xff\xff\x00\x00'
        self.channel.receive(bytes(summary))
        self.assertIn('接管后未处理到任何心跳', self.control_events()[-1]['message'])
        done = bytearray(packet(mc.GUARD_EVENT, mc.GUARD_DONE, 0, x=1))
        done[6], done[7] = 1, 0
        self.channel.receive(bytes(done))
        self.assertIn('1 帧收到 CAN ACK', self.control_events()[-1]['message'])
        self.assertFalse(self.control_events()[-1]['stopFailed'])
        done[6], done[7] = 0, 1
        self.channel.receive(bytes(done))
        self.assertTrue(self.control_events()[-1]['stopFailed'])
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

    async def test_idle_loop_parks_and_wakes_for_each_session(self):
        # Count only the control timer, leaving other channel tasks running.
        sleep = asyncio.sleep
        ticks = []

        async def record_sleep(delay):
            if delay == engine.CONTROL_TICK:
                ticks.append(delay)
            await sleep(delay)

        with unittest.mock.patch.object(engine.asyncio, 'sleep', record_sleep):
            for _ in range(2):
                await sleep(.03)  # let any last in-flight tick finish
                ticks.clear()
                await sleep(.04)
                self.assertFalse(ticks)
                await self.arm()
                self.assertIsNotNone(self.channel.control)
                self.channel.control['seen'] -= engine.CONTROL_UI_TIMEOUT + 1
                async with asyncio.timeout(1):
                    while self.channel.control is not None:
                        await sleep(.01)
                self.assertTrue(ticks)
                self.assertIn('无响应', self.control_events()[-1]['message'])

    async def test_uart_switch_and_invalid_rate(self):
        await self.arm()
        await self.command('motorControl', dict(op='setpoint', values=dict(p=0, v=0, kp=0, kd=0, t=0), hz=500))
        self.assertIn('1–100', self.errors()[-1])
        self.channel.receive(packet(21, a=1, x=115200))
        self.assertIsNone(self.channel.control)

    async def test_stop_during_streaming_on_single_write_link(self):
        self.transport = self.channel.transport = SingleWriteTransport(self.channel)
        for request in ('stop', 'disconnect'):
            with self.subTest(request=request):
                self.channel.ready = True
                self.channel.transport = self.transport
                self.transport.writes.clear()
                await self.arm(dict(profile='c620', id=1, canPort=1))
                await self.command('motorControl', dict(op='setpoint', values=dict(raw=3000), hz=100))
                await asyncio.sleep(.2)
                if request == 'stop':
                    await self.command('motorControl', dict(op='stop'))
                else:
                    await self.channel.disconnect()
                await asyncio.sleep(.05)
                self.assertEqual(self.transport.collisions, 0)
                self.assertTrue(self.control_events()[-1]['stopSent'])
                stop_index = max(i for i, p in enumerate(self.transport.writes)
                                 if p[1] == mc.GUARD_COMMAND and p[2] == mc.GUARD_STOP)
                after = self.transport.writes[stop_index + 1:]
                # Only the direct zero frame follows the guard stop: no setpoint, no renewal.
                self.assertEqual([(u32(p, 4), p[8:16]) for p in after], [(0x200, bytes(8))])

    async def test_enable_failure_releases_control(self):
        await self.command('developerMode', True)
        original = self.transport.write
        async def fail_enable(p):
            if p[1] == 0x10 and p[15] == 0xFC:
                raise ConnectionError('write failed')
            await original(p)
        self.transport.write = fail_enable
        await self.command('motorControl', dict(op='arm', key='k', target=DM))
        self.assertIsNone(self.channel.control)
        self.assertFalse(self.control_events()[-1]['armed'])
        self.assertIn('使能', self.errors()[-1])
        self.assertEqual(self.transport.guards()[-1][2], mc.GUARD_STOP)
        count = len(self.transport.writes)
        await asyncio.sleep(.15)
        self.assertEqual(len(self.transport.writes), count)  # no renewals continue

    async def test_close_cancels_pending_arm_and_empty_args(self):
        await self.command('developerMode', True)
        await self.command('motorControl')  # empty arguments: an error, not IndexError
        self.assertIn('参数无效', self.errors()[-1])
        self.transport.busy_arms = 1000
        self.channel.submit('motorControl', [dict(op='arm', key='k', target=DM)])
        await asyncio.sleep(.1)
        self.assertTrue(self.channel.control_tasks)
        await self.channel.close()
        self.assertFalse(self.channel.control_tasks)
        self.assertIsNone(self.channel.control)
        self.channel = Channel(lambda *x: None)  # tearDown closes a fresh one

    async def test_submit_bypasses_command_queue(self):
        await self.arm()
        self.channel.busy = True  # e.g. Wi-Fi configuration in progress
        self.channel.submit('motorControl', [dict(op='stop')])
        await asyncio.sleep(.02)
        self.assertIsNone(self.channel.control)


if __name__ == '__main__':
    unittest.main()
