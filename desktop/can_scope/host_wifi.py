"""Scan nearby Wi-Fi networks with this computer's own wireless adapter.

The device no longer scans for access points. The host lists the networks
it can see; the user picks one, types the password, and only the chosen
SSID/password are sent to the device through the existing APPLY sequence.

Rows are plain dicts::

    {'ssid': str, 'rssi': int | None, 'signal': int | None,
     'secure': bool, 'channel': int | None}

``rssi`` is dBm when the platform reports it (Windows), ``signal`` is the
0-100 quality NetworkManager reports (Linux). Only one of the two is set.
Nothing here is logged, and no password is ever read or written.
"""
import os
import subprocess
import sys
import time

MAX_ROWS = 64
NMCLI_TIMEOUT = 25
WINDOWS_SCAN_WAIT = 4.0  # Windows drivers must finish a WlanScan within 4 s.


class HostWifiError(Exception):
    """A user-facing reason the computer could not list networks."""


def channel_from_mhz(mhz):
    """2.4 / 5 GHz channel number, or None for 6 GHz and unknown values.

    ESP32 devices in this project join 2.4 GHz or 5 GHz only, so a 6 GHz
    BSS is dropped rather than shown with a misleading channel number.
    """
    if type(mhz) is not int:
        return None
    if mhz == 2484:
        return 14
    if 2412 <= mhz <= 2472 and (mhz - 2407) % 5 == 0:
        return (mhz - 2407) // 5
    if 5160 <= mhz <= 5885 and mhz % 5 == 0:
        return (mhz - 5000) // 5
    return None


def valid_ssid(ssid):
    if not isinstance(ssid, str) or not ssid or '\0' in ssid:
        return False
    return len(ssid.encode('utf8')) <= 32


def _strength(row):
    if row.get('rssi') is not None:
        return row['rssi']
    if row.get('signal') is not None:
        return row['signal'] / 2 - 100  # ordering only; never displayed
    return -200


def merge(rows):
    """Keep the strongest entry per SSID, strongest first, hidden SSIDs out."""
    best = {}
    for row in rows:
        if not valid_ssid(row.get('ssid')):
            continue
        current = best.get(row['ssid'])
        if current is None or _strength(row) > _strength(current):
            best[row['ssid']] = dict(row)
    ordered = sorted(best.values(), key=lambda r: (-_strength(r), r['ssid']))
    return ordered[:MAX_ROWS]


# ---------------------------------------------------------------- Linux ----

def _split_terse(line):
    """Split one ``nmcli --terse --escape yes`` line on unescaped colons."""
    fields, current, escaped = [], [], False
    for ch in line:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == '\\':
            escaped = True
        elif ch == ':':
            fields.append(''.join(current))
            current = []
        else:
            current.append(ch)
    fields.append(''.join(current))
    return fields


def parse_nmcli(text):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = _split_terse(line)
        if len(fields) != 4:
            continue
        ssid, signal, security, freq = fields
        try:
            signal = max(0, min(100, int(signal)))
        except ValueError:
            signal = None
        mhz = freq.split()[0] if freq.strip() else ''
        channel = channel_from_mhz(int(mhz)) if mhz.isdigit() else None
        if mhz.isdigit() and channel is None:
            continue  # 6 GHz or unknown band
        security = security.strip()
        rows.append(dict(ssid=ssid, rssi=None, signal=signal,
                         secure=bool(security) and security != '--', channel=channel))
    return rows


def _run_nmcli(rescan):
    args = ['nmcli', '--terse', '--escape', 'yes', '--fields', 'SSID,SIGNAL,SECURITY,FREQ',
            'device', 'wifi', 'list', '--rescan', 'yes' if rescan else 'no']
    # English messages for the error classification below; keep the user's
    # charset so UTF-8 SSIDs are printed unchanged.
    env = dict(os.environ, LANGUAGE='C')
    return subprocess.run(args, capture_output=True, text=True, encoding='utf8',
                          errors='replace', timeout=NMCLI_TIMEOUT, env=env, check=False)


