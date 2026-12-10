import asyncio
import ctypes
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from can_scope import host_wifi
from can_scope.engine import Channel


class HostWifiParsingTest(unittest.TestCase):
    def test_channels_cover_2g_and_5g_and_drop_6g(self):
        self.assertEqual([host_wifi.channel_from_mhz(m) for m in (2412, 2437, 2472, 2484)], [1, 6, 13, 14])
        self.assertEqual([host_wifi.channel_from_mhz(m) for m in (5180, 5500, 5825)], [36, 100, 165])
        for mhz in (5955, 6115, 2413, 0, None, '2412'):
            self.assertIsNone(host_wifi.channel_from_mhz(mhz))

    def test_nmcli_terse_escapes_security_and_band(self):
        text = '\n'.join([
            r'Lab\:5G:82:WPA2:5180 MHz',
            r'Lab\:5G:40:WPA2:2437 MHz',
            r'中文网络:60::2412 MHz',
            r'Cafe:55:--:2462 MHz',
            r'Back\\slash:30:WPA3:5745 MHz',
            r':90:WPA2:2412 MHz',
            r'SixOnly:99:WPA3:5975 MHz',
            'broken line',
        ])
        rows = host_wifi.merge(host_wifi.parse_nmcli(text))
        self.assertEqual([r['ssid'] for r in rows], ['Lab:5G', '中文网络', 'Cafe', 'Back\\slash'])
        self.assertEqual(rows[0], dict(ssid='Lab:5G', rssi=None, signal=82, secure=True, channel=36))
        self.assertFalse(rows[1]['secure'])
        self.assertFalse(rows[2]['secure'])
        self.assertEqual(rows[3]['channel'], 149)

    def test_merge_limits_and_validates_ssids(self):
        rows = [dict(ssid='x' * 33, rssi=-10, signal=None, secure=True, channel=1),
                dict(ssid='a\0b', rssi=-10, signal=None, secure=True, channel=1),
                dict(ssid='一二三四五六七八九十', rssi=-50, signal=None, secure=True, channel=1),
                dict(ssid='一二三四五六七八九十壹', rssi=-50, signal=None, secure=True, channel=1)]
        rows += [dict(ssid='N%d' % i, rssi=-20 - i, signal=None, secure=True, channel=6) for i in range(80)]
        merged = host_wifi.merge(rows)
        self.assertEqual(len(merged), host_wifi.MAX_ROWS)
        self.assertEqual(merged[0]['ssid'], 'N0')
        names = {r['ssid'] for r in host_wifi.merge(rows[:4])}
        self.assertEqual(names, {'一二三四五六七八九十'})

    def test_linux_falls_back_to_cached_list_and_explains_failures(self):
        ok = SimpleNamespace(returncode=0, stdout='Lab:70:WPA2:2437 MHz\n', stderr='')
        refused = SimpleNamespace(returncode=8, stdout='', stderr='Error: Scanning not allowed')
        with patch.object(host_wifi, '_run_nmcli', side_effect=[refused, ok]) as run:
            self.assertEqual(host_wifi.scan_linux()[0]['ssid'], 'Lab')
            self.assertEqual([c.args for c in run.call_args_list], [(True,), (False,)])
        with patch.object(host_wifi, '_run_nmcli', side_effect=FileNotFoundError()):
            with self.assertRaisesRegex(host_wifi.HostWifiError, 'nmcli'):
                host_wifi.scan_linux()
        with patch.object(host_wifi, '_run_nmcli', side_effect=subprocess.TimeoutExpired('nmcli', 1)):
            with self.assertRaisesRegex(host_wifi.HostWifiError, '超时'):
                host_wifi.scan_linux()
        stopped = SimpleNamespace(returncode=8, stdout='', stderr='Error: NetworkManager is not running.')
        with patch.object(host_wifi, '_run_nmcli', return_value=stopped):
            with self.assertRaisesRegex(host_wifi.HostWifiError, 'NetworkManager 未运行'):
                host_wifi.scan_linux()

    def test_nmcli_command_never_changes_connections(self):
        with patch.object(host_wifi.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='', stderr='')) as run:
            host_wifi._run_nmcli(True)
        args = run.call_args.args[0]
        self.assertEqual(args[:2], ['nmcli', '--terse'])
        self.assertIn('list', args)
        self.assertNotIn('connect', args)
        self.assertEqual(run.call_args.kwargs['env']['LANGUAGE'], 'C')

    def test_windows_bss_layout_and_row(self):
        _, _, _, entry_type, _ = host_wifi._windows_types()
        self.assertEqual(ctypes.sizeof(entry_type), 360)  # sizeof(WLAN_BSS_ENTRY) on x64
        self.assertEqual(entry_type.ulChCenterFrequency.offset, 92)
        entry = entry_type()
        entry.dot11BssType = host_wifi.DOT11_BSS_TYPE_INFRASTRUCTURE
        name = '实验室'.encode()
        entry.dot11Ssid.uSSIDLength = len(name)
        entry.dot11Ssid.ucSSID[:len(name)] = list(name)
        entry.lRssi = -48
        entry.ulChCenterFrequency = 5180000
        entry.usCapabilityInformation = host_wifi.CAPABILITY_PRIVACY | 1
        self.assertEqual(host_wifi.bss_row(entry), dict(ssid='实验室', rssi=-48, signal=None, secure=True, channel=36))
        entry.usCapabilityInformation = 1
        entry.ulChCenterFrequency = 6115000
        self.assertIsNone(host_wifi.bss_row(entry))
        entry.ulChCenterFrequency = 2437000
        self.assertFalse(host_wifi.bss_row(entry)['secure'])

    def test_windows_ignores_ad_hoc_bss_with_the_same_ssid(self):
        _, _, _, entry_type, _ = host_wifi._windows_types()

        def record(bss_type, rssi, privacy):
            entry = entry_type()
            entry.dot11Ssid.uSSIDLength = 3
            entry.dot11Ssid.ucSSID[:3] = list(b'Lab')
            entry.dot11BssType = bss_type
            entry.lRssi = rssi
            entry.ulChCenterFrequency = 2437000
            entry.usCapabilityInformation = host_wifi.CAPABILITY_PRIVACY if privacy else 0
            return entry

        ap, ibss = record(1, -63, True), record(2, -35, False)  # dot11_BSS_type_independent = 2
        self.assertIsNone(host_wifi.bss_row(ibss))
        rows = host_wifi.merge([r for r in map(host_wifi.bss_row, (ap, ibss)) if r])
        self.assertEqual(rows, [dict(ssid='Lab', rssi=-63, signal=None, secure=True, channel=6)])

    def test_windows_errors_are_actionable(self):
        self.assertIn('位置', str(host_wifi._windows_error(host_wifi.ERROR_ACCESS_DENIED)))
        self.assertIn('WLAN AutoConfig', str(host_wifi._windows_error(host_wifi.ERROR_SERVICE_NOT_ACTIVE)))

    def test_unsupported_platform(self):
        with patch.object(host_wifi.sys, 'platform', 'darwin'):
            with self.assertRaisesRegex(host_wifi.HostWifiError, '手动输入'):
                host_wifi.scan()


