#!/usr/bin/env python3
"""Complete one Windows BLE pairing after the analyzer's K1/K2 approval.

Leave CAN-Scope connected to the target over BLE and free its native USB COM
port. Run this helper separately, then short-press K1 and K2 together while
the target is flashing. The helper reads the transient PIN only over USB.
"""

import argparse
import asyncio
from contextlib import closing
import logging
import re
import sys
import threading
import time


class PairingError(RuntimeError):
    """Only fixed, user-facing messages go in this exception."""


ALREADY_PAIRED = 'Windows 已有该设备的配对记录，请在 CAN-Scope 中读取 Wi-Fi 状态验证认证权限。'
NO_APPROVAL = '未取得设备双键授权。请确认固件支持此方式，并在快闪时同时短按 K1 和 K2。'


def parse_port(value):
    if not re.fullmatch(r'COM[1-9][0-9]*', value, re.IGNORECASE | re.ASCII):
        raise argparse.ArgumentTypeError('请指定原生 USB COM 端口。')
    return value.upper()


def parse_address(value):
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', value):
        raise argparse.ArgumentTypeError('请指定以冒号分隔的六字节 BLE 地址。')
    return int(value.replace(':', ''), 16)


def verify_port(port, address):
    from serial.tools import list_ports

    matches = [item for item in list_ports.comports() if item.device.upper() == port]
    if len(matches) != 1 or (matches[0].vid, matches[0].pid) != (0x303A, 0x1001):
        raise PairingError('所选 COM 端口必须唯一对应 ESP32 原生 USB Serial/JTAG。')
    serial_number = (matches[0].serial_number or '').replace(':', '')
    if not re.fullmatch(r'[0-9a-fA-F]{12}', serial_number):
        raise PairingError('原生 USB 端口没有有效的 STA MAC 序列号。')
    sta = int(serial_number, 16)
    if sta + 2 != address:
        raise PairingError('该 USB 设备的 STA MAC 与指定的 BLE 地址不匹配。')
    return sta.to_bytes(6, 'big')


def wait_for_pin(usb, stop, deadline):
    while not stop.is_set() and time.monotonic() < deadline:
        pin = usb.pairing_display()
        if pin is not None and not stop.is_set() and time.monotonic() < deadline:
            return pin
        stop.wait(.2)
    return None


async def pair_with_pin(device_info, usb):
    from winrt.windows.devices.enumeration import (
        DevicePairingKinds,
        DevicePairingProtectionLevel,
        DevicePairingResultStatus,
    )

    loop = asyncio.get_running_loop()
    stopped = threading.Event()
    provider = None
    supplied = False
    pin_error = None
    target_id = device_info.id.casefold()
    ceremony = DevicePairingKinds.PROVIDE_PIN
    protection = DevicePairingProtectionLevel.ENCRYPTION_AND_AUTHENTICATION
    custom = device_info.pairing.custom
    deadline = time.monotonic() + 25

    async def provide_pin(args, deferral):
        nonlocal supplied, pin_error
        pin = None
        try:
            pin = await asyncio.to_thread(wait_for_pin, usb, stopped, deadline)
            if stopped.is_set():
                return
            if pin is None or time.monotonic() >= deadline:
                pin_error = NO_APPROVAL
            elif re.fullmatch(r'[0-9]{6}', pin):
                args.accept(pin)
                supplied = True
            else:
                pin_error = '设备返回的临时 PIN 格式无效。'
        except Exception:
            pin_error = '读取 USB 临时 PIN 或提交 Windows 配对请求失败。'
        finally:
            pin = None
            complete(deferral)

    def complete(deferral):
        try:
            deferral.complete()
        except Exception:
            pass

    def queue_request(args, deferral):
        nonlocal provider
        if stopped.is_set() or provider is not None:
            complete(deferral)
            return
        provider = asyncio.create_task(provide_pin(args, deferral))

    def requested(_, args):
        try:
            if args.pairing_kind != ceremony or args.device_information.id.casefold() != target_id:
                return
            deferral = args.get_deferral()
        except Exception:
            return
        try:
            loop.call_soon_threadsafe(queue_request, args, deferral)
        except RuntimeError:
            complete(deferral)

    handler = custom.add_pairing_requested(requested)
    try:
        print('请在目标设备快闪时同时短按 K1 和 K2。', flush=True)
        result = await asyncio.wait_for(
            custom.pair_with_protection_level_async(ceremony, protection), timeout=35
        )
    except TimeoutError:
        raise PairingError(pin_error or NO_APPROVAL) from None
    finally:
        stopped.set()
        try:
            custom.remove_pairing_requested(handler)
        finally:
            if provider is not None:
                await provider  # Release the deferral and let the USB read finish before closing.

    if result.status == DevicePairingResultStatus.ALREADY_PAIRED:
        return False
    if result.status != DevicePairingResultStatus.PAIRED:
        if not supplied and result.status in (
            DevicePairingResultStatus.AUTHENTICATION_TIMEOUT,
            DevicePairingResultStatus.AUTHENTICATION_FAILURE,
        ):
            raise PairingError(NO_APPROVAL)
        raise PairingError(pin_error or f'Windows 配对未完成（状态码 {int(result.status)}）。')
    if not supplied or result.protection_level_used != protection:
        raise PairingError('Windows 未确认本次 PIN 配对达到加密与认证保护级别。')
    return True


