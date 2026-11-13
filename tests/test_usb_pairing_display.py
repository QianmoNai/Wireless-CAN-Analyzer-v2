"""Offline Qt dialog lifecycle. The fake reader never opens a USB/BLE device."""
import importlib.util
import sys
import time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'scripts'))
spec = importlib.util.spec_from_file_location('pairing_display', root/'scripts/usb-pairing-display.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class FakeUsb:
    closed = False
    reads = 0
    def __init__(self, port):
        assert port == 'TEST-OFFLINE'
    def pairing_display(self):
        FakeUsb.reads += 1
        return '123456' if FakeUsb.reads == 1 else None  # synthetic test vector
    def close(self):
        FakeUsb.closed = True

app = QApplication([])
with patch.object(module, 'LocalUsb', FakeUsb):
    window = module.Display('TEST-OFFLINE')
    window.show()
    def wait_for(predicate):
        deadline = time.monotonic()+4
        while not predicate() and time.monotonic()<deadline:
            app.processEvents()
            time.sleep(.01)
        assert predicate()
    wait_for(lambda: window.label.text() == '123456')
    wait_for(lambda: '未开启' in window.label.text())
    window.close()
    assert not window.reader.isRunning() and FakeUsb.closed and not window.label.text()
print('USB pairing display: ephemeral Qt label, expired window clears, bounded worker shutdown; fake USB only PASS')
