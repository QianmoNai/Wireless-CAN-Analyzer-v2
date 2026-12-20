"""Android keeps device links across window changes that are not the user leaving the app.

Without these configChanges, split screen, folding/unfolding, freeform resizing
and a system language change recreate MainActivity, which closes every BLE/LAN
link and drops the monitor history. This guards the manifest flags, the
language refresh in onConfigurationChanged, the keep-screen-on hold while a
device is linked, and the export picker grace period in onStop.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
manifest = (root / 'android/app/src/main/AndroidManifest.xml').read_text(encoding='utf-8')
source = (root / 'android/app/src/main/java/dev/qianmo/canview/MainActivity.java').read_text(encoding='utf-8')

flags = set(re.search(r'android:name="dev\.qianmo\.canview\.MainActivity"[^>]*android:configChanges="([^"]+)"', manifest).group(1).split('|'))
for flag in ('orientation', 'screenSize', 'smallestScreenSize', 'screenLayout', 'keyboardHidden', 'uiMode', 'locale', 'layoutDirection'):
    assert flag in flags, f'configChanges lacks {flag}'
# Density and font scale change dp/sp sizes built in Java; let those recreate.
assert 'density' not in flags and 'fontScale' not in flags

start = source.index('@Override public void onConfigurationChanged(')
body = source[start:source.index('\n', start)]
assert 'systemLanguage()' in body and 'refreshLanguage()' in body, 'a system language change must refresh page text'
assert 'renderTabs()' in body, 'a size change must redraw the tab strip'

start = source.index('void updateScreenHold()')
hold = source[start:source.index('\n    }', start)]
assert 'firmwareOta != null' in hold and 'ScreenHold.linking(p.closed, p.ready, p.lanConnecting, p.gatt != null, p.bleRetryWait)' in hold
assert 'FLAG_KEEP_SCREEN_ON' in hold
# Every other place leaves the flag to updateScreenHold so the OTA end cannot clear it under a live link.
outside = source[:start] + source[start + len(hold):]
assert 'FLAG_KEEP_SCREEN_ON' not in outside, 'only updateScreenHold may set or clear FLAG_KEEP_SCREEN_ON'
state = source[source.index('void state(String value, String message)'):]
state = state[:state.index('\n    }')]
assert 'updateScreenHold()' in state

start = source.index('@Override protected void onStop()')
stop = source[start:source.index('@Override protected void onDestroy()', start)]
assert 'exportPicker.leave()' in stop and 'releaseMotor(' in stop and 'EXPORT_PICKER_GRACE_MS' in stop
# A delayed disconnect only fires for the absence that scheduled it (PickerGraceTest covers the numbers):
# the export grace needs the same open picker, the Wi-Fi setup timer the same absence.
assert 'exportPicker.holds(away)' in stop
network = stop[stop.index('p.networkBusy()'):]
network = network[:network.index('65000')]
assert 'exportPicker.away(away)' in network
# The export grace is checked before the Wi-Fi setup branch.
assert stop.index('if(picker)') < stop.index('p.networkBusy()')
# Export is refused while Wi-Fi setup runs, so the two timers never race.
start = source.index('private void beginExport()')
begin = source[start:source.index('collectExport(', start)]
assert 'p.networkBusy()' in begin and '请先完成 Wi-Fi 配置' in begin
assert 'updateScreenHold()' in stop
assert re.search(r'exportPicker\.opened\(\);startActivityForResult\(intent,EXPORT_CONFIG\)', source)
assert 'if(request==EXPORT_CONFIG)exportPicker.closed();' in source
start = source.index('@Override protected void onStart()')
assert 'exportPicker.returned()' in source[start:source.index('\n', start)]
# The release reason is shown even when the stop write failed, so it must not claim the motor stopped.
assert '已停机' not in stop

# A LAN handshake finishing behind the picker completes; elsewhere in the background it is fully released.
start = source.index('public void connected(LanTransport source)')
connected = source[start:source.index('public void packet(', start)]
assert '!foreground&&!exportPicker.open()' in connected and 'disconnectDevice()' in connected

# Closing a device tab re-evaluates the screen hold (the last linked device may be gone).
start = source.index('.setPositiveButton("关闭"')
assert 'updateScreenHold()' in source[start:source.index('.setNegativeButton(', start)]
# BLE: the screen hold follows the link from connectGatt to the end (ScreenHoldTest models this order).
start = source.index('private void startConnection(')
connect = source[start:source.index('private boolean retryTransientBle(', start)]
assert re.search(r'boolean preserveRetry=bleRetrying,retryWait=bleRetryWait;\s*disconnectDevice\(\);\s*bleRetryWait=retryWait;', connect)
opened = connect.index('gatt = device.connectGatt(')
null_check = connect.index('if(gatt==null){fail(', opened)
hold_now = connect.index('bleRetryWait=false;updateScreenHold();', null_check)
assert hold_now < connect.index('main.postDelayed(', opened), 'recompute the screen hold as soon as connectGatt returns a GATT'
start = source.index('private boolean retryTransientBle(')
retry = source[start:source.index('private void disconnectDevice()', start)]
assert retry.index('disconnectDevice();') < retry.index('bleRetryWait=true;') < retry.index('state("connecting"')
timer = retry[retry.index('main.postDelayed('):]
assert 'if(token!=generation)return;' in timer and 'if(gatt==null)bleRetryWait=false;' in timer
assert timer.index('startConnection(') < timer.index('if(gatt==null)bleRetryWait=false;') < timer.index('updateScreenHold();')
start = source.index('private void disconnectDevice()')
assert 'bleRetryWait=false;' in source[start:source.index('\n    }', start)]
print('Android keep links: window changes keep links, screen stays on while linked, export picker grace PASS')
