#!/usr/bin/env python3
"""Show a K1-authorized BLE passkey in a temporary local window, never stdout/files.

Close USB monitors first. This uses physical USB management only: no HELLO,
mode change, CAN/UART data, Bluetooth access or automatic pairing.
"""
import argparse
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from usb_management import LocalUsb


class Reader(QThread):
    code = Signal(str)

    def __init__(self, port):
        super().__init__()
        self.port = port

    def run(self):
        usb = None
        try:
            usb = LocalUsb(self.port)
            while not self.isInterruptionRequested():
                code = usb.pairing_display()
                self.code.emit(code or '未开启配对窗口；长按 K1 2 秒')
                code = None
                for _ in range(10):
                    if self.isInterruptionRequested():
                        break
                    self.msleep(100)
        except Exception:
            # Do not log response bytes, exceptions containing data, or passkeys.
            self.code.emit('USB 读取失败，请检查所选端口并关闭其他 USB 程序')
        finally:
            if usb is not None:
                usb.close()


class Display(QWidget):
    def __init__(self, port):
        super().__init__()
        self.setWindowTitle('CAN Scope · USB 临时配对码')
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('确认 USB 线连接的是目标设备。长按 K1 2 秒，\n在手机系统蓝牙配对框输入下方临时码。窗口最长 60 秒。'))
        self.label = QLabel('正在读取…')
        self.label.setStyleSheet('font-size:24px;padding:20px')
        layout.addWidget(self.label)
        self.reader = Reader(port)
        self.reader.code.connect(self.label.setText)
        self.reader.start()

    def closeEvent(self, event):
        self.label.clear()
        self.reader.code.disconnect()
        self.reader.requestInterruption()
        self.reader.wait()  # USB reads are bounded; keep ownership until closed.
        event.accept()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, help='Explicit native USB device path')
    args = parser.parse_args()
    app = QApplication([])
    window = Display(args.port)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
