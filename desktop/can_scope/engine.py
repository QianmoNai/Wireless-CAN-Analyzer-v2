"""One serialized control owner per channel, isolated from Qt's render thread."""
import asyncio
from collections import deque
from dataclasses import dataclass
import json
import logging
import re
import time
from .protocol import TX_CANCELLED_STATUS, tx_cancelled, WriteRefused, packet, u32, setting_command, can_command, ipv4, device_settings_command, device_settings_status, ble_pairing_command, ble_pairing_status, wifi_commands
from .transports import BleTransport, LanTransport, scan_ble, discover
from .usb_transport import UsbTransport, scan_usb, usb_identity, resolve_usb
from .polling_status import message as polling_message
from .i18n import raw
from . import motor_control as mc
from . import host_wifi

LOG = logging.getLogger('can_scope')
# A worker that fails more than this often within the window is not restarted again.
WORKER_RESTARTS = 3
WORKER_FAILURE_WINDOW = 60

FIRMWARE_COMMANDS = ('firmwareUpdate', 'usbFlash')


UART_ACK_TIMEOUT = 3.0
RX_BATCH_BYTES = 16 * 1024
RX_BATCH_SECONDS = .004
USB_WIFI_STATUS_TIMEOUT = 2.0
USB_WIFI_CLEAR_TIMEOUT = 10.0
USB_WIFI_POLL_SECONDS = .2
# Developer-mode motor control. The device guard trips after 300 ms without a
# renewal; renew three times per window. A page that stops sending keepalives
# (reload, crash, hang) releases control from the Python side.
CONTROL_TICK = .005
GUARD_RENEW_SECONDS = .1
# The first renewal's OK must come back while the lease it renewed is still
# running: the device processed it no earlier than it was sent, so an answer
# within this window (the 300 ms lease less a margin for the enable frame and
# the next renewal) proves the lease is live. A later OK may describe a lease
# that has already expired, with its trip notice still on the way.
FIRST_RENEW_REPLY_SECONDS = .25
CONTROL_UI_TIMEOUT = 3.0  # hidden Chromium pages throttle timers to ~1 Hz
CONTROL_STOP_TIMEOUT = .5
GUARD_BUSY_WAIT = 2.0


@dataclass
class PendingCanTx:
    channel: int
    fd_parts: tuple
    received: int = 0
    deadline: float | None = None
    status: str = ''

    def receive_fd(self, event):
        index = event[8]
        if self.status or not event[2] & 0x80 or index >= len(self.fd_parts):
            return
        part = self.fd_parts[index]
        if event[2] & 0x3f != part[2] or event[3:16] != part[3:16]:
            return
        if event[2] & 0x40:
            self.status = 'CAN FD 发送失败'
        else:
            self.received |= 1 << index
            if self.received == (1 << len(self.fd_parts)) - 1:
                self.status = 'CAN 发送成功（已收到 ACK）'