class HostWifiChannelTest(unittest.IsolatedAsyncioTestCase):
    async def test_scan_runs_out_of_band_without_device_and_coalesces(self):
        events = []
        channel = Channel(lambda kind, data: events.append((kind, data)))
        release = asyncio.Event()
        calls = []

        def scan():
            calls.append(1)
            return [dict(ssid='Lab', rssi=-40, signal=None, secure=True, channel=6)]

        async def to_thread(function):
            await release.wait()
            return function()

        with patch('can_scope.engine.asyncio.to_thread', to_thread), patch.object(host_wifi, 'scan', scan):
            self.assertFalse(channel.ready)
            channel.submit('hostWifiScan', [])
            channel.submit('hostWifiScan', [])  # joins the running scan
            await asyncio.sleep(0)
            self.assertTrue(channel.commands.empty())
            release.set()
            await channel.host_wifi_task
        self.assertEqual(len(calls), 1)
        scans = [d for k, d in events if k == 'hostWifiScan']
        self.assertEqual(scans, [dict(scanning=True),
                                 dict(scanning=False, rows=[dict(ssid='Lab', rssi=-40, signal=None, secure=True, channel=6)])])

    async def test_scan_errors_are_reported_without_raw_exception_text(self):
        events = []
        channel = Channel(lambda kind, data: events.append((kind, data)))

        async def to_thread(function):
            return function()

        for error, expected in ((host_wifi.HostWifiError('请先打开 Wi-Fi'), '请先打开 Wi-Fi'),
                                (OSError('SECRET-DETAIL'), '电脑扫描 Wi-Fi 失败：OSError')):
            events.clear()
            with patch('can_scope.engine.asyncio.to_thread', to_thread), \
                 patch.object(host_wifi, 'scan', side_effect=error):
                channel.submit('hostWifiScan', [])
                await channel.host_wifi_task
            self.assertEqual(events[-1], ('hostWifiScan', dict(scanning=False, error=expected)))
            self.assertNotIn('SECRET-DETAIL', repr(events))


if __name__ == '__main__':
    unittest.main()