def scan_linux():
    try:
        result = _run_nmcli(True)
        if result.returncode != 0:
            # A rescan can be refused (policy, radio busy); cached results
            # from the last system scan are still useful.
            result = _run_nmcli(False)
    except FileNotFoundError:
        raise HostWifiError('未找到 nmcli；电脑扫描 Wi-Fi 需要 NetworkManager，或在下方手动输入 Wi-Fi 名称') from None
    except subprocess.TimeoutExpired:
        raise HostWifiError('电脑扫描 Wi-Fi 超时，请稍后重试') from None
    if result.returncode != 0:
        detail = (result.stderr or '').lower()
        if 'not running' in detail:
            raise HostWifiError('NetworkManager 未运行，无法扫描；可在下方手动输入 Wi-Fi 名称')
        if 'radio' in detail or 'disabled' in detail:
            raise HostWifiError('电脑的 Wi-Fi 已关闭，请先打开 Wi-Fi 后重试')
        raise HostWifiError('电脑扫描 Wi-Fi 失败（nmcli 返回 %d）；可在下方手动输入 Wi-Fi 名称' % result.returncode)
    return parse_nmcli(result.stdout)


# -------------------------------------------------------------- Windows ----

def _windows_types():
    """wlanapi structures with explicit widths so layout matches MSVC x64."""
    import ctypes as c

    class GUID(c.Structure):
        _fields_ = [('Data1', c.c_uint32), ('Data2', c.c_uint16), ('Data3', c.c_uint16),
                    ('Data4', c.c_ubyte * 8)]

    class WLAN_INTERFACE_INFO(c.Structure):
        _fields_ = [('InterfaceGuid', GUID), ('strInterfaceDescription', c.c_wchar * 256),
                    ('isState', c.c_int32)]

    class WLAN_INTERFACE_INFO_LIST(c.Structure):
        _fields_ = [('dwNumberOfItems', c.c_uint32), ('dwIndex', c.c_uint32),
                    ('InterfaceInfo', WLAN_INTERFACE_INFO * 1)]

    class DOT11_SSID(c.Structure):
        _fields_ = [('uSSIDLength', c.c_uint32), ('ucSSID', c.c_ubyte * 32)]

    class WLAN_RATE_SET(c.Structure):
        _fields_ = [('uRateSetLength', c.c_uint32), ('usRateSet', c.c_uint16 * 126)]

    class WLAN_BSS_ENTRY(c.Structure):
        _fields_ = [('dot11Ssid', DOT11_SSID), ('uPhyId', c.c_uint32),
                    ('dot11Bssid', c.c_ubyte * 6), ('dot11BssType', c.c_int32),
                    ('dot11BssPhyType', c.c_int32), ('lRssi', c.c_int32),
                    ('uLinkQuality', c.c_uint32), ('bInRegDomain', c.c_ubyte),
                    ('usBeaconPeriod', c.c_uint16), ('ullTimestamp', c.c_uint64),
                    ('ullHostTimestamp', c.c_uint64), ('usCapabilityInformation', c.c_uint16),
                    ('ulChCenterFrequency', c.c_uint32), ('wlanRateSet', WLAN_RATE_SET),
                    ('ulIeOffset', c.c_uint32), ('ulIeSize', c.c_uint32)]

    class WLAN_BSS_LIST(c.Structure):
        _fields_ = [('dwTotalSize', c.c_uint32), ('dwNumberOfItems', c.c_uint32),
                    ('wlanBssEntries', WLAN_BSS_ENTRY * 1)]

    return GUID, WLAN_INTERFACE_INFO, WLAN_INTERFACE_INFO_LIST, WLAN_BSS_ENTRY, WLAN_BSS_LIST


ERROR_ACCESS_DENIED = 5
ERROR_SERVICE_NOT_ACTIVE = 1062
CAPABILITY_PRIVACY = 0x0010
DOT11_BSS_TYPE_INFRASTRUCTURE = 1