class Channel:
    def __init__(self, emit, saved=None, save=lambda x: None):
        self.emit, self.save = emit, save
        self.saved = dict(saved or {})
        self.saved.pop('fp', None)
        self.saved.pop('token', None)
        self.mode = self.saved.get('mode', 'ble')
        self.transport = None
        self.ready = False
        self.epoch = 0
        self.name = self.saved.get('name', 'ESP32-CAN')
        # Which analyzer the cached name belongs to, and the connection epoch
        # in which the current connection reported its own name.
        self.name_target = self.saved.get('name_target', '')
        self.name_epoch = -1
        self.address = self.saved.get('address', '')
        self.devices = {}
        self.commands = asyncio.Queue(32)
        self.packets = deque(maxlen=512)
        self.controls = deque(maxlen=64)
        self.dropped = 0
        self.polls = {}
        self.query_metrics = {}
        self.uart = False
        self.waiters = {}
        self.pending_tx = {}
        self.uart_task = None
        self.uart_job = None
        self.uart_progress = None
        self.uart_cancelled = deque(maxlen=32)
        self.token = 0x20000000
        self.revision = 1000
        self.detail = ''
        self.roster = []
        self.signature = None
        self.applied_mode = 0
        self.monitor_visible = True
        self.channel_visible = True
        # The cross-device home tab shows every channel's online/temperature
        # summary, so each channel keeps its full roster in quiet mode there.
        self.home_visible = False
        self.subscription = None
        self.applied_roster = []
        self.capabilities = 0
        self.max_hz = 0
        self.ui_pending = False
        self.control_pending = False
        self.deliveries = {}
        self.delivery_token = 0
        self.tasks = []
        self.task_failures = deque()
        # Set when the command worker failed too often and was not restarted.
        self.owner_stopped = False
        self.owner_stopped_notice = 0.0
        self.closed = False
        self.busy = False
        self.current = None
        self.updating_firmware = False
        self.ota_queued = False
        self.ota_state = None
        self.ota_ui_dirty = False
        self.wifi_diagnostics = None
        self.usb_wifi_waiter = None
        self.usb_wifi_operation = None
        self.developer = False
        self.control = None
        self.control_started = asyncio.Event()
        # A trip event seen while an arm is waiting for its reply. The reply
        # and the trip can arrive in one receive batch, before control_arm()
        # resumes and installs the session.
        self.arming = False
        self.arm_trip = None
        # Every submitted arm gets a sequence number. A stop or developer mode
        # switch-off, at the moment it is submitted, invalidates every arm
        # submitted before it, also one still waiting for the control lock or
        # with its enable frame waiting for the write lock.
        self.arm_seq = 0
        self.stop_seq = 0
        self.stop_reason = ''
        self.control_lock = asyncio.Lock()
        # Serializes every transport write of this channel (owner, UART,
        # motor control): one write in flight, in submission order.
        self.write_lock = asyncio.Lock()
        self.control_tasks = set()
        self.host_wifi_task = None

    def enable_wifi_diagnostics(self, log, slot=1):
        from .wifi_diagnostics import WifiDiagnostics
        self.wifi_diagnostics = WifiDiagnostics(self, log, slot)

    def start(self):
        for worker in (self.owner, self.flush, self.maintenance, self.control_loop):
            self.spawn(worker)
        if self.wifi_diagnostics:
            self.spawn(self.wifi_diagnostics.run)

    def spawn(self, worker):
        task = asyncio.create_task(worker(), name=f'channel {worker.__name__}')
        self.tasks.append(task)
        task.add_done_callback(lambda done: self.worker_stopped(done, worker))
        return task

    def worker_stopped(self, task, worker):
        """A background worker ended on its own: log it, restart it, tell the user."""
        if task in self.tasks:
            self.tasks.remove(task)
        if self.closed or task.cancelled() or task.exception() is None:
            return
        exc = task.exception()
        LOG.error('channel worker %s stopped', worker.__name__, exc_info=(type(exc), exc, exc.__traceback__))
        now = time.monotonic()
        while self.task_failures and now - self.task_failures[0] > WORKER_FAILURE_WINDOW:
            self.task_failures.popleft()
        self.task_failures.append(now)
        if len(self.task_failures) > WORKER_RESTARTS:
            if worker == self.owner:
                self.stop_commands()
            self.emit('error', dict(message='后台任务反复出错，已停止自动恢复；请删除设备后重新添加。详情已写入日志'))
            return
        self.spawn(worker)
        self.emit('error', dict(message='后台任务出错，已自动恢复；详情已写入日志'))

    def stop_commands(self):
        """The command worker is gone for good: refuse new commands and drop queued ones.

        Upgrades that never started are reported as not started, so the page
        and the remove-device check stop waiting for them; an upgrade already
        running keeps its protection.
        """
        self.owner_stopped = True
        while not self.commands.empty():
            name, args, _ = self.commands.get_nowait()
            if name in FIRMWARE_COMMANDS:
                self.ota_not_started(args, '后台任务已停止，升级未开始', name)
        if not self.updating_firmware:
            self.ota_queued = False

    def next_token(self):
        self.token = (self.token + 1) & 0x7fffffff
        return self.token

    def persist(self):
        self.saved.update(mode=self.mode, name=self.name, name_target=self.name_target, address=self.address)
        self.save(dict(self.saved))

    def state(self, value, message):
        self.emit('state', dict(value=value, message=message, name=self.name, transport=self.mode,
                                **self.ota_identity()))

    def ota_identity(self):
        """Which connection a Wi-Fi OTA request was confirmed for (see firmwareUpdate)."""
        wifi = self.mode == 'wifi'
        return dict(epoch=self.epoch, ip=self.saved.get('ip', '') if wifi else '',
                    device=self.saved.get('id', '') if wifi else '')

    def network_state(self):
        self.emit('networkMode', dict(mode=self.mode, busy=self.busy, paired=False,
                                      authenticated=False, ip=self.saved.get('ip', '')))

    def ota_not_started(self, args, message, name='firmwareUpdate'):
        from .firmware_update import OtaState
        from .usb_flash import UsbFlashState
        state = UsbFlashState() if name == 'usbFlash' else OtaState()
        state.finish('cancelled_before_commit', message+('；本次未写入设备' if name == 'usbFlash' else '；本次未提交启动切换'))
        self.emit('otaResult', dict(state.payload(), operation=args[1] if len(args)>1 else 0))

    UI_NOTIFICATIONS = ('dashboard', 'setMonitorVisible', 'setChannelVisible', 'setHomeVisible', 'showDetail', 'leaveDetail')

    def update_ui_state(self, name, args):
        """Validate and retain desired state without writing to the device."""
        changed, removed = False, []
        if name == 'dashboard':
            if len(args) != 1:
                raise ValueError('电机列表无效')
            rows = json.loads(args[0])
            if (not isinstance(rows, list) or len(rows) > 32 or
                    any(not isinstance(m, dict) or not isinstance(m.get('key'), str) for m in rows)):
                raise ValueError('电机列表无效')
            signature = [(m['key'], m.get('sampleHz', 100), m.get('portFeedback', False)) for m in rows]
            keys = {m['key'] for m in rows}
            self.roster = rows
            changed = signature != self.signature
            self.signature = signature
            for key, (identifier, hz, _) in list(self.polls.items()):
                if key not in keys:
                    self.polls.pop(key, None)
                    self.query_metrics.pop(key, None)
                    removed.append([key, identifier, False, hz])
            if self.detail and self.detail not in keys:
                self.detail = ''
                changed = True
        elif name in ('setMonitorVisible', 'setChannelVisible', 'setHomeVisible'):
            if len(args) != 1 or type(args[0]) is not bool:
                raise ValueError('页面状态无效')
            field = {'setMonitorVisible': 'monitor_visible', 'setChannelVisible': 'channel_visible',
                     'setHomeVisible': 'home_visible'}[name]
            changed = getattr(self, field) != args[0]
            setattr(self, field, args[0])
        elif name == 'showDetail':
            if len(args) != 1 or args[0] not in [m['key'] for m in self.roster]:
                raise ValueError('电机不在当前列表')
            changed = self.detail != args[0]
            self.detail = args[0]
        elif name == 'leaveDetail':
            if args:
                raise ValueError('页面状态无效')
            changed = bool(self.detail)
            self.detail = ''
        return changed, removed

    def reconcile_ota_ui(self):
        dirty, self.ota_ui_dirty = self.ota_ui_dirty, False
        if dirty and self.ready and not self.closed:
            self.enqueue('subscribe', [])

    def submit(self, name, args):
        if self.closed:
            return
        if name == 'hostWifiScan':
            # The computer scans with its own adapter; no device link, write
            # lock or command queue is involved, so it never waits behind a
            # connect or OTA and works before any device is connected.
            if self.host_wifi_task is None or self.host_wifi_task.done():
                self.host_wifi_task = asyncio.create_task(self.host_wifi_scan())
                self.control_tasks.add(self.host_wifi_task)
                self.host_wifi_task.add_done_callback(self.control_tasks.discard)
            return
        if name in ('developerMode', 'motorControl'):
            # Out of band: a stop never waits behind scans, ACK waits or OTA.
            args = self.control_submitted(name, args)
            task = asyncio.create_task(self.control_command(name, args, submitted=True))
            self.control_tasks.add(task)
            task.add_done_callback(self.control_tasks.discard)
            return
        if name == 'disconnectAll':
            if self.updating_firmware or self.ota_queued:
                return
            name = 'disconnect'
        if (self.updating_firmware or self.ota_queued) and name in self.UI_NOTIFICATIONS:
            changed, _ = self.update_ui_state(name, args)
            self.ota_ui_dirty |= changed
            return
        if (self.updating_firmware or self.ota_queued) and name not in ('disconnect', 'delivered', 'networkState'):
            if name in FIRMWARE_COMMANDS:
                self.ota_not_started(args, '已有固件升级任务，本次未开始', name)
                return
            self.emit('error', dict(message='固件升级进行中，请等待完成'))
            return
        if self.busy and name in ('send', 'deviceSettings', 'blePair', 'uartSend',
                                  'manual', 'setPolling', 'subscribe', 'connectionMode'):
            self.emit('error', dict(message='Wi-Fi 配置进行中，请等待完成后再操作'))
            return
        if name == 'uartCancel':
            if self.uart_job and args == [self.uart_job['id']]:
                self.uart_job['stop'] = '已停止后续发送，已提交的字节可能仍在输出'
            elif len(args) == 1 and type(args[0]) is int:
                self.uart_cancelled.append(args[0])
            return
        if name == 'delivered':
            if not args:  # Explicit page-load reset only; callbacks carry tokens.
                self.deliveries.clear()
                self.ui_pending = self.control_pending = False
            elif len(args) == 1:
                lane = self.deliveries.pop(args[0], None)
                if lane == 'control':self.control_pending = False
                elif lane == 'data':self.ui_pending = False
            return
        if name == 'networkState':
            self.network_state()
            return
        if name in self.UI_NOTIFICATIONS:
            changed, removed = self.update_ui_state(name, args)
            for arguments in removed:
                self.enqueue('setPolling', arguments)
            if changed:
                self.enqueue('subscribe', [])
            return
        if name == 'disconnect':
            # Interrupt a scan/connect/ACK wait; no old queued writes survive.
            if self.current:
                self.current.cancel()
            while not self.commands.empty():
                queued_name, queued_args, _ = self.commands.get_nowait()
                if queued_name in FIRMWARE_COMMANDS:
                    self.ota_not_started(queued_args, '已取消排队的升级', queued_name)
            self.ota_queued = False
            self.enqueue(name, args)
            return
        if name in FIRMWARE_COMMANDS:
            self.ota_queued = True
        # enqueue() has already reported an upgrade it refused while the worker is stopped.
        if not self.enqueue(name, args) and name in FIRMWARE_COMMANDS and self.ota_queued:
            self.ota_queued = False
            self.ota_not_started(args, '命令队列已满，升级未开始', name)

    def enqueue(self, name, args):
        if self.owner_stopped:
            if name in FIRMWARE_COMMANDS:
                if not self.updating_firmware:
                    self.ota_queued = False
                self.ota_not_started(args, '后台任务已停止，升级未开始', name)
            elif time.monotonic() - self.owner_stopped_notice > 5:
                # Background renewals also land here; tell the user at most every few seconds.
                self.owner_stopped_notice = time.monotonic()
                self.emit('error', dict(message='后台任务已停止，请删除设备后重新添加'))
            return False
        try:
            self.commands.put_nowait((name, args, self.epoch))
            return True
        except asyncio.QueueFull:
            if name == 'uartSend':
                self.uart_progress = dict(id=args[0] if args else 0, confirmed=0, total=0, done=True, message='命令队列已满，未发送')
            elif name == 'setPolling' and len(args)==4:
                self.emit('queryState',dict(key=args[0],enabled=args[0] in self.polls,
                                           message='命令队列已满，查询配置未提交，保持已确认状态'))
            self.emit('error', dict(message='命令队列已满，请等待当前操作完成'))

    async def owner(self):
        while not self.closed:
            name, args, epoch = await self.commands.get()
            if epoch != self.epoch and name not in ('disconnect', 'connectionMode'):
                if name in FIRMWARE_COMMANDS:
                    self.ota_queued = False
                    self.ota_not_started(args, '连接已变化，升级未开始', name)
                continue
            started = False
            async def run_command():
                nonlocal started
                started = True
                await self.handle(name, args)
            self.current = asyncio.create_task(run_command())
            try:
                await self.current
            except asyncio.CancelledError:
                if name in FIRMWARE_COMMANDS and not started:
                    self.ota_queued = False
                    self.ota_not_started(args, '已取消尚未启动的升级', name)
                if self.closed:
                    return
            except Exception as e:
                if name == 'uartSend':
                    self.uart_progress = dict(id=args[0] if args else 0, confirmed=0, total=0, done=True, message=str(e))
                self.emit('error', dict(message=str(e) or type(e).__name__))
                if name in ('connect', 'connectLan', 'scan'):
                    await self.disconnect('操作失败，请重新连接')
            finally:
                self.current = None

    async def write(self, p, control=None, deadline=None):
        async with self.write_lock:
            if not self.ready or not self.transport:
                raise ConnectionError('请先连接设备')
            # Streaming setpoints and renewals belong to one control session:
            # once control_release() cleared it, or a stop was submitted for
            # it, none may follow its stop.
            def allowed():
                return ((control is None or (self.control is control and
                                             control.get('seq', float('inf')) > self.stop_seq)) and
                        (deadline is None or time.monotonic() < deadline))
            if not allowed():
                return False
            if control is None and deadline is None:
                await self.transport.write(p)
                return True
            # The transport may wait on its own lock (the LAN heartbeat, a
            # GATT write in flight): it checks again after that last lock,
            # right before the frame reaches the link.
            try:
                await self.transport.write(p, gate=allowed)
            except WriteRefused:
                return False
            return True

    async def acknowledge(self, p, kind, key, timeout=2):
        future = asyncio.get_running_loop().create_future()
        self.waiters[(kind, key)] = future
        try:
            await self.write(p)
            return await asyncio.wait_for(future, timeout)
        finally:
            self.waiters.pop((kind, key), None)

    async def handle(self, name, args):
        if name == 'wifiDiagnostics' and self.wifi_diagnostics:
            await self.wifi_diagnostics.poll()
        elif name == 'connectionMode':
            if args[0] not in ('ble', 'wifi', 'usb'):
                raise ValueError('无效连接方式')
            await self.disconnect('已切换连接方式')
            self.mode = args[0]
            self.persist()
            # disconnect() reported the old mode; publish the new one too.
            self.state('idle', '已切换连接方式')
            self.network_state()
        elif name == 'disconnect':
            await self.disconnect()
        elif name == 'scan':
            if len(args) > 1 or (args and type(args[0]) is not bool):
                raise ValueError('串口搜索选项无效')
            if self.ready:
                return
            self.state('scanning', '正在搜索设备…')
            self.emit('scanStart', {})
            if self.mode == 'usb':
                await scan_usb(lambda d: self.emit('device', d), include_all=bool(args and args[0]))
            elif self.mode == 'wifi':
                def found_wifi(device):
                    self.devices[device['address']] = device
                    self.emit('device', device)
                await discover(None, found_wifi)
            else:
                self.devices = await scan_ble(lambda d: self.emit('device', d))
            self.state('idle', '搜索完成；可选择设备连接')
        elif name in ('connect', 'connectLan', 'reconnect'):
            expected_usb_identity = None
            if name == 'reconnect':
                target = 'wifi:'+self.saved.get('ip', '') if self.mode == 'wifi' else 'usb:'+self.saved.get('usb_port', '') if self.mode == 'usb' else self.address
                if self.mode == 'usb' and self.saved.get('usb_identity') is not None:
                    expected_usb_identity = self.saved['usb_identity']
                    target = 'usb:'+await resolve_usb(expected_usb_identity)
            else:
                target = ('wifi:' if name == 'connectLan' else '') + args[0]
            if not target or target in ('wifi:', 'usb:'):
                raise ValueError('尚未保存连接地址，请先扫描')
            await self.disconnect('准备连接')
            generation = self.epoch
            def received(p):
                if generation == self.epoch:
                    self.receive(p)
            def lost(message):
                if generation == self.epoch:
                    self.submit('disconnect', [])
                    self.emit('error', dict(message=message))
            self.state('connecting', '正在连接设备…')
            name_key = target
            try:
                if target.startswith('usb:'):
                    self.mode = 'usb'
                    self.transport = UsbTransport(received, lost)
                    await self.transport.connect(target[4:])
                    identity = await usb_identity(target[4:])
                    if expected_usb_identity is not None and identity != expected_usb_identity:
                        raise ConnectionError('USB 设备在连接过程中发生变化，请重新扫描')
                    if identity is not None:
                        name_key = 'usb-id:' + json.dumps(identity, sort_keys=True)
                    self.saved['usb_port'] = target[4:]
                    if identity is not None:
                        self.saved['usb_identity'] = identity
                    else:
                        self.saved.pop('usb_identity', None)
                elif target.startswith('wifi:'):
                    self.mode = 'wifi'
                    selected = self.devices.get(target, {})
                    identity = selected.get('id') if isinstance(selected, dict) else None
                    if identity is None and self.saved.get('ip') == target[5:]:
                        identity = self.saved.get('id')
                    # Association/DHCP and the embedded TLS accept loop may
                    # still be settling after a mode change. Retry connection
                    # setup only; a connected session never replays CAN writes.
                    for attempt in range(3):
                        self.transport = LanTransport(received, lost)
                        try:
                            await self.transport.connect(
                                target[5:], None, None, identity=identity,
                            )
                            break
                        except (TimeoutError, ConnectionRefusedError, ConnectionResetError):
                            await self.transport.close()
                            if attempt == 2:
                                raise
                            self.state('connecting', f'等待 Wi-Fi 就绪，正在重试连接（{attempt+2}/3）…')
                            await asyncio.sleep(1)
                    self.saved['ip'] = target[5:]
                    if identity:
                        name_key = 'wifi-id:' + identity
                        self.saved['id'] = identity
                    else:
                        self.saved.pop('id', None)
                else:
                    self.mode = 'ble'
                    self.transport = BleTransport(received, lost)
                    await self.transport.connect(self.devices.get(target, target))
                    if self.address and self.address != target:
                        for key in ('id', 'fp', 'token', 'ip'):
                            self.saved.pop(key, None)
                    self.address = target
                if name_key != self.name_target and self.name_epoch != generation:
                    # Another analyzer that has not reported its name yet:
                    # never carry over the previous analyzer's name.
                    found = self.devices.get(target)
                    scanned = found.get('name') if isinstance(found, dict) else getattr(found, 'name', None)
                    self.name = scanned if isinstance(scanned, str) and 0 < len(scanned) <= 32 else 'ESP32-CAN'
                self.name_target = name_key
                self.ready = True
                self.persist()
                self.state('ready', '已连接')
                self.network_state()
            except BaseException:
                await self.disconnect('连接未完成')
                raise
        elif name == 'firmwareUpdate':
            from .firmware_update import install, read_image, validate_image, OtaState
            if self.updating_firmware:
                raise ValueError('固件升级进行中')
            self.ota_queued = False
            self.updating_firmware = True
            state = self.ota_state = OtaState()
            operation = args[1] if len(args) > 1 else 0
            def progress(message):
                if self.ota_state is state and not state.outcome:
                    self.emit('otaProgress', dict(state.payload(), message=message, operation=operation))
            try:
                if not self.ready or self.mode != 'wifi':
                    raise ValueError('请先通过 Wi-Fi 连接需要升级的分析仪')
                # The window binds the request to the connection the user
                # confirmed; a reconnect to another analyzer must not inherit it.
                if len(args) > 2 and args[2] != self.ota_identity():
                    raise ValueError('目标设备已变化（重新连接或换了分析仪），请重新选择设备')
                target = {k: self.saved[k] for k in ('id', 'ip') if k in self.saved}
                image = validate_image(args[0]) if type(args[0]) is bytes else await asyncio.to_thread(read_image, args[0])
                state.target_build = image[176:208].hex()
                progress('镜像预检通过，正在暂停采集')
                await self.disconnect('已暂停采集，准备更新固件')
                await install(target, image, progress, state)
            except asyncio.CancelledError:
                state.cancelled()
                raise
            except Exception as exc:
                state.failed(exc)
            finally:
                self.updating_firmware = False
                self.emit('otaResult', dict(state.payload(), operation=operation))
                self.reconcile_ota_ui()
        elif name == 'usbFlash':
            from .firmware_update import validate_image
            from .usb_flash import install as usb_install, UsbFlashState
            if self.updating_firmware:
                raise ValueError('固件升级进行中')
            self.ota_queued = False
            self.updating_firmware = True
            state = self.ota_state = UsbFlashState()
            operation = args[1] if len(args) > 1 else 0
            def progress(message):
                if self.ota_state is state and not state.outcome:
                    self.emit('otaProgress', dict(state.payload(), message=message, operation=operation))
            try:
                if self.mode != 'usb':
                    raise ValueError('请先把该设备切换到 USB直连')
                if type(args[0]) is not bytes:
                    raise ValueError('固件镜像参数无效')
                image = validate_image(args[0])
                state.target_build = image[176:208].hex()
                # Recovery does not need an application session: a device whose
                # application no longer starts still answers the ROM loader.
                # Use only the port this channel last connected to.
                transport_port = getattr(getattr(self.transport, 'port', None), 'port', '') if self.ready else ''
                port = transport_port or self.saved.get('usb_port', '')
                identity = self.saved.get('usb_identity')
                if not port and identity is None:
                    raise ValueError('该设备还没有通过 USB直连 连接过，请先扫描连接一次')
                progress('镜像预检通过，正在暂停采集' if self.ready else '设备未连接，按上次连接的 USB 设备进入下载模式')
                await self.disconnect('已暂停采集，准备 USB 烧录')
                if identity is not None:
                    port = await resolve_usb(identity)
                progress('USB 端口：' + port)
                await usb_install(port, image, progress, state)
            except asyncio.CancelledError:
                state.cancelled()
                raise
            except Exception as exc:
                state.failed(exc)
            finally:
                self.updating_firmware = False
                self.emit('otaResult', dict(state.payload(), operation=operation))
                self.reconcile_ota_ui()
            if state.outcome == 'verified' and not self.closed:
                # Give the restarted chip time to re-enumerate, then reuse the
                # identity-checked reconnect path. Its HELLO proves the new
                # application runs; it never resends commands.
                await asyncio.sleep(2)
                self.enqueue('reconnect', [])
        elif name == 'deviceSettings':
            if len(args) != 1 or not isinstance(args[0], dict) or set(args[0]) - {'network', 'data', 'baud'}:
                raise ValueError('设备设置参数无效')
            command = device_settings_command(**args[0], token=self.next_token())
            result = device_settings_status(await self.acknowledge(command, 22, self.token))
            self.emit('deviceSettings', result)
            if result['status'] not in (0, 1):
                raise ValueError('设备未保存设置，状态码 '+str(result['status']))
            return result
        elif name == 'blePair':
            if len(args) != 1 or type(args[0]) is not int or args[0] not in (1, 2, 3, 4):
                raise ValueError('蓝牙授权操作无效')
            token = self.next_token()
            result = ble_pairing_status(await self.acknowledge(ble_pairing_command(args[0], token), 25, token))
            self.emit('blePairing', result)
            if result['status']:
                raise ValueError('设备未接受蓝牙授权操作，状态码 '+str(result['status']))
            return result
        elif name == 'uartSend':
            if (len(args) != 2 or type(args[0]) is not int or not 0 < args[0] <= 0x7fffffff
                    or not isinstance(args[1], str) or not 2 <= len(args[1]) <= 8192):
                raise ValueError('UART 发送参数无效')
            try:
                data = bytes.fromhex(args[1])
            except ValueError:
                raise ValueError('UART 十六进制数据无效') from None
            if not 1 <= len(data) <= 4096:
                raise ValueError('发送长度须为 1–4096 字节')
            if not self.ready or not self.uart:
                raise ValueError('请先连接 UART 设备')
            if self.uart_task and not self.uart_task.done():
                raise ValueError('上一笔 UART 发送尚未结束')
            job = dict(id=args[0], data=data, confirmed=0, stop='')
            if args[0] in self.uart_cancelled:
                self.uart_cancelled.remove(args[0])
                self.uart_update(job, done=True, message='已停止，未发送')
                return
            self.uart_job = job
            self.uart_task = asyncio.create_task(self.send_uart(job))
        elif name == 'send':
            command = setting_command(args[0])
            if command[1] == 0x18 and not self.uart:
                raise ValueError('请先在设备设置选择 UART 数据')
            if command[1] == 0x12 and self.uart:
                raise ValueError('UART 模式不支持设置 CAN 波特率')
            if command[1] == 0x18 and self.uart_job:
                raise ValueError('UART 批量发送进行中')
            await self.write(command)
            if command[1] == 0x12:
                # The firmware stops queries before applying a CAN bitrate.
                # Read-only settings, names and compatibility commands do not
                # cancel the user's confirmed query leases. UART selection
                # and transport loss clear them when those changes arrive.
                for key in self.polls:
                    self.emit('queryState', dict(key=key, enabled=False,
                                                message='正在应用 CAN 波特率，查询已停止'))
                self.polls.clear()
                self.query_metrics.clear()
            self.emit('writeDone', dict(success=True))
        elif name == 'manual':
            if self.uart:raise ValueError('当前为 UART 数据，请在设备设置切回 CAN')
            if len(self.pending_tx) >= 16:
                raise ValueError('待确认发送过多，请等待结果')
            token = self.next_token()
            p = can_command(**args[0], token=token)
            fd_parts = tuple(p) if isinstance(p, (list, tuple)) else ()
            pending = PendingCanTx(args[0].get('channel', 1), fd_parts)
            self.pending_tx[token] = pending
            self.emit('manualResult', dict(token=token, status='等待 CAN 发送结果'))
            try:
                for fragment in fd_parts or (p,):
                    await self.write(fragment)
            except BaseException:
                if self.pending_tx.pop(token, None) is not None:
                    self.emit('manualResult', dict(token=token, status='提交失败；结果未知'))
                raise
            pending.deadline = time.monotonic() + 3
            self.finish_manual(token, pending)
        elif name == 'setPolling':
            key, identifier, enabled, hz = args
            try:
                if self.uart:raise ValueError('UART 模式不支持 CAN 查询')
                if not self.capabilities & 8:
                    raise ValueError('当前固件不支持定时查询')
                if type(identifier) is not int or not 1 <= identifier <= 0x7fe or type(hz) is not int or not 1 <= hz <= 1000:
                    raise ValueError('查询 ID 或频率无效')
                if enabled and (key not in [m['key'] for m in self.roster] or json.loads(key)['id'] != identifier):
                    raise ValueError('查询对象不在当前电机列表')
                if enabled and any(k != key and p[0] == identifier for k, p in self.polls.items()):
                    raise ValueError('此电机 ID 已开启查询')
                self.polls.pop(key, None)
                self.query_metrics.pop(key, None)
                result = await self.acknowledge(packet(0x14, x=identifier, y=hz if enabled else 0, token=self.next_token()), 8, self.token)
                if result[2] != (0 if enabled else 1):
                    raise ValueError('设备未接受查询配置，状态码 '+str(result[2]))
                if enabled:
                    self.polls[key] = (identifier, hz, time.monotonic())
                self.emit('queryState', dict(key=key, enabled=enabled, message=f'{hz} Hz · 已确认' if enabled else '查询已关闭'))
            except Exception:
                retained = key in self.polls
                self.emit('queryState', dict(key=key, enabled=retained, message='配置未应用，保持原查询' if retained else '未确认，停止续租；设备最多 3 秒后到期'))
                raise
        elif name == 'renew':
            if self.ota_queued or self.updating_firmware:
                return
            if not self.ready:
                return
            for key, (identifier, hz, previous) in list(self.polls.items()):
                if time.monotonic()-previous < 1:
                    continue
                try:
                    result = await self.acknowledge(packet(0x14, x=identifier, y=hz, token=self.next_token()), 8, self.token)
                    if result[2] != 0:
                        raise ValueError('设备停止查询')
                    self.polls[key] = (identifier, hz, time.monotonic())
                except Exception:
                    self.polls.pop(key, None)
                    self.query_metrics.pop(key, None)
                    self.emit('queryState', dict(key=key, enabled=False, message='查询确认超时，已停止续租'))
        elif name in self.UI_NOTIFICATIONS:
            changed, _ = self.update_ui_state(name, args)
            if self.updating_firmware or self.ota_queued:
                self.ota_ui_dirty |= changed
            elif changed:
                await self.subscribe()
        elif name == 'subscribe':
            await self.subscribe()
        elif name == 'wifiConfigure':
            if not self.ready or not isinstance(self.transport, (BleTransport, UsbTransport)):
                raise ValueError('请先通过 BLE 或 USB 连接设备')
            if isinstance(self.transport, UsbTransport):
                operation = args[0]
                if operation not in (1, 6):
                    raise ValueError('USB 直连仅支持读取和清除 Wi-Fi 配置；保存请使用 BLE')
                self.busy = True
                self.emit('wifiResult',dict(busy=True,message='正在通过 USB 直连处理 Wi-Fi 配置'))
                message = 'Wi-Fi 操作未完成'
                try:
                    async with asyncio.timeout(USB_WIFI_CLEAR_TIMEOUT if operation == 6 else USB_WIFI_STATUS_TIMEOUT):
                        result = await self.usb_wifi_request(1)
                        if operation == 6:
                            # Old firmware silently discarded USB CLEAR and
                            # then reported idle. Require a completion receipt
                            # before submitting this one-shot mutation.
                            if not result['clear_receipt']:
                                raise ValueError('当前固件不支持 USB 清除完成确认，请更新固件后再试')
                            if result['busy']:
                                raise ValueError('设备正在处理 Wi-Fi 操作，请稍后再试')
                            baseline = result['clear_sequence']
                            result = await self.usb_wifi_request(6)
                            while result['busy'] or result['clear_sequence'] == baseline:
                                if not result['clear_receipt']:
                                    raise ValueError('USB 清除完成响应无效，结果未知；请重新读取状态')
                                await asyncio.sleep(USB_WIFI_POLL_SECONDS)
                                result = await self.usb_wifi_request(1)
                            if not result['clear_receipt']:
                                raise ValueError('USB 清除完成响应无效，结果未知；请重新读取状态')
                            if result['error']:
                                raise ValueError('设备未清除 Wi-Fi 配置，错误码 '+str(result['error']))
                            if result['state'] != 0 or result['clear_sequence'] != (baseline + 1) & 0xffffffff:
                                raise ValueError('USB 清除完成响应无效，结果未知；请重新读取状态')
                            self.saved.pop('ip', None)
                            self.persist()
                            self.emit('wifiStatus', dict(result, cleared=True))
                            message = '设备 Wi-Fi 配置已清除'
                        else:
                            message = '已读取设备 Wi-Fi 状态' + ('；当前 IP '+result['ip'] if result['ip'] else '')
                except asyncio.CancelledError:
                    message = 'Wi-Fi 操作已取消；结果未知，请重新读取状态'
                    raise
                except TimeoutError as exc:
                    message = 'USB Wi-Fi 操作超时，结果未知；请重新读取状态'
                    raise TimeoutError(message) from exc
                except Exception as exc:
                    message = 'Wi-Fi 操作失败：'+(str(exc) or type(exc).__name__)
                    raise
                finally:
                    self.usb_wifi_waiter=None;self.busy=False;self.network_state()
                    self.emit('wifiResult',dict(busy=False,message=message))
                return
            # Reading status does not change the CAN transport. Keep confirmed
            # query leases for it; APPLY/CLEAR can reset the link and
            # intentionally stop them. Device SCAN (2) is retired: the
            # computer lists networks itself (hostWifiScan).
            operation = args[0] if args else None
            if operation not in (1, 5, 6):
                raise ValueError('无效配网操作；附近 Wi-Fi 由电脑扫描')
            if operation in (5, 6):
                self.polls.clear()
                self.query_metrics.clear()
            self.busy = True
            self.emit('wifiResult', dict(busy=True, message='正在配置 Wi-Fi'))
            message = 'Wi-Fi 操作未完成'
            handoff = operation == 5 and isinstance(self.transport, BleTransport)
            try:
                if handoff:
                    await asyncio.wait_for(
                        self.transport.provision(*args, self.network_status, handoff=True), 105)
                    # APPLY intentionally hands the radio from BLE to Wi-Fi;
                    # close this stale BLE channel and leave the user in the
                    # Wi-Fi transport ready to scan for the new IP.
                    self.mode = 'wifi'
                    self.persist()
                    await self.disconnect('Wi-Fi 已提交，请扫描局域网设备')
                    message = 'Wi-Fi 已更新，请扫描局域网设备连接'
                else:
                    await asyncio.wait_for(self.transport.provision(*args, self.network_status), 105)
                    message = '操作完成；局域网使用前请在设备设置切换到 Wi-Fi 模式'
            except asyncio.CancelledError:
                message = 'Wi-Fi 操作已取消；结果未知，请重新读取状态'
                raise
            except Exception as exc:
                message = 'Wi-Fi 操作失败：' + (str(exc) or type(exc).__name__)
                raise
            finally:
                self.busy = False
                self.network_state()
                self.emit('wifiResult', dict(busy=False, message=message))

    async def usb_wifi_request(self, operation):
        self.usb_wifi_waiter = asyncio.get_running_loop().create_future()
        self.usb_wifi_operation = operation
        try:
            await self.transport.write(bytes([operation])+bytes(19))
            return await asyncio.wait_for(self.usb_wifi_waiter, USB_WIFI_STATUS_TIMEOUT)
        finally:
            self.usb_wifi_waiter = None
            self.usb_wifi_operation = None

    def uart_update(self, job, done=False, message=''):
        # Overwrite progress until the next UI batch; no per-segment UI trip.
        self.uart_progress = dict(id=job['id'], confirmed=job['confirmed'],
                                  total=len(job['data']), done=done, message=message)

    async def send_uart(self, job):
        message = ''
        self.uart_update(job)
        try:
            for offset in range(0, len(job['data']), 12):
                # The serialized control owner gets the next write opportunity.
                while self.ready and not job['stop'] and (self.current or not self.commands.empty()):
                    await asyncio.sleep(.001)
                if job['stop'] or not self.ready or not self.uart:
                    message = job['stop'] or '连接或数据类型已改变，已停止发送'
                    break
                data = job['data'][offset:offset+12]
                token = self.next_token()
                p = bytearray(packet(0x18, a=len(data), token=token))
                p[4:4+len(data)] = data
                ack = await self.acknowledge(p, 20, token, UART_ACK_TIMEOUT)
                if ack[2] or ack[3] != len(data) or ack[4:4+len(data)] != data:
                    raise ValueError('设备未完成串口输出或确认内容不符，结果未知；未自动重发')
                job['confirmed'] += len(data)
                self.uart_update(job)
                await asyncio.sleep(0)
            message = message or job['stop']
        except asyncio.TimeoutError:
            message = '确认超时，当前分段结果未知；未自动重发'
        except asyncio.CancelledError:
            message = '连接断开；已提交分段结果未知，未自动重发'
        except Exception as exc:
            message = str(exc) or '通信失败，结果未知；未自动重发'
        finally:
            self.uart_update(job, done=True, message=message)
            if self.uart_job is job:
                self.uart_job = None

    async def subscribe(self):
        if self.ota_queued or self.updating_firmware:
            self.ota_ui_dirty = True
            return
        if not self.ready or self.uart:
            return
        supported = bool(self.capabilities & 128)
        port_feedback = any(m.get('portFeedback') for m in self.roster)
        self.emit('detailSupport', dict(supported=supported or port_feedback, maxHz=1000 if port_feedback else self.max_hz, channel=raw(self.name)))
        if not self.capabilities & 64:
            return
        detail_rows = [m for m in self.roster if m['key'] == self.detail] if self.detail else []
        if self.home_visible:
            # Same as Android's home page: quiet summaries for the full roster,
            # or the raw feed when the roster needs per-port feedback.
            mode, rows = (0, []) if port_feedback else (1, self.roster)
        elif port_feedback and self.channel_visible:
            mode, rows = 0, []
        elif not self.channel_visible:
            mode, rows = (3 if supported else 1), []
        elif detail_rows and supported:
            mode, rows = 2, detail_rows
        elif not self.monitor_visible:
            mode, rows = 1, self.roster
        else:
            mode, rows = 0, []
        hz = min(self.max_hz, max(1, int(rows[0].get('sampleHz', 100)))) if mode == 2 else 0
        signature = (mode, hz, tuple((m['key'], m['family']) for m in rows))
        if signature == self.subscription:
            return
        # A failed transaction may still have changed the device. Never reuse
        # the preceding signature after advancing the subscription revision.
        self.subscription = None
        self.revision += 1
        self.packets.clear()
        for slot, m in enumerate(rows):
            c = json.loads(m['key'])
            await self.write(packet(0x16, a=slot, b={'dji':0, 'dm':1, 'imu':2}[m['family']], x=c['id'], y=c['feedbackId'], token=self.revision))
        try:
            result = await self.acknowledge(packet(0x17, a=mode, b=len(rows), y=hz, token=self.revision), 10, self.revision)
            if result[2] != mode or result[3] != len(rows):
                raise ValueError('设备订阅响应与请求不符')
            self.applied_mode = result[2]
            self.subscription = signature
            self.applied_roster = list(rows)
            self.emit('telemetryMode', dict(mode=result[2], quiet=result[2] == 1, hz=u32(result, 8)))
        except asyncio.TimeoutError:
            self.emit('error', dict(message='订阅未确认，请切换页面重试'))

    def network_status(self, value):
        if value.get('id'):
            if not isinstance(value['id'], str) or not re.fullmatch(r'[0-9a-fA-F]{12}', value['id']):
                raise ValueError('设备标识无效')
            self.saved['id'] = value['id']
            if value.get('ip'):
                self.saved['ip'] = ipv4(value['ip'])
            self.persist()
        self.emit('wifiStatus', {k:v for k,v in value.items() if k not in ('token', 'fp')})
        self.network_state()

    def finish_manual(self, token, pending):
        # A device result can arrive before the last transport write returns.
        if pending.deadline is not None and pending.status and self.pending_tx.get(token) is pending:
            del self.pending_tx[token]
            self.emit('manualResult', dict(token=token, status=pending.status))

    def receive(self, p):
        if len(p) != 20 or p[0] != 1:
            return
        kind = p[1]
        if self.wifi_diagnostics and self.mode == 'wifi':
            if self.wifi_diagnostics.receive(p):return
        if kind == 26:return # Diagnostic extension never enters the GUI/data queues.
        if kind == 24:
            if p[2] <= 1 and p[3] <= 4 and not any(p[12:16]):
                ip='.'.join(str(x) for x in p[8:12]) if any(p[8:12]) else ''
                if ip:self.saved['ip']=ip;self.persist()
                self.emit('networkMode',dict(mode=self.mode,busy=self.busy,paired=False,authenticated=False,ip=ip))
            return
        if kind == 23:
            if p[2] <= 9 and p[3] <= 4 and p[4] <= 1 and not p[5] & ~1 and not any(p[6:8]) and (p[5] & 1 or not any(p[12:16])):
                ip='.'.join(str(x) for x in p[8:12]) if any(p[8:12]) else ''
                value=dict(state=p[3],error=p[2],busy=bool(p[4]),ip=ip,transport='usb',
                           clear_receipt=bool(p[5] & 1),clear_sequence=u32(p,12))
                self.emit('wifiStatus',value)
                if self.usb_wifi_waiter and not self.usb_wifi_waiter.done():self.usb_wifi_waiter.set_result(value)
            return
        if (kind == 18 and p[2] and self.mode == 'usb' and self.usb_wifi_waiter
                and p[3] == self.usb_wifi_operation and isinstance(self.transport, UsbTransport)
                and u32(p, 4) == self.transport.session):
            if not self.usb_wifi_waiter.done():
                self.usb_wifi_waiter.set_exception(ValueError('设备拒绝 USB Wi-Fi 操作，错误码 '+str(p[2])))
            return
        if kind == 7 and p[2] != 2 and 0 < p[3] <= 16:
            # Same rule as Android: a confirmed name report renames this
            # channel (home tab rows and cards) and is kept for next launch.
            reported = bytes(p[4:4+p[3]]).decode('utf-8', 'replace')
            self.name_epoch = self.epoch
            if reported != self.name:
                self.name = reported
                if self.ready:
                    self.persist()  # Before ready, the connect step persists it with its target.
                self.emit('deviceName', dict(name=reported))
        waiter = self.waiters.get((kind, u32(p, 16)))
        if waiter and not waiter.done():
            waiter.set_result(p)
        if kind == mc.GUARD_EVENT:
            if not u32(p, 16):
                self.guard_report(p)
            return
        if kind == 21:
            previous_uart = self.uart
            self.uart = p[2] == 1
            if self.uart and self.control:
                # Firmware flushes the guard's stop frames before UART owns the lane.
                self.control = None
                self.emit('motorControl', dict(armed=False, message='设备已切换到 UART 数据，电机控制已停止'))
            if self.uart:
                for key in list(self.polls):self.emit('queryState',dict(key=key,enabled=False,message='UART 模式，查询已停止'))
                self.polls.clear()
                self.query_metrics.clear()
                self.detail = ''
            elif previous_uart:
                # UART owns the data lane and invalidates the device's CAN
                # telemetry subscription. Reapply it when CAN returns.
                self.subscription = None
                if self.uart_job:
                    self.uart_job['stop'] = '数据类型已改变，已停止后续发送'
                self.enqueue('subscribe', [])
        if kind == 5:
            old = self.capabilities
            self.capabilities = p[3]
            self.max_hz = min(1000, u32(p, 12))
            if old != self.capabilities:
                self.enqueue('subscribe', [])
        # Periodic statistics cannot acknowledge a command or change its state.
        # Match the confirmed rate as well as ID to reject old configuration data.
        if kind == 8 and self.ready and not self.uart and not u32(p, 16) and p[2] == 0:
            for key, (identifier, hz, _) in list(self.polls.items()):
                if identifier != u32(p, 4) or hz != u32(p, 8):
                    continue
                message = polling_message(p[2], p[3], hz, u32(p, 12))
                if self.query_metrics.get(key) != message:
                    self.query_metrics[key] = message
                    self.emit('queryMetrics', dict(key=key, requested=hz, actual=u32(p, 12),
                                                   detail=p[3], message=message))
        if kind == 8 and p[2] not in (0, 1):
            for key, (identifier, _, _) in list(self.polls.items()):
                if identifier == u32(p, 4):
                    self.polls.pop(key, None)
                    self.query_metrics.pop(key, None)
                    self.emit('queryState', dict(key=key, enabled=False,
                        message=polling_message(p[2], p[3], u32(p, 8), u32(p, 12))))
        # Classic TX completions in firmware 2.0.5 can omit the channel on
        # success or overlap it with the stuffing error bit on failure.
        tx_channel = None
        if kind in (2, 3, 0x1d):
            token = u32(p, 16)
            pending = self.pending_tx.get(token)
            if pending and not pending.status:
                if kind == 0x1d:
                    pending.receive_fd(p)
                elif not pending.fd_parts:
                    tx_channel = pending.channel
                    arbitration = (p[2] & 0xfc) in (0x80, 0xa0)
                    pending.status = ('CAN 发送成功（已收到 ACK）' if kind == 2 else
                                      TX_CANCELLED_STATUS if kind == 3 and tx_cancelled(p) else
                                      'CAN 仲裁丢失；本次未发送成功，未自动重发' if arbitration else
                                      'CAN 发送失败，错误标志 0x%02X'%p[2])
                self.finish_manual(token, pending)
        if kind == 18 and p[2]:
            self.emit('error', dict(message='设备拒绝通信命令，状态码 '+str(p[2])))
        if kind == 11 and (not self.detail or u32(p, 4) != self.revision):
            return
        if kind == 12:
            if self.detail and u32(p, 16) == self.revision:
                self.emit('motorRates', dict(key=self.detail, received=u32(p,4), sampled=u32(p,8), elapsed=u32(p,12), age=0, sentAt=int(time.time()*1000)))
            return
        if kind in (9, 16):
            count = len(self.applied_roster)
            if self.applied_mode != 1 or u32(p, 16) != self.revision or p[3] != count:
                return
            stamp = int(time.time()*1000)
            if kind == 9 and p[2] == 1:
                self.emit('onlineSummary', dict(count=count, online=u32(p, 4), seen=u32(p, 8), age=0, sentAt=stamp))
            elif kind == 16 and p[2] in (0, 10, 20, 30) and p[2] < count:
                size = min(10, count-p[2])
                mask = int.from_bytes(p[4:6], 'little')
                if mask >> size or any(p[6+size:16]):
                    return
                self.emit('motorTemperatures', dict(start=p[2], count=count,
                    temperatures=[p[6+i] if mask & (1 << i) else None for i in range(size)], age=0, sentAt=stamp))
            return
        if kind in (8, 9, 10, 15, 16, 18):
            return
        is_fd_rx = kind == 0x1d and not (p[2] & 0x80)
        if (kind in (1, 2, 3) or is_fd_rx) and self.applied_mode != 0:
            return
        queue = self.packets if kind in (1, 2, 3, 11, 19) or is_fd_rx else self.controls
        # A burst of FD completions can fill the display queue between timer
        # ticks. Hand off the waiting batch if the page can accept it now.
        if kind == 0x1d and p[2] & 0x80 and len(queue) == queue.maxlen and not self.control_pending:
            self.flush_once()
        if len(queue) == queue.maxlen:
            self.dropped += 1
        queue.append((bytes(p), time.monotonic(), tx_channel))

    def deliver_batch(self, lane, raw, samples=None, progress=None):
        self.delivery_token += 1
        self.deliveries[self.delivery_token] = lane
        if lane == 'control':self.control_pending = True
        else:self.ui_pending = True
        samples = samples or []
        token = self.delivery_token
        try:
            self.emit('motorSamples' if samples else 'packets',
                      dict(items=samples or raw, packets=raw if samples else [],
                           uartTx=progress, key=self.detail, dropped=self.dropped,
                           delivery=token, sentAt=int(time.time()*1000)))
        except BaseException:
            # The page never got this batch, so no receipt will come: release
            # the lane, or every later batch would wait for it forever.
            self.deliveries.pop(token, None)
            if lane not in self.deliveries.values():
                if lane == 'control':self.control_pending = False
                else:self.ui_pending = False
            raise

    def flush_once(self):
        if not self.ready:
            return
        now = time.monotonic()
        deadline = now + RX_BATCH_SECONDS
        # One bounded control batch can pass a stalled data receipt. Device
        # waiters/TX ACKs are already resolved directly in receive().
        control_bytes = 0
        if not self.control_pending and (self.controls or self.uart_progress):
            raw = []
            while self.controls and time.monotonic() < deadline:
                p, arrived, _ = self.controls.popleft()
                raw.append(dict(hex=p.hex(), age=max(0, int((now-arrived)*1000))))
            progress, self.uart_progress = self.uart_progress, None
            control_bytes = len(raw)*20
            self.deliver_batch('control', raw, progress=progress)
        if self.ui_pending or not self.packets:
            return
        raw, samples, run = [], [], None
        used = control_bytes
        while self.packets and used + 20 <= RX_BATCH_BYTES and time.monotonic() < deadline:
            p, arrived, tx_channel = self.packets.popleft()
            used += 20
            age = max(0, int((now-arrived)*1000))
            if p[1] == 19 and 1 <= p[2] <= 12 and not p[3]:
                seq = u32(p, 16)
                if run is None or seq != (run['last']+1) & 0xffffffff:
                    run = dict(uart=bytearray(), first=seq, last=seq, count=0, age=age)
                    raw.append(run)
                run['uart'].extend(p[4:4+p[2]])
                run['last'] = seq
                run['count'] += 1
            else:
                run = None
                item = dict(hex=p.hex(), age=age)
                if tx_channel is not None:
                    item['txChannel'] = tx_channel
                (samples if p[1] == 11 else raw).append(item)
        for item in raw:
            if 'uart' in item:item['uart'] = item['uart'].hex()
        if raw or samples:
            self.deliver_batch('data', raw, samples)

    async def flush(self):
        while True:
            await asyncio.sleep(.025)
            self.flush_once()

    async def maintenance(self):
        while True:
            await asyncio.sleep(.5)
            if self.ready and self.polls and not self.busy and not self.ota_queued and not self.updating_firmware and self.commands.empty():
                self.enqueue('renew', [])
            for token, pending in list(self.pending_tx.items()):
                if pending.deadline is not None and time.monotonic() >= pending.deadline:
                    self.pending_tx.pop(token, None)
                    self.emit('manualResult', dict(token=token, status='等待超时；发送结果未知，不自动重发'))

    async def disconnect(self, message='已断开连接'):
        if self.control:
            await self.control_release('连接即将断开')
        if self.wifi_diagnostics and self.ready and self.mode == 'wifi':
            self.wifi_diagnostics.disconnected()
        if self.uart_task and not self.uart_task.done():
            self.uart_task.cancel()
            await asyncio.gather(self.uart_task, return_exceptions=True)
        self.uart_job = None
        self.uart_progress = None
        self.uart_cancelled.clear()
        self.uart = False
        self.epoch += 1
        self.ready = False
        self.polls.clear()
        self.query_metrics.clear()
        self.capabilities = 0
        self.subscription = None
        self.applied_roster = []
        self.applied_mode = 0
        self.ui_pending = self.control_pending = False
        self.deliveries.clear()
        self.packets.clear(); self.controls.clear()
        for token in self.pending_tx:
            self.emit('manualResult', dict(token=token, status='连接断开；发送结果未知'))
        self.pending_tx.clear()
        for waiter in self.waiters.values():
            if not waiter.done():
                waiter.cancel()
        self.waiters.clear()
        transport, self.transport = self.transport, None
        if transport:
            # A repeated disconnect and then tab removal can both cancel this
            # command. Keep the transport close shielded until it finishes.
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
        self.state('idle', message)

    async def close(self):
        self.closed = True
        if self.current:
            self.current.cancel()
        for task in self.tasks:
            task.cancel()
        # An arm waiting for a busy guard or its ACK must not outlive the channel.
        for task in list(self.control_tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, *self.control_tasks, return_exceptions=True)
        await self.disconnect()

    async def host_wifi_scan(self):
        self.emit('hostWifiScan', dict(scanning=True))
        try:
            rows = await asyncio.to_thread(host_wifi.scan)
        except host_wifi.HostWifiError as exc:
            self.emit('hostWifiScan', dict(scanning=False, error=str(exc)))
        except Exception as exc:
            self.emit('hostWifiScan', dict(scanning=False, error='电脑扫描 Wi-Fi 失败：' + type(exc).__name__))
        else:
            self.emit('hostWifiScan', dict(scanning=False, rows=rows))

    def control_submitted(self, name, args):
        """Runs synchronously when a control command is submitted, before it
        waits for the control lock. Numbers arms; a stop or developer mode
        switch-off invalidates every takeover submitted before it."""
        request = args[0] if isinstance(args, list) and len(args) == 1 else None
        if name == 'motorControl' and isinstance(request, dict) and request.get('op') == 'arm' and '_seq' not in request:
            self.arm_seq += 1
            return [dict(request, _seq=self.arm_seq)]
        if (name == 'developerMode' and args == [False] or
                name == 'motorControl' and isinstance(request, dict) and request.get('op') == 'stop'):
            self.stop_seq = self.arm_seq
            self.stop_reason = '开发者模式已关闭' if name == 'developerMode' else '已停止'
        return args

    async def control_command(self, name, args, submitted=False):
        if not submitted:
            args = self.control_submitted(name, args)
        try:
            async with self.control_lock:
                if name == 'developerMode':
                    if len(args) != 1 or type(args[0]) is not bool:
                        raise ValueError('开发者模式参数无效')
                    self.developer = args[0]
                    if not self.developer:
                        await self.control_release('开发者模式已关闭')
                    return
                if len(args) != 1 or not isinstance(args[0], dict):
                    raise ValueError('电机控制参数无效')
                request = args[0]
                op = request.get('op')
                if op == 'stop':
                    await self.control_release('已停止')
                elif op == 'keepalive':
                    if self.control:
                        self.control['seen'] = time.monotonic()
                elif op == 'arm':
                    await self.control_arm(request.get('target'), request.get('key'), request.get('_seq'))
                elif op == 'readMode':
                    await self.control_read_mode(request.get('target'))
                elif op in ('setpoint', 'action'):
                    control = self.control
                    if not control or not self.ready:
                        raise ValueError('请先接管电机')
                    control['seen'] = time.monotonic()
                    target = control['target']
                    if op == 'action':
                        if request.get('action') not in ('enable', 'clearError', 'setZero'):
                            raise ValueError('不支持的电机操作')
                        identifier, data = target.special(request['action'])
                        await self.control_write(identifier, data)
                        return
                    hz = request.get('hz', 0)
                    if type(hz) is not int or not (hz == 0 or mc.STREAM_HZ[0] <= hz <= mc.STREAM_HZ[1]):
                        raise ValueError('持续发送频率须为 1–100 Hz')
                    ttl = request.get('ttl', 0)
                    if type(ttl) is not int or not (ttl == 0 or mc.SETPOINT_TTL_MS[0] <= ttl <= mc.SETPOINT_TTL_MS[1]):
                        raise ValueError('给定有效期须为 50–2000 ms')
                    frame = target.setpoint(request.get('values'))
                    control['frame'], control['hz'] = (frame, hz) if hz else (None, 0)
                    control['next_at'] = time.monotonic()
                    control['ttl'] = ttl
                    control['expires'] = time.monotonic() + ttl / 1000 if ttl else None
                    if not hz:
                        await self.control_write(*frame)
                    if not request.get('quiet'):
                        self.emit('motorControl', dict(armed=True, key=control['key'], streaming=bool(hz),
                                                       message=f'持续发送 {hz} Hz' if hz else '已发送一次给定'))
                else:
                    raise ValueError('未知的电机控制操作')
        except Exception as exc:
            self.emit('error', dict(message=str(exc) or type(exc).__name__))
            if name == 'motorControl' and args and isinstance(args[0], dict) and args[0].get('op') == 'arm' and not self.control:
                self.emit('motorControl', dict(armed=False, message='未接管：'+(str(exc) or type(exc).__name__)))

    def guard_report(self, p):
        """Asynchronous guard events: a trip, then the stop frames' CAN result."""
        reason = mc.GUARD_REASONS.get(p[4]) or '设备端看门狗已触发'
        if p[2] == mc.GUARD_TRIPPED and not self.control and self.arming:
            self.arm_trip = p
        elif p[2] == mc.GUARD_TRIPPED and self.control:
            dji = self.control['target'].family == 'dji'
            self.control = None
            self.emit('motorControl', dict(armed=False, tripped=True,
                message=reason + mc.guard_heartbeats(p) + '；保护已触发，设备正在发送' + ('零给定' if dji else '失能') + '帧，等待发送结果'))
        elif p[2] == mc.GUARD_DONE:
            sent, failed = p[6], p[7]
            message = (f'设备端停止帧：{sent} 帧收到 CAN ACK' if sent else '设备端停止帧未收到 CAN ACK') + \
                (f'，{failed} 帧重试后仍失败，请立即断开电机电源' if failed else '') + \
                '（ACK 只说明总线有节点应答，大疆零给定也不代表转子已停转）'
            control = self.control
            self.emit('motorControl', dict(armed=control is not None, key=control['key'] if control else '',
                                           info=True, stopFailed=bool(failed or not sent), message=message))

    async def control_write(self, identifier, data, deadline=None):
        control = self.control
        if not control:
            raise ValueError('请先接管电机')
        # Token 0: these frames never enter the manual-send result table.
        # Bound to this control session: nothing is sent after its release.
        if not await self.write(can_command(identifier, data, channel=control['target'].channel, token=0), control, deadline):
            raise ValueError('电机控制已停止，未发送')

    async def control_arm(self, raw, key, seq=None):
        if not self.developer:
            raise ValueError('请先在设置中开启开发者模式')
        if not self.ready or not self.transport:
            raise ConnectionError('请先连接设备')
        if self.uart:
            raise ValueError('当前为 UART 数据，请在设备设置切回 CAN')
        if self.busy or self.updating_firmware or self.ota_queued:
            raise ValueError('设备正在执行其他操作，请稍后再试')
        target = mc.Target(raw)
        if self.control:
            await self.control_release('已切换控制对象')
        if seq is None:  # called directly, not through control_command
            self.arm_seq += 1
            seq = self.arm_seq
        if seq <= self.stop_seq:
            self.emit('motorControl', dict(armed=False, message=self.stop_reason + '，未接管'))
            return
        self.arming, self.arm_trip = True, None
        try:
            await self.control_arm_session(target, key, seq)
        finally:
            self.arming, self.arm_trip = False, None

    async def control_arm_session(self, target, key, seq):
        generation = self.epoch
        stop_id, stop_data = target.stop_frame()
        deadline = time.monotonic() + GUARD_BUSY_WAIT
        while True:
            token = self.next_token()
            try:
                reply = await self.acknowledge(mc.guard_arm(0, target.channel, stop_id, stop_data, token),
                                               mc.GUARD_EVENT, token, timeout=1)
            except Exception:
                raise ValueError('设备未确认断线保护（看门狗），未发送任何电机指令；请升级到支持开发者模式的固件') from None
            # The previous motor's stop frame has not finished on CAN yet: the
            # device keeps it, and the new arm waits rather than replacing it.
            if reply[2] != mc.GUARD_REJECTED or reply[4] != mc.GUARD_REASON_BUSY or time.monotonic() >= deadline:
                break
            await asyncio.sleep(.05)
        if reply[2] != 0:
            raise ValueError('设备拒绝启用断线保护：' + (mc.GUARD_REASONS.get(reply[4]) or f'状态 {reply[2]}'))
        if self.closed or generation != self.epoch or not self.ready:
            raise ConnectionError('连接已变化，未接管')  # disconnect tripped the guard
        # The device started its 300 ms lease when it accepted the arm, and
        # the reply already spent part of it on the link: renew right away,
        # ahead of any motor frame. This first renewal carries a token so the
        # device answers it; only an OK answer with slot 0 still armed confirms
        # the lease. A trip, refusal, lost link or missing answer cancels the
        # takeover before the enable frame or a setpoint goes out.
        failure = None
        if self.arm_trip is None:
            sent_at, token = time.monotonic(), self.next_token()
            try:
                renew = await self.acknowledge(mc.guard_renew(token), mc.GUARD_EVENT, token,
                                               timeout=FIRST_RENEW_REPLY_SECONDS)
            except TimeoutError:
                failure = f'首条心跳未在 {FIRST_RENEW_REPLY_SECONDS * 1000:.0f} ms 内得到设备确认'
            except Exception:
                failure = '首条心跳发送失败'
            else:
                age = time.monotonic() - sent_at
                if age >= FIRST_RENEW_REPLY_SECONDS:
                    failure = f'首条心跳确认过晚（{age * 1000:.0f} ms），租约可能已到期'
                elif renew[2] != mc.GUARD_OK or not renew[3] & 1:
                    failure = '设备拒绝首条心跳：' + (mc.GUARD_REASONS.get(renew[4]) or f'状态 {renew[2]}') + \
                        (mc.guard_heartbeats(renew) if renew[2] == mc.GUARD_TRIPPED else '')
        if self.arm_trip is not None:
            trip = self.arm_trip
            failure = (mc.GUARD_REASONS.get(trip[4]) or '设备端看门狗已触发') + mc.guard_heartbeats(trip) + \
                '：接管确认后保护立即触发'
        if failure is None and (self.closed or generation != self.epoch or not self.ready):
            raise ConnectionError('连接已变化，未接管')  # disconnect tripped the guard
        if seq <= self.stop_seq:
            # The user stopped while the device was confirming: withdraw the
            # lease and report the stop, without an enable frame or setpoint.
            cancel = self.stop_reason
            try:
                await self.write(mc.guard_stop(self.next_token()))
            except Exception:
                pass
            self.emit('motorControl', dict(armed=False, message=cancel + '，接管尚未确认，已撤回看门狗，未发送使能或给定'))
            return
        if failure is not None:
            # Withdraw the lease in case the device still holds it; no motor frame went out.
            try:
                await self.write(mc.guard_stop(self.next_token()))
            except Exception:
                pass
            raise ValueError(failure + '，已停止接管，未发送使能或给定')
        now = time.monotonic()
        control = self.control = dict(target=target, key=key if isinstance(key, str) else '', frame=None, hz=0,
                                      next_at=now, renew_at=sent_at + GUARD_RENEW_SECONDS, seen=now, seq=seq)
        self.control_started.set()
        # The confirmed first renewal licenses the first motor frame only
        # within its window, checked again when the frame reaches the
        # transport: a silent renewal written meanwhile is no confirmation.
        valid_until = sent_at + FIRST_RENEW_REPLY_SECONDS
        enable = target.enable_frame()
        if enable:
            try:
                sent = await self.write(can_command(*enable, channel=target.channel, token=0), control, valid_until)
            except Exception as exc:
                # Handed to the transport, or the link failed under it: the
                # enable frame may have gone out. Stop the motor as for any
                # failed control write, including the direct disable frame.
                if self.control is not control:
                    return  # tripped or released meanwhile; that path already reported it
                # control_release reports whether its stop writes went out.
                await self.control_release('使能指令发送结果未知（' + (str(exc) or type(exc).__name__) + '）')
                raise ValueError('使能指令发送结果未知，接管已结束') from None
            if not sent:
                # Refused before any byte reached the link: definitely not sent.
                if self.control is not control:
                    return  # tripped or released meanwhile; that path already reported it
                if seq <= self.stop_seq:
                    await self.control_release(self.stop_reason + '，未发送使能')
                    return
                self.control = None
                try:
                    await self.write(mc.guard_stop(self.next_token()))
                except Exception:
                    pass
                raise ValueError(f'首条心跳确认后 {(time.monotonic() - sent_at) * 1000:.0f} ms 仍未发出使能，'
                                 '租约确认已过期，已停止接管，未发送使能或给定')
        elif time.monotonic() >= valid_until and self.control is control:
            self.control = None
            try:
                await self.write(mc.guard_stop(self.next_token()))
            except Exception:
                pass
            raise ValueError('首条心跳确认已过期，已停止接管，未发送给定')
        if self.control is not control:
            return  # tripped or released meanwhile; that path already reported it
        if seq <= self.stop_seq:
            return  # the submitted stop releases it
        self.emit('motorControl', dict(armed=True, key=control['key'], streaming=False,
            message=('已接管并发送使能指令' if enable else '已接管')+f'；断线或 {mc.GUARD_TIMEOUT_MS} ms 无心跳时设备会自动发送停止帧'))

    async def control_read_mode(self, raw):
        """Send a Damiao CTRL_MODE read; the page correlates the reply from the raw feed."""
        if not self.developer:
            raise ValueError('请先在设置中开启开发者模式')
        if not self.ready or not self.transport:
            raise ConnectionError('请先连接设备')
        if self.uart:
            raise ValueError('当前为 UART 数据，请在设备设置切回 CAN')
        if self.updating_firmware or self.ota_queued:
            raise ValueError('固件升级进行中，请等待完成')
        channel, identifier, data = mc.dm_read_mode(raw)
        await self.write(can_command(identifier, data, channel=channel, token=0))

    async def control_release(self, message):
        """Stop the controlled motor: device guard stop first, then a direct stop frame."""
        control, self.control = self.control, None
        if not control:
            return
        target = control['target']
        sent = False
        if self.ready and self.transport:
            try:
                async with asyncio.timeout(CONTROL_STOP_TIMEOUT):
                    # The guard stop is out of band and also flushes queued
                    # setpoints in firmware; the direct frame follows any
                    # setpoint still in flight on the link.
                    await self.write(mc.guard_stop(self.next_token()))
                    await self.write(can_command(*target.stop_frame(), channel=target.channel, token=0))
                sent = True
            except Exception:
                pass
        if sent:
            message += '，已发出停止 / 失能指令' + ('（零给定，不代表转子已停转）' if target.family == 'dji' else '')
        else:
            message += f'；上位机未能发出停止指令，设备端看门狗会在 {mc.GUARD_TIMEOUT_MS} ms 内自动发送停止帧'
        self.emit('motorControl', dict(armed=False, stopSent=sent, message=message))

    async def control_loop(self):
        while True:
            # Idle channels have no deadlines. A recurring 5 ms timer per
            # channel can keep the Windows asyncio thread busy even offline.
            # The session is published on this loop, so there is no await
            # between checking it and clearing the previous wake-up.
            if self.control is None:
                self.control_started.clear()
                await self.control_started.wait()
            await asyncio.sleep(CONTROL_TICK)
            control = self.control
            if not control or not self.ready:
                continue
            now = time.monotonic()
            if now - control['seen'] > CONTROL_UI_TIMEOUT:
                async with self.control_lock:
                    if self.control is control:
                        await self.control_release('界面超过 3 秒无响应')
                continue
            if control.get('expires') and now > control['expires']:
                async with self.control_lock:
                    if self.control is control:
                        await self.control_release(f'上位机控制循环超过 {control["ttl"]} ms 未更新给定')
                continue
            try:
                if now >= control['renew_at']:
                    control['renew_at'] = now + GUARD_RENEW_SECONDS
                    await self.write(mc.guard_renew(), control)
                if control['frame'] and control['hz'] and now >= control['next_at'] and self.control is control:
                    control['next_at'] = max(control['next_at'] + 1 / control['hz'], now)
                    await self.write(can_command(*control['frame'], channel=control['target'].channel, token=0), control)
            except Exception:
                pass  # Link loss is reported by the transport; the device guard stops the motor.
