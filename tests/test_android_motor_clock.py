"""Android releases motor writes by the clock of now, never by a queued callback's arrival time.

MotorSession checks the first-renewal window when it hands out the enable frame
(MotorControlTest covers that). This guards the MainActivity side: a write
completion or guard reply queued at 65 ms but handled at 370 ms must not let
nextPacket()/event() judge the window by 65 ms.
"""
from pathlib import Path
import re

source = (Path(__file__).resolve().parents[1] /
          'android/app/src/main/java/dev/qianmo/canview/MainActivity.java').read_text(encoding='utf-8')
start = source.index('private void drainControlEvents(')
body = source[start:source.index('private final Runnable queryTick', start)]
assert 'pumpMotor(' in body and 'motor.event(' in body
assert not re.search(r'pumpMotor\(\s*event\.arrived\s*\)', body), 'pumpMotor must use the current clock'
assert not re.search(r'motor\.event\([^;]*event\.arrived', body), 'guard replies must be judged by the current clock'
for call in re.findall(r'pumpMotor\(([^;]*?)\);', body):
    assert call.strip() == 'SystemClock.elapsedRealtime()', call
print('Android motor clock: guard replies and released writes use the current clock PASS')
