"""Dialogs for the manual desktop software update (logic in app_update.py)."""
from pathlib import Path
import tempfile
import threading
import time

from PySide6.QtCore import QObject, Signal, Slot, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

from . import __version__
from . import app_update
from .i18n import raw, tr


def show_status(window, message, timeout=0):
    """Same as app.show_status (not imported here to keep this module light)."""
    shown = tr(message)
    window.status_source = (message, time.monotonic() + timeout/1000 if timeout else None, shown)
    window.statusBar().showMessage(shown, timeout)


TITLE = '软件更新'


class AppUpdater(QObject):
    """One update operation at a time; workers report back via queued signals."""
    finished = Signal(int, str, object, str)   # operation, kind, value, error

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.platform = app_update.platform_name()
        self.operation = 0
        self.busy = False
        self.cancel = threading.Event()
        self.progress = None
        self.download_dir = None
        self.finished.connect(self.on_finished)
        self.progress_changed.connect(self.on_progress)
        self.result_file = Path(window.folder)/app_update.RESULT_FILE
        QTimer.singleShot(0, self.report_last_result)

    def report_last_result(self):
        """Tell the user once how the previous folder swap ended."""
        outcome = app_update.take_result(self.result_file)
        if outcome is None or self.window.closing:
            return
        code, message = outcome
        if message is None:
            show_status(self.window, f'已更新到 {__version__}', 10000)
        else:
            QMessageBox.warning(self.window, tr(TITLE), tr(message))

    # ---- entry points -------------------------------------------------
    def check(self):
        if self.busy or self.window.closing:
            return
        if self.platform is None:
            QMessageBox.information(self.window, tr(TITLE), tr('当前系统没有桌面安装包。'))
            return
        show_status(self.window, '正在检查软件更新…')
        platform = self.platform

        def work(cancel):
            release = app_update.fetch_latest()
            return app_update.find_update(release, __version__, platform)
        self.run('checked', work, '正在检查更新…', cancellable=False)

    def install_local(self):
        if self.busy or self.window.closing:
            return
        if self.platform is None:
            QMessageBox.information(self.window, tr(TITLE), tr('当前系统没有桌面安装包。'))
            return
        pattern = '*.tar.gz' if self.platform == 'Linux' else '*.zip'
        path, _ = QFileDialog.getOpenFileName(self.window, tr('选择 CAN Scope 桌面安装包'), '',
                                              tr(f'CAN Scope {self.platform} 安装包 ({pattern})'))
        if not path:
            return
        info = app_update.package_info(Path(path).name)
        if info is not None and info[1] != self.platform:
            QMessageBox.warning(self.window, tr(TITLE), tr(f'这是 {info[1]} 安装包，当前系统需要 {self.platform} 安装包。'))
            return
        self.confirm_install(Path(path), info[0] if info else None)

    def shutdown(self):
        self.operation += 1
        self.cancel.set()
        self.close_progress()
        self.clean_download()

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
            except app_update.UpdateError as exc:
                value, error = None, str(exc) or '操作失败'
            except Exception as exc:  # report, never crash the UI thread
                value, error = None, f'{type(exc).__name__}: {exc}'
            if not cancel.is_set() or kind == 'checked':
                self.finished.emit(operation, kind, value, error)
            else:
                self.finished.emit(operation, kind, None, '已取消。')
        threading.Thread(target=body, name=f'app-update-{kind}', daemon=True).start()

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

    def clean_download(self):
        if self.download_dir is not None:
            self.download_dir.cleanup()
            self.download_dir = None

    progress_changed = Signal(int, int, int)

    @Slot(int, int, int)
    def on_progress(self, operation, done, total):
        if operation != self.operation or self.progress is None:
            return
        if total > 0:
            self.progress.setMaximum(1000)
            self.progress.setValue(min(1000, done * 1000 // total))
        self.progress.setLabelText(tr(f'正在下载… {done / 1048576:.1f}' + (f' / {total / 1048576:.1f} MB' if total else ' MB')))

    @Slot(int, str, object, str)
    def on_finished(self, operation, kind, value, error):
        if operation != self.operation:
            return
        self.busy = False
        self.close_progress()
        if self.window.closing:
            return
        self.window.statusBar().clearMessage()
        self.window.status_source = None
        if error:
            self.clean_download()
            if kind in ('checked', 'download') and error != '已取消。':
                self.offer_release_page(error)
            elif error != '已取消。':
                QMessageBox.warning(self.window, tr(TITLE), tr(error))
            return
        if kind == 'checked':
            self.checked(value)
        elif kind == 'download':
            self.confirm_install(value[0], value[1], downloaded=True)
        elif kind == 'extracted':
            self.restart(value)

    # ---- steps ---------------------------------------------------------
    def offer_release_page(self, error):
        box = QMessageBox(QMessageBox.Icon.Warning, tr(TITLE), tr(error), parent=self.window)
        page = box.addButton(tr('打开发布页'), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr('关闭'), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(app_update.RELEASE_PAGE))

    def checked(self, update):
        if not update['newer']:
            show_status(self.window, f'已是最新版本 {__version__}', 8000)
            QMessageBox.information(self.window, tr(TITLE), tr(f'当前版本 {__version__} 已是最新。\n最新发布：{update["tag"] or update["version"]}'))
            return
        if app_update.installed_folder() is None:
            box = QMessageBox(QMessageBox.Icon.Information, tr(TITLE),
                tr(f'发现新版本 {update["version"]}（当前 {__version__}）。\n'
                   '当前是从源码运行，无法自动替换程序文件。请用 git 更新源码，或在发布页下载打包版本。'), parent=self.window)
            page = box.addButton(tr('打开发布页'), QMessageBox.ButtonRole.ActionRole)
            box.addButton(tr('关闭'), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is page:
                QDesktopServices.openUrl(QUrl(update['page']))
            return
        size = f'{update["size"] / 1048576:.1f} MB' if update['size'] else '未知大小'
        notes = update['notes'].strip()
        if len(notes) > 600:
            notes = notes[:600] + '…'
        # Release notes are shown as published; only the surrounding text follows the UI language.
        text = '\n'.join((tr(f'发现新版本 {update["version"]}（当前 {__version__}）。'),
                          tr(f'安装包：{raw(update["name"])}，{size}'),
                          tr('下载后会核对发布的 SHA-256，再询问是否安装。')))
        if notes:
            heading = tr('发布说明：')
            text += f'\n\n{heading}\n{notes}'
        box = QMessageBox(QMessageBox.Icon.Information, tr(TITLE), text, parent=self.window)
        start = box.addButton(tr('下载'), QMessageBox.ButtonRole.AcceptRole)
        page = box.addButton(tr('打开发布页'), QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton(tr('以后再说'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(start)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(update['page']))
        elif box.clickedButton() is start:
            self.start_download(update)

    def start_download(self, update):
        self.clean_download()
        self.download_dir = tempfile.TemporaryDirectory(prefix='can-scope-download-', ignore_cleanup_errors=True)
        destination = Path(self.download_dir.name)/update['name']
        operation = self.operation + 1  # the id run() assigns below

        def work(cancel):
            digest = app_update.fetch_checksum(update)
            app_update.download(update, destination, digest,
                                progress=lambda done, total: self.progress_changed.emit(operation, done, total),
                                cancelled=cancel.is_set)
            return destination, update['version']
        self.run('download', work, '正在下载…')

    def confirm_install(self, path, version, downloaded=False):
        folder = app_update.installed_folder()
        if folder is None:
            if downloaded:
                show_status(self.window, '当前从源码运行：安装包已下载但不会自动替换', 8000)
            QMessageBox.information(self.window, tr(TITLE),
                tr('当前是从源码运行，无法替换程序文件。请用 git 更新源码，或解压新安装包后运行其中的 CAN-Scope。'))
            self.clean_download()
            return
        try:
            app_update.check_writable(folder)
        except app_update.UpdateError as exc:
            QMessageBox.warning(self.window, tr(TITLE), tr(str(exc)))
            self.clean_download()
            return
        downgrade = False
        if version is None:
            relation = '安装包文件名没有版本号，无法比较新旧。'
        else:
            new, old = app_update.parse_version(version), app_update.parse_version(__version__)
            downgrade = new < old
            relation = (f'从 {__version__} 升级到 {version}。' if new > old else
                        f'{version} 与当前版本相同，将重新安装。' if new == old else
                        f'{version} 低于当前 {__version__}，将降级。')
        if not self.window.confirm_action(TITLE,
                f'{relation}\n安装包：{raw(path.name)}\n安装位置：{raw(folder)}\n\n'
                '程序会断开所有设备、关闭并替换为新版本，然后自动重新打开。设备配置保存在用户数据目录，不受影响。',
                '安装并重启', destructive=downgrade):
            self.clean_download()
            return
        platform = self.platform
        self.run('extracted', lambda cancel: (folder, app_update.extract(path, platform, folder)), '正在检查并解压安装包…', cancellable=False)

    def restart(self, value):
        folder, staged = value
        try:
            argv = app_update.helper_command(self.platform, folder, staged, self.result_file)
            app_update.start_helper(argv, folder.parent)
        except OSError as exc:
            QMessageBox.warning(self.window, tr(TITLE), tr(f'无法启动更新程序：{exc}'))
            return
        finally:
            self.clean_download()
        show_status(self.window, '正在关闭以完成更新…')
        self.window.close()
        QApplication.instance().quit()
