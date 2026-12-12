"""Dialogs for Wi-Fi OTA with firmware fetched from the release page.

The window picks the device; this fetches the list of published firmware,
lets the user choose a version (newest first), downloads and checks it in a
worker thread, then hands the validated image back to the window's normal
Wi-Fi OTA confirmation. Logic lives in firmware_release.py.
"""
import threading

from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QInputDialog, QMessageBox, QProgressDialog

from . import firmware_release

TITLE = 'Wi-Fi 联网升级固件'


class FirmwareFetcher(QObject):
    """One fetch at a time; workers report back via queued signals."""
    finished = Signal(int, str, object, str)   # operation, kind, value, error
    progress_changed = Signal(int, int, int)    # operation, done, total

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.operation = 0
        self.busy = False
        self.cancel = threading.Event()
        self.progress = None
        self.target = None   # (slot, view) chosen before the fetch started
        self.finished.connect(self.on_finished)
        self.progress_changed.connect(self.on_progress)

    # ---- entry point ---------------------------------------------------
    def start(self, slot, view):
        if self.busy or self.window.closing:
            self.window.statusBar().showMessage('正在获取固件，请稍候')
            return
        self.target = (slot, view)
        self.window.statusBar().showMessage('正在从发布页获取固件列表…')
        self.run('listed', lambda cancel: firmware_release.list_firmware(firmware_release.fetch_releases()),
                 '正在从发布页获取固件列表…', cancellable=False)

    def shutdown(self):
        self.operation += 1
        self.cancel.set()
        self.close_progress()

    # ---- workers -------------------------------------------------------
    def run(self, kind, work, label, cancellable=True):
        self.busy = True
        self.operation += 1
        operation = self.operation
        self.cancel = threading.Event()
        cancel = self.cancel
        self.show_progress(label, cancellable)

        def body():
            try:
                value, error = work(cancel), ''
            except firmware_release.UpdateError as exc:
                value, error = None, str(exc) or '操作失败'
            except Exception as exc:  # report, never crash the UI thread
                value, error = None, f'{type(exc).__name__}: {exc}'
            if cancel.is_set() and kind != 'listed':
                value, error = None, '已取消。'
            self.finished.emit(operation, kind, value, error)
        threading.Thread(target=body, name=f'firmware-release-{kind}', daemon=True).start()

    def show_progress(self, label, cancellable):
        self.close_progress()
        dialog = QProgressDialog(label, '取消' if cancellable else '', 0, 0, self.window)
        dialog.setWindowTitle(TITLE)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        if not cancellable:
            dialog.setCancelButton(None)
        dialog.canceled.connect(self.cancel.set)
        dialog.show()
        self.progress = dialog

    def close_progress(self):
        if self.progress is not None:
            dialog, self.progress = self.progress, None
            dialog.canceled.disconnect()
            dialog.close()
            dialog.deleteLater()

    @Slot(int, int, int)
    def on_progress(self, operation, done, total):
        if operation != self.operation or self.progress is None:
            return
        if total > 0:
            self.progress.setMaximum(1000)
            self.progress.setValue(min(1000, done * 1000 // total))
        self.progress.setLabelText(f'正在下载固件… {done / 1024:.0f}' + (f' / {total / 1024:.0f} KB' if total else ' KB'))

    @Slot(int, str, object, str)
    def on_finished(self, operation, kind, value, error):
        if operation != self.operation:
            return
        self.busy = False
        self.close_progress()
        if self.window.closing:
            return
        self.window.statusBar().clearMessage()
        if error:
            if error != '已取消。':
                self.offer_fallback(error)
            return
        if kind == 'listed':
            self.choose(value)
        elif kind == 'image':
            slot, view = self.target
            firmware, image = value
            self.window.confirm_wifi_ota(slot, view, image,
                                         f'{firmware["name"]}（发布页 {firmware["tag"] or firmware["version"]}）')

    # ---- steps ---------------------------------------------------------
    def offer_fallback(self, error):
        box = QMessageBox(QMessageBox.Icon.Warning, TITLE, error, parent=self.window)
        local = box.addButton('选择本地固件…', QMessageBox.ButtonRole.ActionRole)
        page = box.addButton('打开发布页', QMessageBox.ButtonRole.ActionRole)
        box.addButton('关闭', QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(firmware_release.RELEASE_PAGE))
        elif box.clickedButton() is local and self.target is not None:
            self.window.update_firmware(slot=self.target[0])

    def choose(self, packages):
        labels = [f'{item["version"]}（发布 {item["tag"] or "未命名"}）' + ('　最新' if index == 0 else '')
                  for index, item in enumerate(packages)]
        slot = self.target[0]
        if len(packages) == 1:
            chosen = packages[0]
        else:
            label, ok = QInputDialog.getItem(self.window, TITLE,
                f'选择要安装到设备 {slot} 的固件版本：', labels, 0, False)
            if not ok or self.window.closing:
                return
            chosen = packages[labels.index(label)]
        operation = self.operation + 1  # the id run() assigns below

        def work(cancel):
            image = firmware_release.fetch_image(
                chosen, progress=lambda done, total: self.progress_changed.emit(operation, done, total),
                cancelled=cancel.is_set)
            return chosen, image
        self.window.statusBar().showMessage(f'正在下载固件 {chosen["version"]}…')
        self.run('image', work, f'正在下载固件 {chosen["version"]}…')
