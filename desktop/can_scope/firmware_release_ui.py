"""Dialogs for Wi-Fi OTA with firmware fetched from the release page.

The window picks the device; this fetches the list of published firmware,
lets the user choose a version (newest first), downloads and checks it in a
worker thread, then hands the validated image back to the window's normal
Wi-Fi OTA confirmation. Logic lives in firmware_release.py.
"""
import threading

import time

from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QInputDialog, QMessageBox, QProgressDialog

from . import firmware_release
from .i18n import raw, tr


def show_status(window, message, timeout=0):
    """Same as app.show_status (not imported here to keep this module light)."""
    shown = tr(message)
    window.status_source = (message, time.monotonic() + timeout/1000 if timeout else None, shown)
    window.statusBar().showMessage(shown, timeout)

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
        self.target = None   # window.ota_target() chosen before the fetch started
        self.finished.connect(self.on_finished)
        self.progress_changed.connect(self.on_progress)

    # ---- entry point ---------------------------------------------------
    def start(self, target):
        if self.busy or self.window.closing:
            show_status(self.window, '正在获取固件，请稍候')
            return
        self.target = target
        show_status(self.window, '正在从发布页获取固件列表…')
        self.run('listed', lambda cancel: firmware_release.list_firmware(firmware_release.fetch_releases()),
                 '正在从发布页获取固件列表…')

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
                value, error = None, f'获取固件时出错（{type(exc).__name__}），本次未升级，请重试。'
            if cancel.is_set():
                value, error = None, '已取消。'
            self.finished.emit(operation, kind, value, error)
        threading.Thread(target=body, name=f'firmware-release-{kind}', daemon=True).start()

    def show_progress(self, label, cancellable):
        self.close_progress()
        dialog = QProgressDialog(tr(label), tr('取消') if cancellable else '', 0, 0, self.window)
        dialog.setWindowTitle(tr(TITLE))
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
        self.progress.setLabelText(tr(f'正在下载固件… {done / 1024:.0f}' + (f' / {total / 1024:.0f} KB' if total else ' KB')))

    @Slot(int, str, object, str)
    def on_finished(self, operation, kind, value, error):
        if operation != self.operation:
            return
        self.busy = False
        # Cancel pressed (or the progress window closed) after the worker
        # queued its result: drop the result as well.
        if self.cancel.is_set():
            value, error = None, '已取消。'
        self.close_progress()
        if self.window.closing:
            return
        self.window.statusBar().clearMessage()
        if error:
            if error != '已取消。':
                self.offer_fallback(error)
            return
        if kind == 'listed':
            self.choose(*value)
        elif kind == 'image':
            firmware, image = value
            self.window.confirm_wifi_ota(self.target, image,
                                         f'{raw(firmware["name"])}（发布页 {raw(firmware["tag"] or firmware["version"])}）')

    # ---- steps ---------------------------------------------------------
    def offer_fallback(self, error):
        box = QMessageBox(QMessageBox.Icon.Warning, tr(TITLE), tr(error), parent=self.window)
        local = box.addButton(tr('选择本地固件…'), QMessageBox.ButtonRole.ActionRole)
        page = box.addButton(tr('打开发布页'), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr('关闭'), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(firmware_release.RELEASE_PAGE))
        elif box.clickedButton() is local and self.target is not None:
            # Still bound to the device chosen at the start, not just its tab number.
            self.window.update_firmware(target=self.target)

    def choose(self, packages, skipped):
        # A newer release whose package is unusable must not silently turn an
        # older one into "the latest": say why, and make the user pick.
        newer = [item for item in skipped
                 if firmware_release.parse_version(item['version']) > firmware_release.parse_version(packages[0]['version'])]
        labels = [tr(f'{raw(item["version"])}（发布 {raw(item["tag"]) if item["tag"] else "未命名"}）'
                     + ('　最新' if index == 0 and not newer else ''))
                  for index, item in enumerate(packages)]
        device = self.window.ota_target_label(self.target)
        # Each part is translated on its own: the device label and the skip
        # reasons carry their own separators, which would break one long key.
        prompt = tr(f'目标设备：{device}') + '\n' + tr('选择要安装的固件版本：')
        if newer:
            prompt = (tr('以下较新的固件无法使用，已跳过：') + '\n'
                      + '\n'.join('· ' + tr(item['message']) for item in newer) + '\n\n' + prompt)
        if len(packages) == 1 and not newer:
            chosen = packages[0]
        else:
            label, ok = QInputDialog.getItem(self.window, tr(TITLE), prompt, labels, 0, False)
            if not ok or self.window.closing:
                return
            chosen = packages[labels.index(label)]
        operation = self.operation + 1  # the id run() assigns below

        def work(cancel):
            image = firmware_release.fetch_image(
                chosen, progress=lambda done, total: self.progress_changed.emit(operation, done, total),
                cancelled=cancel.is_set)
            return chosen, image
        show_status(self.window, f'正在下载固件 {raw(chosen["version"])}…')
        self.run('image', work, f'正在下载固件 {raw(chosen["version"])}…')