def bss_row(entry):
    # WlanGetNetworkBssList ignores the requested BSS type when no SSID is
    # given, so ad hoc (IBSS) entries arrive too. Only infrastructure APs can
    # be joined by the device; an open IBSS must not hide a secured AP.
    if entry.dot11BssType != DOT11_BSS_TYPE_INFRASTRUCTURE:
        return None
    length = min(entry.dot11Ssid.uSSIDLength, 32)
    try:
        ssid = bytes(entry.dot11Ssid.ucSSID[:length]).decode('utf8')
    except UnicodeDecodeError:
        return None
    channel = channel_from_mhz(entry.ulChCenterFrequency // 1000)
    if channel is None:
        return None
    rssi = entry.lRssi if -127 <= entry.lRssi <= 0 else None
    return dict(ssid=ssid, rssi=rssi, signal=None if rssi is not None else min(100, entry.uLinkQuality),
                secure=bool(entry.usCapabilityInformation & CAPABILITY_PRIVACY), channel=channel)


def _windows_error(code):
    if code == ERROR_ACCESS_DENIED:
        return HostWifiError('Windows 拒绝了 Wi-Fi 扫描：请在“设置 → 隐私和安全性 → 位置”中开启位置服务，'
                             '并允许桌面应用访问你的位置后重试')
    if code == ERROR_SERVICE_NOT_ACTIVE:
        return HostWifiError('WLAN AutoConfig 服务未运行或电脑没有无线网卡')
    return HostWifiError('电脑扫描 Wi-Fi 失败（错误码 %d）；可在下方手动输入 Wi-Fi 名称' % code)


def scan_windows():
    import ctypes as c
    GUID, INFO, INFO_LIST, ENTRY, BSS_LIST = _windows_types()
    wlan = c.WinDLL('wlanapi.dll')
    handle, negotiated = c.c_void_p(), c.c_uint32()
    code = wlan.WlanOpenHandle(2, None, c.byref(negotiated), c.byref(handle))
    if code:
        raise _windows_error(code)
    try:
        interfaces = c.POINTER(INFO_LIST)()
        code = wlan.WlanEnumInterfaces(handle, None, c.byref(interfaces))
        if code:
            raise _windows_error(code)
        try:
            count = interfaces.contents.dwNumberOfItems
            infos = c.cast(c.byref(interfaces.contents.InterfaceInfo), c.POINTER(INFO * max(count, 1))).contents
            guids = [GUID.from_buffer_copy(infos[i].InterfaceGuid) for i in range(count)]
        finally:
            wlan.WlanFreeMemory(interfaces)
        if not guids:
            raise HostWifiError('未找到电脑的无线网卡；可在下方手动输入 Wi-Fi 名称')
        denied = None
        for guid in guids:
            code = wlan.WlanScan(handle, c.byref(guid), None, None, None)
            if code == ERROR_ACCESS_DENIED:
                denied = code
        time.sleep(WINDOWS_SCAN_WAIT)
        rows, failure = [], denied
        for guid in guids:
            bss = c.POINTER(BSS_LIST)()
            code = wlan.WlanGetNetworkBssList(handle, c.byref(guid), None, DOT11_BSS_TYPE_INFRASTRUCTURE,
                                              False, None, c.byref(bss))
            if code:
                failure = failure or code
                continue
            try:
                total = bss.contents.dwNumberOfItems
                entries = c.cast(c.byref(bss.contents.wlanBssEntries), c.POINTER(ENTRY * max(total, 1))).contents
                for i in range(total):
                    row = bss_row(entries[i])
                    if row:
                        rows.append(row)
            finally:
                wlan.WlanFreeMemory(bss)
        if not rows and failure:
            raise _windows_error(failure)
        return rows
    finally:
        wlan.WlanCloseHandle(handle, None)


def scan():
    """Blocking scan; call from a worker thread. Returns merged rows."""
    if sys.platform == 'win32':
        rows = scan_windows()
    elif sys.platform.startswith('linux'):
        rows = scan_linux()
    else:
        raise HostWifiError('当前系统暂不支持电脑扫描 Wi-Fi；请在下方手动输入 Wi-Fi 名称')
    return merge(rows)