async def run(port, address):
    from usb_management import LocalUsb
    from winrt.windows.devices.bluetooth import BluetoothConnectionStatus, BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation

    sta = verify_port(port, address)
    device = await asyncio.wait_for(BluetoothLEDevice.from_bluetooth_address_async(address), timeout=10)
    if device is None:
        raise PairingError('Windows 未找到该 BLE 地址，请先在 CAN-Scope 中连接指定设备。')
    with closing(device):
        if device.bluetooth_address != address:
            raise PairingError('Windows 返回的设备地址与指定 BLE 地址不匹配。')
        info = await asyncio.wait_for(DeviceInformation.create_from_id_async(device.device_information.id), timeout=10)
        if info is None:
            raise PairingError('Windows 无法读取该设备的配对记录。')
        if info.pairing.is_paired:
            return False
        if not info.pairing.can_pair or device.connection_status != BluetoothConnectionStatus.CONNECTED:
            raise PairingError('该设备当前不可配对，请先在 CAN-Scope 中保持 BLE 连接。')

        with closing(LocalUsb(port)) as usb:
            if usb.identity() != sta:
                raise PairingError('USB 设备回报的 STA MAC 与系统端口身份不一致。')
            if usb.pairing_display() is not None:
                raise PairingError('设备已有活动配对窗口，请等待其结束后再启动双键配对。')
            if device.connection_status != BluetoothConnectionStatus.CONNECTED:
                raise PairingError('CAN-Scope 的 BLE 连接已断开。')
            return await pair_with_pin(info, usb)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, type=parse_port, help='目标设备的原生 USB COM 端口')
    parser.add_argument('--address', required=True, type=parse_address, help='在 CAN-Scope 中选中的 BLE 地址')
    args = parser.parse_args()
    if sys.platform != 'win32':
        print('此配对助手仅用于 Windows。', file=sys.stderr)
        return 1

    # Backend exceptions can contain sensitive details. Keep the PIN in memory
    # and suppress backend logging and imported bytecode files.
    sys.dont_write_bytecode = True
    logging.disable(sys.maxsize)
    try:
        paired = asyncio.run(run(args.port, args.address))
    except PairingError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('配对已中止。', file=sys.stderr)
        return 1
    except TimeoutError:
        print('读取 USB 或查找 Windows 蓝牙设备超时。', file=sys.stderr)
        return 1
    except Exception:
        print('配对助手运行失败，请检查所选端口、串口占用与 Windows 蓝牙状态。', file=sys.stderr)
        return 1

    if not paired:
        print(ALREADY_PAIRED)
        return 2
    print('Windows 已完成加密认证配对。请在 CAN-Scope 中读取 Wi-Fi 状态验证。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
