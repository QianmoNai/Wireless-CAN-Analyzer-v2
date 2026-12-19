"""Qt shell. Web UI only loads packaged files; native access is allowlisted."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from .rendering import configure
configure()
from shiboken6 import delete, isValid

from PySide6.QtCore import QObject, Signal, Slot, QTimer, QUrl, QFile, QSaveFile, QIODevice, QStandardPaths, QEvent, QLocale, QLibraryInfo, QTranslator, Qt
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import QApplication, QMainWindow, QTabWidget, QToolBar, QToolButton, QMenu, QWidget, QSizePolicy, QFileDialog, QMessageBox, QInputDialog
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineUrlRequestInterceptor, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from .engine import Channel
from .connection_store import load_connection, save_connection
from . import __version__
from . import csv_export
from . import fault_log
from . import i18n
from .i18n import tr

SOURCE = Path(__file__).resolve().parent
ASSETS = Path(sys._MEIPASS)/'assets' if hasattr(sys, '_MEIPASS') else SOURCE.parents[1]/'android/app/src/main/assets'

# Shared iOS palette tokens matching android/app/src/main/assets/interface.css.
IOS_PALETTES = {
    'light': {
        'bg': '#F2F2F7',
        'bar': '#F9F9FB',
        'surface': '#FFFFFF',
        'track': '#E5E5EA',
        'accent': '#007AFF',
        'tint': '#E5F1FF',
        'ink': '#1C1C1E',
        'muted': '#6C6C70',
        'disabled': '#8E8E93',
        'separator': '#D1D1D6',
        'danger': '#D70015',
        'danger_tint': 'rgba(255, 59, 48, 0.12)',
    },
    'dark': {
        'bg': '#000000',
        'bar': '#1C1C1E',
        'surface': '#2C2C2E',
        'track': '#1C1C1E',
        'accent': '#0A84FF',
        'tint': '#172B44',
        'ink': '#FFFFFF',
        'muted': '#AEAEB2',
        'disabled': '#636366',
        'separator': '#38383A',
        'danger': '#FF453A',
        'danger_tint': 'rgba(255, 69, 58, 0.18)',
    },
}


def _channels(value):
    return [int(value[i:i + 2], 16) for i in (1, 3, 5)]


def _hex(c):
    return '#' + ''.join(f'{round(v):02X}' for v in c)


def _luminance(c):
    linear = [(v / 255) / 12.92 if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a, b):
    x, y = _luminance(a), _luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def accent_ink(accent, background):
    """Darken/lighten the accent until text in it reaches WCAG AA (4.5:1) on background.

    Mirrors accentTokens() in monitor.js so Qt chrome and the WebView agree."""
    rgb, bg = _channels(accent), _channels(background)
    target = [0, 0, 0] if _luminance(bg) > 0.5 else [255, 255, 255]
    for step in range(51):
        t = step / 50
        mixed = [v + (target[i] - v) * t for i, v in enumerate(rgb)]
        if _contrast(mixed, bg) >= 4.5:
            return _hex(mixed)
    return _hex(target)


APPEARANCE_OPTIONS = {
    'darkSurface': ('black', 'gray', 'tinted'),
    'radius': ('standard', 'compact', 'round'),
    'contrast': ('standard', 'high'),
    'glass': ('off', 'light', 'strong'),
    'fontSize': ('standard', 'small', 'large'),
    'density': ('standard', 'compact'),
    'motion': ('standard', 'reduced'),
}


# The first choice is the plain look; these start a fresh install elsewhere (APPEARANCE_DEFAULTS in monitor.js).
APPEARANCE_DEFAULTS = {'glass': 'strong'}


def normalize_appearance(value):
    """Keep only known appearance keys/values (same rules as normalizeAppearance in monitor.js)."""
    value = value if isinstance(value, dict) else {}
    return {key: value.get(key) if value.get(key) in choices else APPEARANCE_DEFAULTS.get(key, choices[0])
            for key, choices in APPEARANCE_OPTIONS.items()}


def glass_wash(appearance):
    """Strength of the page's accent wash (--glass-wash in interface.css); 0 when glass is off."""
    if appearance.get('glass') not in ('light', 'strong'):
        return 0
    if appearance.get('contrast') == 'high':
        return 0.22
    return 0.46 if appearance['glass'] == 'strong' else 0.30


# Accent share along the page's top edge at 0, 25, 50, 75 and 100 % of the width, per unit of
# wash, measured from html[data-glass] body::before (same table as ThemeColors.java).
GLASS_TOP_EDGE = (0.80, 0.60, 0, 0, 0.13)


def glass_bar_colors(appearance, accent, base, strength=1.0):
    """The five evenly spaced colours of the top chrome under glass, or [] when glass is off.
    strength < 1 tones the wash down (see glass_strength)."""
    wash = glass_wash(appearance) * strength
    if not wash:
        return []
    rgb, under = _channels(accent), _channels(base)
    return [_hex([b + (a - b) * wash * k for a, b in zip(rgb, under)]) for k in GLASS_TOP_EDGE]


def plate_alpha(texts, fill, colors, lowest=0.45):
    """Opacity of the plate (fill) behind texts drawn on the glass bar: the lowest, from
    `lowest` up, at which every text reads on it over every bar colour as well as on the
    opaque plate, up to 4.5:1. Opaque (1.0) always qualifies, so text colours never change."""
    def good(alpha):
        return all(min(_contrast(_channels(text), _channels(composite(fill, alpha, c))) for c in colors)
                   >= min(4.5, _contrast(_channels(text), _channels(fill))) - 1e-9 for text in texts)
    for step in range(round(lowest * 20), 20):
        if good(step / 20):
            return step / 20
    return 1.0


def composite(fill, alpha, background):
    """A translucent fill over an opaque background, as drawn."""
    f, b = _channels(fill), _channels(background)
    return _hex([y + (x - y) * alpha for x, y in zip(f, b)])


def glass_bar_gradient(appearance, accent, base, strength=1.0):
    """Qt gradient for the top chrome under glass, continuing the wash at the top of the page."""
    colors = glass_bar_colors(appearance, accent, base, strength)
    if not colors:
        return None
    stops = ', '.join(f'stop:{i / 4:g} {c}' for i, c in enumerate(colors))
    return f'qlineargradient(x1:0, y1:0, x2:1, y2:0, {stops})'


def _rgba(value, alpha):
    r, g, b = _channels(value)
    return f'rgba({r}, {g}, {b}, {alpha})'


def glass_chrome_rules(t, appearance, accent):
    """Style sheet rules for the toolbar and tab strip under glass ('' when glass is off).

    The bars continue the page's accent wash. Buttons and tabs sit on translucent plates
    whose opacity is chosen so their usual text colours read as well as on the plain bars
    (up to 4.5:1) over every colour of the wash; hover is opaque, like the plain bars."""
    colors = glass_bar_colors(appearance, accent, t['bg'])
    if not colors:
        return ''
    gradient = glass_bar_gradient(appearance, accent, t['bg'])
    # Text keeps its usual colours (red delete, accent tabs); the plate under it is only as
    # translucent as that allows, so the wash shows around and faintly through it.
    button = plate_alpha([t['ink'], t['muted'], t['accent']], t['bar'], colors)
    danger = plate_alpha([t['danger']], t['bar'], colors)
    tab_alpha = plate_alpha([t['muted']], t['track'], colors)
    selected_alpha = plate_alpha([t['accent']], t['surface'], colors, 0.6)
    return f"""
            QToolBar {{ background: {gradient}; border-bottom: 1px solid {_rgba(t['separator'], 0.5)}; }}
            QToolBar QToolButton {{ background: {_rgba(t['bar'], button)}; }}
            QToolBar QToolButton#dangerAction {{ background: {_rgba(t['bar'], danger)}; }}
            QToolBar QToolButton#dangerAction:hover, QToolBar QToolButton#dangerAction:pressed {{ background: {composite(t['danger'], 0.15, t['bar'])}; }}
            QToolBar QToolButton:hover, QToolBar QToolButton:pressed {{ background: {composite(accent, 0.14, t['bar'])}; }}
            QTabWidget {{ background: {gradient}; }}
            QTabBar {{ background: transparent; }}
            QTabBar::tab {{ background: {_rgba(t['track'], tab_alpha)}; }}
            QTabBar::tab:selected {{ background: {_rgba(t['surface'], selected_alpha)}; border: 1px solid {_rgba(t['separator'], 0.6)}; }}
        """


def dark_surface_palette(t, surface, accent):
    """Match the WebView's gray / accent-tinted dark backgrounds in the Qt chrome."""
    if surface == 'gray':
        t.update(bg='#1C1C1E', bar='#2C2C2E', surface='#3A3A3C', track='#2C2C2E')
    elif surface == 'tinted':
        rgb = _channels(accent)
        tint = lambda base, k: _hex([b + (a - b) * k for a, b in zip(rgb, _channels(base))])
        t.update(bg=tint('#000000', 0.05), bar=tint('#1C1C1E', 0.08), surface=tint('#2C2C2E', 0.10), track=tint('#1C1C1E', 0.08))
    return t


def accent_on(accent):
    """Text colour for labels drawn on an accent fill: white, or a deep shade of the accent."""
    rgb = _channels(accent)
    return '#FFFFFF' if _contrast(rgb, [255, 255, 255]) >= 3 else _hex([v * 0.18 for v in rgb])


class Runtime(QObject):
    message = Signal(int, str, str)
    removed = Signal(int, str, bool)
    # An error no channel caught (asyncio task, callback): logged, then shown in the window.
    fault = Signal()
    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.diagnostic_log = None
        self.channels = {}
        self.removals = {}
        self.loop = asyncio.new_event_loop()
        self.loop.set_exception_handler(fault_log.loop_handler(self.fault.emit))
        self.thread = threading.Thread(target=self.loop.run_forever, name='CAN transports', daemon=True)
        self.thread.start()

    def _create_channel(self, slot):
        path = self.folder/f'connection-{slot}.json'
        try:
            saved = load_connection(path)
        except (OSError, ValueError):
            saved = {}
        def emit(kind, data):
            if self.channels.get(slot) is channel and not channel.closed:
                self.message.emit(slot, kind, json.dumps(data, ensure_ascii=False))
        def save(value):
            if self.channels.get(slot) is channel and not channel.closed:
                save_connection(path, value)
        channel = Channel(emit, saved, save)
        if self.diagnostic_log is not None:
            channel.enable_wifi_diagnostics(self.diagnostic_log, slot)
        self.channels[slot] = channel
        channel.start()

    def add(self, slot):
        async def create():
            if slot in self.channels:
                raise ValueError('设备已存在')
            self._create_channel(slot)
        asyncio.run_coroutine_threadsafe(create(), self.loop).result(3)

    def remove(self, slot):
        async def retire():
            if slot in self.removals:
                return
            channel = self.channels.get(slot)
            if channel is None:
                self.removed.emit(slot, '', True)
                return
            if channel.updating_firmware or channel.ota_queued:
                self.removed.emit(slot, '请等待固件升级完成后再删除设备', False)
                return
            self.removals[slot] = asyncio.current_task()
            error = ''
            try:
                await channel.close()
            except Exception as exc:
                # The old command worker is stopped. Restore an idle worker
                # with its saved connection so the same tab can reconnect.
                self._create_channel(slot)
                self.channels[slot].state('idle', '连接已断开')
                error = f'关闭设备失败：{exc}'
            else:
                del self.channels[slot]
            finally:
                del self.removals[slot]
            # Messages and this completion share one sending thread. The GUI
            # can reuse the slot after receiving this final queued signal.
            self.removed.emit(slot, error, True)
        asyncio.run_coroutine_threadsafe(retire(), self.loop)

    def call(self, slot, name, args):
        def execute():
            channel = self.channels.get(slot)
            if channel is None:
                return
            try:
                channel.submit(name, args)
            except Exception as e:
                self.message.emit(slot, 'error', json.dumps(dict(message=str(e))))
        self.loop.call_soon_threadsafe(execute)

    def disconnect_all(self):
        def execute():
            for channel in self.channels.values():
                channel.submit('disconnectAll', [])
        self.loop.call_soon_threadsafe(execute)

    def stop(self):
        async def shutdown():
            await asyncio.gather(*self.removals.values(), return_exceptions=True)
            await asyncio.gather(*(c.close() for c in self.channels.values()), return_exceptions=True)
        asyncio.run_coroutine_threadsafe(shutdown(), self.loop).result(8)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(2)


class LocalOnly(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        allowed = url.scheme() == 'file' and Path(url.toLocalFile()).resolve().parent == ASSETS.resolve()
        info.block(not allowed)


JS_ERROR_LIMIT = 100
FAULT_NOTICE_SECONDS = 30


class Page(QWebEnginePage):
    def __init__(self, profile, parent, entry='index.html'):
        super().__init__(profile, parent)
        self.entry = entry

    def acceptNavigationRequest(self, url, kind, main):
        return url.scheme() == 'file' and Path(url.toLocalFile()).resolve() == (ASSETS/self.entry).resolve()

    def javaScriptConsoleMessage(self, level, message, line, source):
        # No payloads or credentials are printed to the terminal.
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            window = self.parent()
            errors = window.js_errors
            # Kept for the smoke report and the log; a page that keeps failing must not grow it forever.
            if len(errors) < JS_ERROR_LIMIT:
                errors.append((Path(source).name, line, message))
                fault_log.LOG.error('page error %s:%s %s', Path(source).name, line, message[:160])
            window.background_fault()


# App-wide settings, changed from a device page's 应用设置 or from the home page's own 应用设置.
# reducedTransparency is the system 降低透明度 switch as the visible page sees it (not saved).
APP_SETTINGS = ('setDeveloperMode', 'setTheme', 'setThemeAccent', 'setLanguage', 'setThemeAppearance', 'reducedTransparency')


def apply_app_setting(window, name, args):
    if name == 'reducedTransparency':
        # Reported by whichever page is visible (home.js / monitor.js), at load, when it is
        # shown again and when the switch changes, so the native bars follow without a tab switch.
        if len(args) != 1 or type(args[0]) is not bool:
            raise ValueError('透明度参数无效')
        window.set_system_reduced_transparency(args[0])
        return
    if name == 'setDeveloperMode':
        if len(args) != 1 or type(args[0]) is not bool:
            raise ValueError('开发者模式参数无效')
        window.set_developer_mode(args[0])
    elif name == 'setTheme':
        if len(args) != 1 or args[0] not in ('auto', 'light', 'dark'):
            raise ValueError('主题模式无效')
        window.set_theme(args[0])
    elif name == 'setThemeAccent':
        if len(args) != 1 or not isinstance(args[0], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', args[0]):
            raise ValueError('主题色无效')
        window.set_theme_accent(args[0])
    elif name == 'setLanguage':
        if len(args) != 1 or args[0] not in i18n.PREFERENCES:
            raise ValueError('界面语言无效')
        window.set_language(args[0])
    elif name == 'setThemeAppearance':
        if len(args) != 1 or not isinstance(args[0], str) or len(args[0]) > 512:
            raise ValueError('外观设置无效')
        window.set_theme_appearance(json.loads(args[0]))
    else:
        raise ValueError('应用设置无效')


class Bridge(QObject):
    def __init__(self, window, slot):
        super().__init__(window)
        self.window, self.slot = window, slot

    @Slot(str, str)
    def call(self, name, payload):
        view = self.window.views.get(self.slot)
        if view is None or view.bridge is not self:
            return
        if self.slot == self.window.removing_slot and name != 'delivered':
            return
        try:
            limit = csv_export.MAX_BRIDGE_PAYLOAD if name == 'exportCsv' else 2_000_000
            if len(payload) > limit:
                raise ValueError('操作数据过大')
            args = json.loads(payload)
            if not isinstance(args, list):
                raise ValueError('参数格式错误')
            if name in ('exportConfig', 'importConfig', 'exportCsv'):
                self.window.file_action(self.slot, name, args)
            elif name == 'home':
                self.window.views[self.slot].page().runJavaScript("showTab('motor')")
                self.window.runtime.call(self.slot, 'leaveDetail', [])
                self.window.show_home()
            elif name == 'dashboard':
                self.window.home_snapshot(self.slot, args)
                self.window.runtime.call(self.slot, name, args)
            elif name == 'setChartFullscreen':
                if len(args) != 1 or type(args[0]) is not bool:
                    raise ValueError('全屏状态无效')
                self.window.set_chart_fullscreen(self.slot, args[0])
            elif name in APP_SETTINGS:
                apply_app_setting(self.window, name, args)
            elif name == 'hostWifiScan':
                if args:
                    raise ValueError('Wi-Fi 扫描参数无效')
                self.window.runtime.call(self.slot, name, args)
            elif name in ('setMonitorVisible', 'connectionMode', 'networkState', 'wifiConfigure', 'connectLan', 'showDetail', 'leaveDetail', 'scan', 'connect', 'disconnect', 'setPolling', 'send', 'manual', 'delivered', 'reconnect', 'deviceSettings', 'blePair', 'uartSend', 'uartCancel', 'motorControl'):
                self.window.runtime.call(self.slot, name, args)
        except Exception as e:
            self.window.deliver(self.slot, 'error', json.dumps(dict(message=str(e))))


class HomeBridge(QObject):
    """Native side of the shared home.html (Android's HomeAndroid interface)."""
    METHODS = ('addChannel', 'connectAll', 'openChannel', 'openMotor', 'editMotor', 'deleteMotor',
               'checkAppUpdate', 'installLocalApk') + APP_SETTINGS

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    @Slot(str, str)
    def call(self, name, payload):
        window = self.window
        if window.closing or window.home_view is None or window.home_view.bridge is not self:
            return
        try:
            if len(payload) > 4096:
                raise ValueError('操作数据过大')
            args = json.loads(payload)
            if not isinstance(args, list) or name not in self.METHODS:
                raise ValueError('首页操作无效')
            if name in APP_SETTINGS:
                try:
                    apply_app_setting(window, name, args)
                finally:
                    # Show the saved values again if a change failed or was cancelled.
                    window.home_settings()
            elif name == 'addChannel':
                window.add_and_select_channel()
            elif name == 'connectAll':
                window.connect_all_channels()
            elif name == 'checkAppUpdate':
                window.app_updater.check()
            elif name == 'installLocalApk':
                window.app_updater.install_local()
            elif name == 'openChannel':
                if len(args) != 1 or type(args[0]) is not int or args[0] not in window.views:
                    raise ValueError('设备不存在')
                window.open_channel(args[0])
            else:
                if (len(args) != 2 or type(args[0]) is not int or not isinstance(args[1], str)
                        or args[1] not in [m.get('key') for m in window.home_rows.get(args[0], ([], 0))[0]]):
                    raise ValueError('电机不在当前列表，请刷新后重试')
                window.home_motor_action(name, args[0], args[1])
        except Exception as e:
            show_status(window, str(e), 8000)


def show_status(window, message, timeout=0):
    """Status bar text in the interface language; remembered so a language switch can redo it."""
    message = str(message)
    shown = tr(message)
    window.status_source = (message, time.monotonic() + timeout/1000 if timeout else None, shown)
    window.statusBar().showMessage(shown, timeout)


def replay_status(window):
    """Show the status text again in the new language, if it is still showing.

    Only while the bar still holds what show_status() put there: a message that
    has timed out, was cleared or was replaced (an export that finished, an
    update check that ended) is not brought back.
    """
    source, window.status_source = getattr(window, 'status_source', None), None
    if source is None or window.statusBar().currentMessage() != source[2]:
        return
    message, until, _ = source
    remaining = 0 if until is None else round((until - time.monotonic())*1000)
    if until is None or remaining > 1:
        show_status(window, message, remaining)


_qt_translator = None
_qt_translator_installed = False


def apply_qt_language(language):
    """Qt's own text (OK/Cancel, the file dialog) in the interface language.

    Chinese installs the qtbase catalogue that ships with Qt; English uninstalls
    it so Qt falls back to its built-in English. One translator is loaded once and
    reused, so switching back and forth keeps a single catalogue in memory. A
    missing catalogue leaves Qt in English.
    """
    global _qt_translator, _qt_translator_installed
    app = QApplication.instance()
    if app is None:
        return False
    if language != 'zh':
        if _qt_translator_installed:
            app.removeTranslator(_qt_translator)
            _qt_translator_installed = False
        return True
    if _qt_translator is None:
        translator = QTranslator(app)
        folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if not translator.load('qtbase_zh_CN', folder):
            translator.deleteLater()
            return False
        _qt_translator = translator
    if not _qt_translator_installed:
        app.installTranslator(_qt_translator)
        _qt_translator_installed = True
    return True


def set_tab_label(window, view, source):
    """Tab text in the interface language; the Chinese source stays on the view."""
    view.tab_source = source
    window.tabs.setTabText(window.tabs.indexOf(view), tr(source))


def script(name, source, point):
    item = QWebEngineScript()
    item.setName(name)
    item.setInjectionPoint(point)
    item.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    item.setSourceCode(source)
    return item


def dropped_firmware(mime):
    """Return the one local .bin path being dragged, else None."""
    if mime is None or not mime.hasUrls():
        return None
    urls = mime.urls()
    if len(urls) != 1 or not urls[0].isLocalFile():
        return None
    # Native separators: QUrl yields forward slashes on Windows.
    path = Path(urls[0].toLocalFile())
    return str(path) if path.suffix.lower() == '.bin' and path.is_file() else None


class Window(QMainWindow):
    csv_finished = Signal(int, object, str, str)
    # Uncaught exception anywhere in the app (thread-safe: emitted from any thread).
    fault = Signal()
    def __init__(self, folder, smoke=False, diagnostic_log=None, system_language='zh'):
        super().__init__()
        # Interface language: saved choice (auto / zh / en); auto follows the
        # system language that main() detected (tests and the smoke run keep Chinese).
        try:
            saved_language = (folder/'language.txt').read_text(encoding='ascii').strip()
        except (OSError, UnicodeError):
            saved_language = 'auto'
        self.language_preference = i18n.normalize_preference(saved_language)
        self.system_language = 'en' if system_language == 'en' else 'zh'
        i18n.set_language(i18n.resolve(self.language_preference, self.system_language))
        apply_qt_language(i18n.language())
        self.i18n_items = []
        self.setWindowTitle(f'CAN Scope Desktop v2 · {__version__}')
        self.resize(1320, 920)
        self.setMinimumSize(900, 650)
        self.csv_worker = csv_export.ExportWorker()
        self.csv_finished.connect(self.csv_completed)
        self.closing = False
        self.smoke = smoke
        self.js_errors = []
        self.ready = set()
        self.channel_states = {}
        # Selected connection mode per channel, also known while disconnected.
        self.channel_modes = {}
        self.ota_requests = {}
        self.ota_sequence = 0
        # Developer mode (motor control) is never persisted: every launch
        # starts with it off and enabling it always needs the native warning.
        self.developer_mode = False
        self.chart_window_state = None
        self.chart_window_slot = None
        self.chart_restore_generation = 0
        self.chart_restore_pending = None
        self.views = {}
        # Cross-device home tab (shared android home.html), always first.
        self.home_view = None
        self.home_ready = False
        self.home_rows = {}
        self.home_dirty = False
        # Current 「连接」 round from the home tab: slot -> 'pending' / 'connecting' / result text.
        self.home_reconnect = {}
        self.home_reconnect_notice = ''
        self.home_reconnect_refine = set()
        self.removing_slot = None
        self.profiles = []
        self.folder = folder
        self.runtime = Runtime(folder)
        self.runtime.diagnostic_log = diagnostic_log
        self.runtime.message.connect(self.deliver)
        self.runtime.removed.connect(self.channel_removed)
        self.log_path = None
        self.fault_shown = -FAULT_NOTICE_SECONDS
        self.fault.connect(self.background_fault)
        self.runtime.fault.connect(self.background_fault)
        self.tabs = QTabWidget()
        # Lets the style sheet paint the strip beside the tabs (glass gradient, apply_ios_theme).
        self.tabs.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.tabs.currentChanged.connect(self.channel_changed)
        self.setCentralWidget(self.tabs)
        toolbar = QToolBar()
        self.i18n_text(toolbar.setWindowTitle, '设备')
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        self.add_channel_action = toolbar.addAction('', self.add_and_select_channel)
        self.i18n_text(self.add_channel_action.setText, '＋ 添加设备')
        self.reconnect_action = toolbar.addAction('', lambda: self.runtime.call(self.current_slot(), 'reconnect', []))
        self.i18n_text(self.reconnect_action.setText, '重连当前设备')
        self.delete_channel_action = toolbar.addAction('', self.delete_current_channel)
        self.i18n_text(self.delete_channel_action.setText, '删除当前设备')
        self.i18n_text(self.delete_channel_action.setToolTip, '断开并移除当前设备，保留本地配置')
        toolbar.widgetForAction(self.add_channel_action).setObjectName('primaryAction')
        toolbar.widgetForAction(self.delete_channel_action).setObjectName('dangerAction')
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(space)
        smaller = toolbar.addAction('', lambda: self.adjust_zoom(-1))
        self.i18n_text(smaller.setText, '缩小')
        smaller.setShortcuts([QKeySequence('Ctrl+-')])
        self.i18n_text(smaller.setToolTip, '缩小当前设备显示（Ctrl+-）')
        self.zoom_action = toolbar.addAction('100%', lambda: self.set_active_zoom(1.0))
        self.zoom_action.setShortcuts([QKeySequence('Ctrl+0')])
        self.i18n_text(self.zoom_action.setToolTip, '恢复当前设备 100% 显示（Ctrl+0）')
        larger = toolbar.addAction('', lambda: self.adjust_zoom(1))
        self.i18n_text(larger.setText, '放大')
        larger.setShortcuts([QKeySequence('Ctrl++'), QKeySequence('Ctrl+=')])
        self.i18n_text(larger.setToolTip, '放大当前设备显示（Ctrl++ 或 Ctrl+=）')
        menu_button = QToolButton(toolbar)
        self.i18n_text(menu_button.setText, '更多')
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(menu_button)
        from .firmware_release_ui import FirmwareFetcher
        self.firmware_fetcher = FirmwareFetcher(self)
        self.i18n_text(menu.addAction('', self.update_firmware_online).setText, 'Wi-Fi 联网升级固件（自动下载）…')
        self.i18n_text(menu.addAction('', self.update_firmware).setText, 'Wi-Fi 固件升级（本地文件）…')
        self.i18n_text(menu.addAction('', self.flash_usb).setText, 'USB 有线烧录…')
        self.i18n_text(menu.addAction('', self.disconnect_all_channels).setText, '断开所有设备')
        menu.addSeparator()
        from .app_update_ui import AppUpdater
        self.app_updater = AppUpdater(self)
        self.i18n_text(menu.addAction('', self.app_updater.check).setText, '检查软件更新…')
        self.i18n_text(menu.addAction('', self.app_updater.install_local).setText, '从本地安装包升级软件…')
        menu_button.setMenu(menu)
        toolbar.addSeparator()
        toolbar.addWidget(menu_button)
        show_status(self, '就绪')
        # Dropped .bin files are handled natively before the web page sees
        # them, so the page never receives local file contents.
        self.setAcceptDrops(True)
        self._ios_theme_mode = 'auto'
        self._ios_theme_name = None
        self._ios_theme_accent = '#65E6CB'
        try:
            self._ios_appearance = normalize_appearance(json.loads((folder/'appearance.json').read_text(encoding='utf-8')))
        except (OSError, UnicodeError, ValueError):
            self._ios_appearance = normalize_appearance({})
        try:
            saved_accent = (folder/'accent.txt').read_text(encoding='ascii').strip()
            if re.fullmatch(r'#[0-9a-fA-F]{6}', saved_accent):
                self._ios_theme_accent = saved_accent.upper()
        except (OSError, UnicodeError):
            pass
        try:
            saved_mode = (folder/'theme.txt').read_text(encoding='ascii').strip()
        except (OSError, UnicodeError):
            saved_mode = 'auto'
        self.apply_ios_theme(saved_mode)
        app_instance = QApplication.instance()
        hints = app_instance.styleHints() if app_instance is not None else None
        if hints is not None and hasattr(hints, 'colorSchemeChanged'):
            hints.colorSchemeChanged.connect(self._on_system_theme_changed)
        self.create_home()
        self.home_timer = QTimer(self)
        self.home_timer.setInterval(250)
        self.home_timer.timeout.connect(self.flush_home)
        self.home_timer.start()
        for slot in self.saved_slots():
            self.create_channel(slot)

    def saved_slots(self):
        try:
            layout = json.loads((self.folder/'channels.txt').read_text())
        except (OSError, ValueError):
            return [1]
        if type(layout) is int:  # Older releases saved only the channel count.
            return list(range(1, max(1, min(4, layout)) + 1))
        if (isinstance(layout, list) and 1 <= len(layout) <= 4
                and all(type(slot) is int and 1 <= slot <= 4 for slot in layout)
                and len(set(layout)) == len(layout)):
            return layout
        return [1]

    def save_slots(self, slots):
        file = QSaveFile(str(self.folder/'channels.txt'))
        data = json.dumps(slots).encode('ascii')
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(data) != len(data) or not file.commit():
            raise OSError(file.errorString())

    def current_slot(self):
        view = self.tabs.currentWidget()
        return view.bridge.slot if view is not None and view is not self.home_view else None

    def home_active(self):
        return self.home_view is not None and self.tabs.currentWidget() is self.home_view

    def update_channel_actions(self):
        available = self.removing_slot is None
        device = not self.home_active()
        self.add_channel_action.setEnabled(available and len(self.views) < 4)
        self.delete_channel_action.setEnabled(available and device and len(self.views) > 1)
        self.reconnect_action.setEnabled(device)

    def create_home(self):
        profile = QWebEngineProfile('can-scope-home', self)
        profile.setPersistentStoragePath(str(self.folder/'web-home'))
        profile.setCachePath(str(self.folder/'cache-home'))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        interceptor = LocalOnly(profile)
        profile.setUrlRequestInterceptor(interceptor)
        profile.interceptor = interceptor
        profile.downloadRequested.connect(lambda download: download.cancel())
        self.profiles.append(profile)
        view = QWebEngineView(self)
        page = Page(profile, self, 'home.html')
        view.setPage(page)
        page.setBackgroundColor(QColor(getattr(self, '_ios_theme_bg', None) or IOS_PALETTES[self._ios_theme_name or 'light']['bg']))
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        channel = QWebChannel(page)
        bridge = HomeBridge(self)
        channel.registerObject('desktop', bridge)
        page.setWebChannel(channel)
        view.channel, view.bridge = channel, bridge
        resource = QFile(':/qtwebchannel/qwebchannel.js')
        resource.open(QIODevice.OpenModeFlag.ReadOnly)
        bootstrap = bytes(resource.readAll()).decode()
        bootstrap += '\nwindow.CAN_SCOPE_VERSION=' + json.dumps(__version__) + ';\n'
        bootstrap += '''
        const homeQueue=[];let homeNative=null;
        const homeSend=(name,args)=>{if(homeNative)homeNative.call(name,JSON.stringify(args));else if(homeQueue.length<64)homeQueue.push([name,args]);};
        window.HomeAndroid=Object.freeze(Object.fromEntries(METHODS.map(name=>[name,(...args)=>homeSend(name,args)])));
        new QWebChannel(qt.webChannelTransport, channel=>{homeNative=channel.objects.desktop;for(const [name,args] of homeQueue)homeNative.call(name,JSON.stringify(args));homeQueue.length=0;});
        '''.replace('METHODS', json.dumps(list(HomeBridge.METHODS)))
        page.scripts().insert(script('native', bootstrap, QWebEngineScript.InjectionPoint.DocumentCreation))
        self.language_script(page)
        page.scripts().insert(script('desktopHome', (SOURCE/'desktop_home.js').read_text('utf8'), QWebEngineScript.InjectionPoint.DocumentReady))
        self.home_view = view
        self.watch_drops(view)
        self.tabs.insertTab(0, view, '')
        set_tab_label(self, view, '首页')
        view.loadStarted.connect(lambda: setattr(self, 'home_ready', False))
        view.loadFinished.connect(self.home_loaded)
        view.setUrl(QUrl.fromLocalFile(str(ASSETS/'home.html')))

    def home_loaded(self, ok):
        if self.home_view is None:
            return
        self.watch_drops(self.home_view)
        self.home_ready = ok
        if ok:
            self.home_settings()
            self.publish_reconnect()
            self.home_dirty = True
            self.flush_home()

    def home_settings(self):
        """Push every app-wide setting into the home page (its own 应用设置 shows them)."""
        if self.home_ready and self.home_view is not None:
            self.home_theme()
            payload = json.dumps(self.language_payload())
            self.home_view.page().runJavaScript(
                f'window.applyAppLanguage&&applyAppLanguage({payload}.pref,{payload}.system);'
                f'window.homeDeveloperMode&&homeDeveloperMode({json.dumps(self.developer_mode)})')

    def home_theme(self):
        if self.home_ready and self.home_view is not None:
            self.home_view.page().runJavaScript(
                f'applyAppTheme({json.dumps(self._ios_theme_mode)},{{force:true,persist:false}});'
                f'applyAppAccent({json.dumps(self._ios_theme_accent)},{{persist:false}});'
                f'applyAppAppearance({json.dumps(self._ios_appearance)});')

    def home_snapshot(self, slot, args):
        if len(args) != 1 or not isinstance(args[0], str):
            raise ValueError('电机列表无效')
        rows = json.loads(args[0])
        if not isinstance(rows, list) or len(rows) > 32 or any(not isinstance(m, dict) or not isinstance(m.get('key'), str) for m in rows):
            raise ValueError('电机列表无效')
        self.home_rows[slot] = (rows, time.monotonic())
        self.home_dirty = True

    def home_channels(self):
        now = time.monotonic()
        labels = {'ready': '已连接', 'connecting': '连接中', 'scanning': '扫描中'}
        modes = {'usb': 'USB', 'ble': '蓝牙', 'wifi': 'Wi-Fi'}
        channels = []
        for slot in sorted(self.views):
            state = self.channel_states.get(slot, {})
            value = state.get('value', 'idle')
            rows, received = self.home_rows.get(slot, ([], now))
            mode = modes.get(state.get('transport') or self.channel_modes.get(slot), '')
            label = labels.get(value, '未连接')
            channels.append(dict(slot=slot, name=state.get('name') or 'ESP32-CAN', connected=value == 'ready',
                                 connecting=value == 'connecting', label=(mode+' · ' if mode else '')+label,
                                 connectionMessage=state.get('message', ''), motors=rows,
                                 age=max(0, round((now-received)*1000))))
        return channels

    def flush_home(self):
        if self.closing or not self.home_ready or not self.home_active():
            return
        now = time.monotonic()
        if now - getattr(self, 'home_polled', 0) >= 1:
            # Device pages are hidden while home is shown and Chromium may
            # throttle their own 1 s publish timer; ask from the native side.
            self.home_polled = now
            for slot in self.ready:
                self.views[slot].page().runJavaScript('window.publishDashboard&&publishDashboard()')
        if not self.home_dirty:
            return
        self.home_dirty = False
        self.home_view.page().runJavaScript(f'window.updateHome({json.dumps(self.home_channels(), ensure_ascii=False)})')

    def show_home(self):
        if self.home_view is not None:
            self.tabs.setCurrentWidget(self.home_view)

    def open_channel(self, slot, source="showTab('motor');window.scrollTo(0,0)"):
        view = self.views.get(slot)
        if view is None:
            return
        self.tabs.setCurrentWidget(view)
        view.page().runJavaScript(source)

    def home_motor_action(self, name, slot, key):
        quoted = json.dumps(key)
        if name == 'openMotor':
            self.open_channel(slot, f'window.dashboardOpen({quoted})')
        elif name == 'editMotor':
            self.open_channel(slot, f'window.dashboardEdit({quoted})')
        elif name == 'deleteMotor':
            motor = next(m for m in self.home_rows[slot][0] if m.get('key') == key)
            if not self.confirm_action('删除电机？',
                    f'设备 {slot} · {i18n.raw(motor.get("name", ""))}\n电机 ID {motor.get("id", "")} · 反馈 {motor.get("feedbackId", "")}'
                    '\n\n删除此电机的监控配置并停止持续查询。不会发送电机停机或失能指令。', '删除', destructive=True):
                return
            view = self.views.get(slot)
            if view is None or self.removing_slot == slot:
                show_status(self, '设备配置已变化，请重试', 5000)
                return
            view.page().runJavaScript(f'window.dashboardDelete({quoted})',
                                      lambda message: show_status(self, str(message or '删除未完成，请重试'), 5000))

    RECONNECT_TIMEOUT_MS = 45000

    def connect_all_channels(self):
        if self.home_reconnect_busy():
            self.publish_reconnect()
            return
        targets = [slot for slot in sorted(self.views)
                   if self.channel_states.get(slot, {}).get('value') not in ('ready', 'connecting') and slot != self.removing_slot]
        self.home_reconnect = {slot: 'pending' for slot in targets}
        self.home_reconnect_refine.clear()
        self.home_reconnect_notice = '' if targets else '所有设备均已连接或正在连接'
        self.home_reconnect_round = getattr(self, 'home_reconnect_round', 0) + 1
        current = self.home_reconnect_round
        for slot in targets:
            self.runtime.call(slot, 'reconnect', [])
        if targets:
            QTimer.singleShot(self.RECONNECT_TIMEOUT_MS, lambda: self.reconnect_timeout(current))
        self.publish_reconnect()

    def home_reconnect_busy(self):
        return any(value in ('pending', 'connecting') for value in self.home_reconnect.values())

    def reconnect_timeout(self, current):
        if self.closing or current != getattr(self, 'home_reconnect_round', 0) or not self.home_reconnect_busy():
            return
        for slot, value in self.home_reconnect.items():
            if value in ('pending', 'connecting'):
                self.home_reconnect[slot] = '连接超时'
        self.publish_reconnect()

    def home_reconnect_event(self, slot, kind, value):
        """Track the home 「连接」 round from the channel's own state / error events."""
        progress = self.home_reconnect.get(slot)
        if progress in ('pending', 'connecting'):
            if kind == 'error':
                self.home_reconnect[slot] = '连接失败：' + str(value.get('message', ''))
            elif value.get('value') == 'ready':
                self.home_reconnect[slot] = '已连接'
            elif value.get('value') == 'connecting':
                self.home_reconnect[slot] = 'connecting'
            elif progress == 'connecting' and value.get('value') == 'idle':
                self.home_reconnect[slot] = '连接失败：' + str(value.get('message', '') or '连接已断开')
                # The engine reports idle before the error that explains it.
                self.home_reconnect_refine.add(slot)
            else:
                return
        elif kind == 'error' and slot in self.home_reconnect_refine:
            self.home_reconnect_refine.discard(slot)
            self.home_reconnect[slot] = '连接失败：' + str(value.get('message', ''))
        elif self.home_reconnect_busy():
            # Other devices are still connecting: keep their progress, busy
            # state and timeout; only note a finished device that dropped.
            if kind == 'state' and progress == '已连接' and value.get('value') != 'ready':
                self.home_reconnect[slot] = '连接后又断开'
            else:
                return
        elif kind == 'state' and (self.home_reconnect or self.home_reconnect_notice):
            # A later connect / drop makes the finished round's summary stale.
            self.home_reconnect = {}
            self.home_reconnect_refine.clear()
            self.home_reconnect_notice = ''
        else:
            return
        self.publish_reconnect()

    def publish_reconnect(self):
        busy = self.home_reconnect_busy()
        if busy:
            waiting = [str(slot) for slot, value in self.home_reconnect.items() if value in ('pending', 'connecting')]
            message = '正在连接设备 '+'、'.join(waiting)+' 上次成功连接的分析仪…'
        elif self.home_reconnect:
            message = '；'.join(f'设备 {slot} {value}' for slot, value in sorted(self.home_reconnect.items()))
        else:
            message = self.home_reconnect_notice
        if self.home_ready and not self.closing:
            self.home_view.page().runJavaScript(f'window.reconnectStatus({json.dumps(dict(busy=busy, message=message), ensure_ascii=False)})')

    def set_chart_fullscreen(self, slot, enabled):
        if enabled:
            if slot != self.current_slot():
                return
            if self.chart_window_state is None or (self.chart_window_slot is None and
                    self.chart_restore_pending is None and not self.isFullScreen()):
                self.chart_window_state = self.windowState()
            self.chart_restore_generation += 1
            self.chart_restore_pending = None
            self.chart_window_slot = slot
            self.showFullScreen()
            # A tab switch can restore and enter in the same event turn.
            # Reconcile after Qt processes the preceding window-state change.
            QTimer.singleShot(0, lambda: self.showFullScreen()
                              if self.chart_window_slot == slot and self.current_slot() == slot else None)
        elif self.chart_window_slot == slot and self.chart_window_state is not None:
            # Preserve this baseline across Qt's asynchronous restore. A new
            # tab can enter while windowState still reports the old fullscreen.
            state = self.chart_window_state
            self.chart_window_slot = None
            self.chart_restore_generation += 1
            generation = self.chart_restore_generation
            self.chart_restore_pending = generation
            self.setWindowState(state)
            self.show()
            # XWayland may acknowledge leaving fullscreen by clearing the
            # simultaneous maximize request. Preserve the baseline while this
            # restore is pending, including a quick handoff to another chart.
            def finish_restore():
                if (isValid(self) and self.isVisible() and
                        self.chart_restore_generation == generation and
                        self.chart_window_slot is None):
                    if (state & Qt.WindowState.WindowMaximized and
                            not self.isFullScreen() and not self.isMaximized()):
                        self.showMaximized()
                    self.chart_restore_pending = None
            QTimer.singleShot(100, finish_restore)

    def _is_dark_theme(self):
        app = QApplication.instance()
        hints = app.styleHints() if app is not None else None
        scheme = hints.colorScheme() if hints is not None and hasattr(hints, 'colorScheme') else None
        dark_enum = getattr(getattr(Qt, 'ColorScheme', None), 'Dark', None)
        if scheme is not None and dark_enum is not None:
            return scheme == dark_enum
        return self.palette().window().color().lightness() < 128

    def _on_system_theme_changed(self, *_):
        if isValid(self) and getattr(self, '_ios_theme_mode', 'auto') == 'auto':
            self.apply_ios_theme()

    def apply_ios_theme(self, mode=None):
        if mode is not None:
            self._ios_theme_mode = mode if mode in ('auto', 'light', 'dark') else 'auto'
        resolved_mode = getattr(self, '_ios_theme_mode', 'auto')
        name = resolved_mode if resolved_mode in ('light', 'dark') else ('dark' if self._is_dark_theme() else 'light')
        # Re-style when either the palette or the accent changes; the accent picker calls this too.
        appearance = getattr(self, '_ios_appearance', None) or normalize_appearance({})
        key = (name, getattr(self, '_ios_theme_accent', None), appearance['darkSurface'], appearance['glass'], appearance['contrast'],
               getattr(self, '_system_reduced_transparency', False))
        if key == getattr(self, '_ios_theme_key', None):
            return resolved_mode
        self._ios_theme_key = key
        self._ios_theme_name = name
        t = IOS_PALETTES[name]
        t = dict(t)
        raw_accent = getattr(self, '_ios_theme_accent', t['accent'])
        if name == 'dark':
            dark_surface_palette(t, appearance['darkSurface'], raw_accent)
        rgb = tuple(int(raw_accent[i:i+2], 16) for i in (1, 3, 5))
        # Toolbar labels and the selected tab are text, so use the readable ink variant.
        t['accent'] = accent_ink(raw_accent, t['bar'])
        t['accent_deep'] = _hex([v * 0.88 for v in rgb])
        t['tint'] = f'rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.14)'
        # Glass: the toolbar and the tab strip continue the accent wash at the top of the
        # page instead of flat bars; the tabs become translucent chips on it.
        # The system 降低透明度 switch (reported by the home page) turns glass off here too,
        # without changing the saved choice.
        shown = dict(appearance, glass='off') if getattr(self, '_system_reduced_transparency', False) else appearance
        glass_rules = glass_chrome_rules(t, shown, raw_accent)
        self.setStyleSheet(f"""
            QWidget {{ font-family: "SF Pro Text", "PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif; }}
            QMainWindow, QTabWidget, QTabWidget::pane {{ background: {t['bg']}; color: {t['ink']}; border: 0; }}
            QToolBar, QStatusBar {{ background: {t['bar']}; color: {t['muted']}; border: 0; padding: 5px 8px; }}
            QToolBar {{ spacing: 6px; border-bottom: 1px solid {t['separator']}; }}
            QToolBar::separator {{ background: {t['separator']}; width: 1px; margin: 6px 4px; }}
            QStatusBar {{ border-top: 1px solid {t['separator']}; font-size: 12px; }}
            QStatusBar QLabel {{ color: {t['muted']}; background: transparent; }}
            QToolButton {{ color: {t['ink']}; background: transparent; border: 0; border-radius: 9px; padding: 6px 12px; font-weight: 500; }}
            QToolButton:hover, QToolButton:pressed {{ background: {t['tint']}; color: {t['accent']}; }}
            QToolButton:disabled {{ color: {t['disabled']}; }}
            QToolButton#primaryAction {{ background: {raw_accent}; color: {accent_on(raw_accent)}; font-weight: 600; }}
            QToolButton#primaryAction:hover, QToolButton#primaryAction:pressed {{ background: {t['accent_deep']}; color: {accent_on(raw_accent)}; }}
            QToolButton#primaryAction:disabled {{ background: {t['track']}; color: {t['disabled']}; }}
            QToolButton#dangerAction {{ color: {t['danger']}; }}
            QToolButton#dangerAction:hover, QToolButton#dangerAction:pressed {{ background: {t['danger_tint']}; color: {t['danger']}; }}
            QToolButton#dangerAction:disabled {{ color: {t['disabled']}; }}
            QToolButton:focus, QTabBar::tab:focus {{ border: 1px solid {t['accent']}; }}
            QTabWidget::tab-bar {{ left: 10px; }}
            QTabBar {{ background: {t['bg']}; }}
            QTabBar::tab {{ background: {t['track']}; color: {t['muted']}; border-radius: 9px; padding: 7px 18px; margin: 6px 4px 4px 0; font-weight: 500; }}
            QTabBar::tab:selected {{ background: {t['surface']}; color: {t['accent']}; font-weight: 600; border: 1px solid {t['separator']}; }}
            QMenu {{ background: {t['surface']}; color: {t['ink']}; border: 1px solid {t['separator']}; border-radius: 10px; padding: 5px; }}
            QMenu::item {{ padding: 7px 18px; border-radius: 7px; }}
            QMenu::item:selected {{ background: {t['tint']}; color: {t['accent']}; }}
            QMessageBox {{ background: {t['surface'] if name == 'dark' else '#FFFFFF'}; }}
            QMessageBox QLabel {{ color: {t['ink']}; font-size: 13px; }}
            QMessageBox QPushButton {{ min-width: 72px; padding: 7px 16px; border-radius: 9px; border: 0; background: {t['track']}; color: {t['ink']}; font-weight: 500; }}
            QMessageBox QPushButton:hover {{ background: {t['tint']}; color: {t['accent']}; }}
            QMessageBox QPushButton:focus {{ border: 1px solid {t['accent']}; }}
            QMessageBox QPushButton#dangerButton {{ background: {t['danger_tint']}; color: {t['danger']}; font-weight: 600; }}
        """ + glass_rules)
        bg_color = QColor(t['bg'])
        self._ios_theme_bg = t['bg']
        for view in (*getattr(self, 'views', {}).values(), getattr(self, 'home_view', None)):
            if view is not None and isValid(view):
                view.page().setBackgroundColor(bg_color)
        return resolved_mode

    def changeEvent(self, event):
        super().changeEvent(event)
        theme_events = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)
        theme_change = getattr(QEvent.Type, 'ThemeChange', None)
        if theme_change is not None:
            theme_events = theme_events + (theme_change,)
        if event.type() in theme_events and getattr(self, '_ios_theme_mode', 'auto') == 'auto' and hasattr(self, '_ios_theme_name'):
            self.apply_ios_theme()
        slot = getattr(self, 'chart_window_slot', None)
        if event.type() == QEvent.Type.WindowStateChange and slot is not None and not self.isFullScreen():
            QTimer.singleShot(0, lambda: self.showFullScreen()
                              if self.chart_window_slot == slot and self.current_slot() == slot else None)

    def channel_changed(self, index):
        active = self.current_slot()
        previous = self.chart_window_slot
        if previous is not None and previous != active:
            self.set_chart_fullscreen(previous, False)
            # The native tab change owns this transition. A hidden page's
            # later visibility callback cannot close another tab's fullscreen.
            self.views[previous].page().runJavaScript('closeDetailChartFullscreen(false)')
        home = self.home_active()
        for slot, view in self.views.items():
            if home:
                # Like Android's showHome: no channel keeps a detail stream.
                view.page().runJavaScript('window.closeMotorDetail&&closeMotorDetail(false)')
                self.runtime.call(slot, 'leaveDetail', [])
            self.runtime.call(slot, 'setHomeVisible', [home])
            self.runtime.call(slot, 'setChannelVisible', [slot == active])
        if home:
            self.home_dirty = True
            self.flush_home()
        if hasattr(self, 'reconnect_action'):
            self.update_channel_actions()
        self.refresh_connection_status()
        self.refresh_zoom()

    def active_view(self):
        return self.home_view if self.home_active() else self.views.get(self.current_slot())

    def refresh_zoom(self):
        view = self.active_view()
        if view is not None:
            self.zoom_action.setText(f'{round(view.zoomFactor()*100)}%')

    def set_active_zoom(self, factor):
        view = self.active_view()
        if view is not None:
            view.setZoomFactor(max(.75, min(2.0, factor)))
            self.refresh_zoom()

    def adjust_zoom(self, direction):
        view = self.active_view()
        if view is None:
            return
        current = view.zoomFactor()
        steps = (.75, .9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
        choices = [step for step in steps if step > current+.001] if direction > 0 else [step for step in reversed(steps) if step < current-.001]
        if choices:
            self.set_active_zoom(choices[0])

    def i18n_text(self, setter, source):
        """Set a native label now and again whenever the language changes."""
        self.i18n_items.append((setter, source))
        setter(tr(source))

    def language_payload(self):
        return {'pref': self.language_preference, 'system': self.system_language}

    def language_script(self, page):
        """(Re)install the page's language before its own scripts run."""
        scripts = page.scripts()
        for old in scripts.find('language'):
            scripts.remove(old)
        scripts.insert(script('language', 'window.CAN_SCOPE_LANGUAGE=' + json.dumps(self.language_payload()) + ';',
                              QWebEngineScript.InjectionPoint.DocumentCreation))

    def set_language(self, preference):
        preference = i18n.normalize_preference(preference)
        file = QSaveFile(str(self.folder/'language.txt'))
        encoded = preference.encode('ascii')
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(encoded) != len(encoded) or not file.commit():
            for slot in self.ready:
                self.deliver(slot, 'language', json.dumps(self.language_payload()))
            raise OSError('无法保存界面语言设置')
        self.language_preference = preference
        i18n.set_language(i18n.resolve(preference, self.system_language))
        apply_qt_language(i18n.language())
        self.retranslate()

    def retranslate(self):
        for setter, source in self.i18n_items:
            setter(tr(source))
        if self.home_view is not None:
            set_tab_label(self, self.home_view, '首页')
        for view in self.views.values():
            set_tab_label(self, view, getattr(view, 'tab_source', ''))
        replay_status(self)
        payload = json.dumps(self.language_payload())
        if self.home_view is not None:
            self.language_script(self.home_view.page())
            if self.home_ready:
                self.home_view.page().runJavaScript(f'window.applyAppLanguage&&applyAppLanguage({payload}.pref,{payload}.system)')
        for view in self.views.values():
            self.language_script(view.page())
        for slot in self.ready:
            self.deliver(slot, 'language', payload)

    def refresh_connection_status(self):
        slot = self.current_slot()
        state = self.channel_states.get(slot)
        if state:
            mode = {'usb':'USB直连', 'ble':'蓝牙', 'wifi':'Wi-Fi'}.get(state.get('transport'), '')
            show_status(self, f'设备 {slot} · {mode} · '+state.get('message', ''))
        elif self.home_active():
            connected = sum(1 for slot in self.views if self.channel_states.get(slot, {}).get('value') == 'ready')
            show_status(self, f'首页 · {connected} / {len(self.views)} 设备已连接')
        else:
            show_status(self, '就绪')

    def disconnect_all_channels(self):
        self.runtime.disconnect_all()

    def confirm_action(self, title, text, accept_label, destructive=False):
        """Ask with labels in the UI language; Qt's standard Yes/No ignore it."""
        box = QMessageBox(QMessageBox.Icon.Warning if destructive else QMessageBox.Icon.Question, tr(title), tr(text), parent=self)
        accept = box.addButton(tr(accept_label), QMessageBox.ButtonRole.DestructiveRole if destructive else QMessageBox.ButtonRole.AcceptRole)
        if destructive:
            accept.setObjectName('dangerButton')
            accept.style().unpolish(accept)  # re-apply the stylesheet now that the id selector matches
            accept.style().polish(accept)
        cancel = box.addButton(tr('取消'), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is accept

    DEVELOPER_WARNING = (
        '开发者模式允许通过无线 CAN 分析仪向电机发送使能、位置 / 速度 / 力矩 / 电流给定等控制指令，电机可能突然转动。\n\n'
        '· 请先固定好电机和负载，远离人员，并确保可以随时切断电机电源。\n'
        '· 错误的型号、ID、量程或给定值可能损坏电机、驱动器或机械结构。\n'
        '· 断开连接、关闭程序或界面无响应时，上位机会发送停止 / 失能指令；'
        '设备端看门狗在 300 ms 未收到心跳时也会自动发送停止帧（需支持该功能的固件）。'
        '无线链路和 CAN 总线故障仍可能导致停止指令延迟或无法送达，不能替代急停开关。\n'
        '· 大疆电机按 4 个一组发送，同组其他电机的给定会被置零。\n\n'
        '确认已了解以上风险并自行承担责任后再开启。程序每次启动时开发者模式都会自动关闭。')

    def set_developer_mode(self, enabled):
        if enabled and not self.developer_mode:
            enabled = self.confirm_action('开启开发者模式', self.DEVELOPER_WARNING, '我已了解风险，开启', destructive=True)
        self.developer_mode = enabled
        if self.home_ready and self.home_view is not None:
            self.home_view.page().runJavaScript(f'window.homeDeveloperMode&&homeDeveloperMode({json.dumps(enabled)})')
        for slot in self.views:
            self.runtime.call(slot, 'developerMode', [enabled])
        for slot in self.ready:
            self.deliver(slot, 'developerMode', json.dumps({'enabled': enabled}))
        show_status(self, '开发者模式已开启：可在电机详情页「开发者模式」标签控制电机' if enabled else '开发者模式已关闭', 8000)

    def delete_current_channel(self):
        slot = self.current_slot()
        if slot is None or len(self.views) <= 1 or self.removing_slot is not None:
            return
        if slot in self.ota_requests:
            show_status(self, '请等待固件升级完成后再删除设备')
            return
        if self.confirm_action('删除当前设备',
                f'断开连接并删除设备 {slot}？本地配置将保留，再次添加该编号时可恢复。', '删除', destructive=True):
            if slot not in self.views or slot in self.ota_requests or self.removing_slot is not None:
                return
            self.removing_slot = slot
            self.update_channel_actions()
            self.views[slot].setEnabled(False)
            self.runtime.remove(slot)

    @Slot(int, str, bool)
    def channel_removed(self, slot, error, retired):
        if slot != self.removing_slot:
            return
        self.removing_slot = None
        if retired:
            self.ota_requests.pop(slot, None)
        view = self.views[slot]
        if not error:
            try:
                self.save_slots([other for other in self.views if other != slot])
            except OSError as exc:
                # The persisted layout still includes this slot. Restore its
                # disconnected runtime so all visible channels remain usable.
                self.runtime.add(slot)
                self.channel_states.pop(slot, None)
                self.channel_modes.pop(slot, None)
                set_tab_label(self, view, f'设备 {slot}')
                self.refresh_connection_status()
                view.reload()
                error = f'设备已断开，无法保存设备列表：{exc}'
        if error:
            view.setEnabled(True)
            self.update_channel_actions()
            QMessageBox.warning(self, tr('删除当前设备'), tr(error))
            return
        if self.chart_window_slot == slot:
            self.set_chart_fullscreen(slot, False)
        page = view.page()
        profile = page.profile()
        del self.views[slot]
        self.home_rows.pop(slot, None)
        if self.home_reconnect.pop(slot, None) is not None:
            self.publish_reconnect()
        self.home_dirty = True
        self.ready.discard(slot)
        self.channel_states.pop(slot, None)
        self.channel_modes.pop(slot, None)
        self.tabs.removeTab(self.tabs.indexOf(view))
        page.setWebChannel(None)
        view.stop()
        delete(page)
        delete(view.bridge)
        delete(view)
        self.profiles.remove(profile)
        delete(profile)
        self.update_channel_actions()

    def add_and_select_channel(self):
        slot = self.add_channel()
        if slot is not None:
            self.tabs.setCurrentWidget(self.views[slot])

    def add_channel(self):
        if len(self.views) >= 4 or self.removing_slot is not None:
            return None
        slot = next(n for n in range(1, 5) if n not in self.views)
        try:
            self.save_slots([*self.views, slot])
        except OSError as exc:
            QMessageBox.warning(self, tr('添加设备'), tr(f'无法保存设备列表：{exc}'))
            return None
        self.create_channel(slot)
        return slot

    def create_channel(self, slot):
        self.runtime.add(slot)
        profile = QWebEngineProfile(f'can-scope-{slot}', self)
        profile.setPersistentStoragePath(str(self.folder/f'web-{slot}'))
        profile.setCachePath(str(self.folder/f'cache-{slot}'))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        interceptor = LocalOnly(profile)
        profile.setUrlRequestInterceptor(interceptor)
        profile.interceptor = interceptor
        profile.downloadRequested.connect(lambda download: download.cancel())
        self.profiles.append(profile)
        view = QWebEngineView(self)
        page = Page(profile, self)
        view.setPage(page)
        page.setBackgroundColor(QColor(getattr(self, '_ios_theme_bg', None) or IOS_PALETTES[self._ios_theme_name or 'light']['bg']))
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        channel = QWebChannel(page)
        bridge = Bridge(self, slot)
        channel.registerObject('desktop', bridge)
        page.setWebChannel(channel)
        view.channel, view.bridge = channel, bridge
        resource = QFile(':/qtwebchannel/qwebchannel.js')
        resource.open(QIODevice.OpenModeFlag.ReadOnly)
        bootstrap = bytes(resource.readAll()).decode()
        bootstrap += '\nwindow.CAN_SCOPE_VERSION=' + json.dumps(__version__) + ';\n'
        bootstrap += '''
        const desktopQueue=[];let desktopNative=null;
        window.CanAndroid=new Proxy({}, {get:(_,name)=>(...args)=>{if(desktopNative)desktopNative.call(name,JSON.stringify(args));else if(desktopQueue.length<64)desktopQueue.push([name,args]);}});
        new QWebChannel(qt.webChannelTransport, channel=>{desktopNative=channel.objects.desktop;for(const [name,args] of desktopQueue)desktopNative.call(name,JSON.stringify(args));desktopQueue.length=0;});
        '''
        page.scripts().insert(script('native', bootstrap, QWebEngineScript.InjectionPoint.DocumentCreation))
        self.language_script(page)
        page.scripts().insert(script('desktop', (SOURCE/'desktop.js').read_text('utf8'), QWebEngineScript.InjectionPoint.DocumentReady))
        page.scripts().insert(script('motorControl', (SOURCE/'motor_control.js').read_text('utf8'), QWebEngineScript.InjectionPoint.DocumentReady))
        self.views[slot] = view
        self.watch_drops(view)
        tab_index = sorted(self.views).index(slot) + (self.home_view is not None)
        self.tabs.insertTab(tab_index, view, '')
        set_tab_label(self, view, f'设备 {slot}')
        self.update_channel_actions()
        self.home_dirty = True
        self.runtime.call(slot, 'setHomeVisible', [self.home_active()])
        self.runtime.call(slot, 'setChannelVisible', [slot == self.current_slot()])
        view.loadStarted.connect(lambda: self.ready.discard(slot) if self.views.get(slot) is view else None)
        view.loadFinished.connect(lambda ok: self.loaded(slot, ok) if self.views.get(slot) is view else None)
        view.setUrl(QUrl.fromLocalFile(str(ASSETS/'index.html')))

    def set_theme(self, mode):
        file = QSaveFile(str(self.folder/'theme.txt'))
        encoded = mode.encode('ascii')
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(encoded) != len(encoded) or not file.commit():
            for slot in self.ready:
                self.deliver(slot, 'theme', json.dumps({'mode': self._ios_theme_mode}))
            raise OSError('无法保存主题设置')
        self.apply_ios_theme(mode)
        self.home_theme()
        for slot in self.ready:
            self.deliver(slot, 'theme', json.dumps({'mode': mode}))

    def set_theme_accent(self, accent):
        accent = accent.upper()
        file = QSaveFile(str(self.folder/'accent.txt'))
        encoded = accent.encode('ascii')
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(encoded) != len(encoded) or not file.commit():
            raise OSError('无法保存主题色设置')
        self._ios_theme_accent = accent
        self.apply_ios_theme()
        self.home_theme()
        for slot in self.ready:
            self.deliver(slot, 'themeAccent', json.dumps({'accent': accent}))

    def set_system_reduced_transparency(self, reduced):
        """Glass is off in the native bars while the system reduces transparency; the saved
        choice is kept and comes back when the switch is turned off."""
        if reduced != getattr(self, '_system_reduced_transparency', False):
            self._system_reduced_transparency = reduced
            self.apply_ios_theme()

    def set_theme_appearance(self, value):
        appearance = normalize_appearance(value)
        file = QSaveFile(str(self.folder/'appearance.json'))
        encoded = json.dumps(appearance, sort_keys=True).encode('utf-8')
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(encoded) != len(encoded) or not file.commit():
            raise OSError('无法保存外观设置')
        self._ios_appearance = appearance
        self.apply_ios_theme()
        self.home_theme()
        for slot in self.ready:
            self.deliver(slot, 'themeAppearance', json.dumps(appearance))

    def watch_drops(self, view):
        # Chromium's render widget accepts drops itself, so filter the view and
        # every child widget it has created by now.
        for widget in (view, *view.findChildren(QWidget)):
            widget.installEventFilter(self)

    def loaded(self, slot, ok):
        if slot in self.views:
            self.watch_drops(self.views[slot])
        if ok:
            self.ready.add(slot)
            self.deliver(slot, 'theme', json.dumps({'mode': self._ios_theme_mode}))
            self.deliver(slot, 'themeAccent', json.dumps({'accent': self._ios_theme_accent}))
            self.deliver(slot, 'themeAppearance', json.dumps(self._ios_appearance))
            self.deliver(slot, 'language', json.dumps(self.language_payload()))
            self.runtime.call(slot, 'networkState', [])
            self.runtime.call(slot, 'delivered', [])
            self.runtime.call(slot, 'developerMode', [self.developer_mode])
            self.deliver(slot, 'developerMode', json.dumps({'enabled': self.developer_mode}))
            self.views[slot].page().runJavaScript("CanAndroid.setMonitorVisible(!$('view-live').hidden||!$('view-uart').hidden)")
        else:
            show_status(self, '界面加载失败，请检查资源文件是否完整')

    @Slot(int, str, str)
    def deliver(self, slot, kind, payload):
        if kind in ('otaProgress', 'otaResult'):
            result = json.loads(payload)
            if self.closing or self.ota_requests.get(slot) != result.get('operation'):
                return
            if kind == 'otaResult':
                self.ota_requests.pop(slot, None)
            message = f"设备 {slot} · {result['message']}"
            show_status(self, message)
            if kind == 'otaResult':
                show = QMessageBox.information if result['ok'] else QMessageBox.warning
                show(self, tr('USB 有线烧录' if result.get('route') == 'usb' else 'Wi-Fi 固件升级'), tr(message))
            return
        if kind in ('networkMode', 'state') and slot in self.views:
            # networkMode is the only event after a restart or mode switch
            # while no session exists; USB recovery needs to know the mode.
            mode = json.loads(payload).get('mode' if kind == 'networkMode' else 'transport')
            if mode in ('ble', 'wifi', 'usb'):
                self.channel_modes[slot] = mode
        if kind == 'deviceName':
            # Native-only: the page shows the name from its own packet parser.
            if slot in self.views:
                self.channel_states.setdefault(slot, {})['name'] = json.loads(payload)['name']
                self.home_dirty = True
            return
        if kind in ('state', 'error') and slot in self.views:
            self.home_reconnect_event(slot, kind, json.loads(payload))
        if slot not in self.ready:
            return
        expression = f'window.onNative&&window.onNative({json.dumps(kind)},{payload})'
        view = self.views[slot]
        if kind in ('packets', 'motorSamples'):
            token = json.loads(payload)['delivery']
            def acknowledge(_):
                if self.views.get(slot) is view:
                    self.runtime.call(slot, 'delivered', [token])
            view.page().runJavaScript(expression, acknowledge)
        else:
            view.page().runJavaScript(expression)
        if kind == 'state':
            value = json.loads(payload)
            self.channel_states[slot] = value
            mode = {'usb':'USB', 'ble':'蓝牙', 'wifi':'Wi-Fi'}.get(value.get('transport'), '')
            set_tab_label(self, view, f'设备 {slot}'+(f' · {mode} · 已连接' if value['value'] == 'ready' else ''))
            self.home_dirty = True
            self.refresh_connection_status()
        elif kind == 'error':
            show_status(self, json.loads(payload)['message'], 8000)

    @Slot()
    def background_fault(self):
        # A fault that repeats (a page timer, a failing loop) must not keep
        # overwriting the status bar: tell the user at most every 30 s.
        now = time.monotonic()
        if self.closing or now - self.fault_shown < FAULT_NOTICE_SECONDS:
            return
        self.fault_shown = now
        if self.log_path:
            show_status(self, '程序后台出错，详情已写入日志：' + str(self.log_path), 15000)
        else:
            show_status(self, '程序后台出错，已尝试继续运行', 15000)

    DROP_EVENTS = (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop)

    def eventFilter(self, watched, event):
        if event.type() in self.DROP_EVENTS and self.handle_drop(event):
            return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event):
        if not self.handle_drop(event):
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if not self.handle_drop(event):
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if not self.handle_drop(event):
            super().dropEvent(event)

    def handle_drop(self, event):
        """Accept exactly one local .bin; other drags keep their default path."""
        path = None if self.closing else dropped_firmware(event.mimeData())
        if path is None:
            return False
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if event.type() == QEvent.Type.DragEnter:
            show_status(self, '松开以烧录固件：' + i18n.raw(Path(path).name), 3000)
        elif event.type() == QEvent.Type.Drop:
            # Leave the drag-and-drop loop before opening dialogs.
            QTimer.singleShot(0, lambda: self.firmware_dropped(path))
        return True

    def firmware_dropped(self, path):
        if self.closing:
            return
        state = self.channel_states.get(self.current_slot(), {})
        if state.get('value') == 'ready' and state.get('transport') == 'wifi':
            self.update_firmware(path)
        else:
            self.flash_usb(path)

    def flash_usb(self, path=None):
        title = 'USB 有线烧录'
        slot = self.current_slot()
        if slot is None:
            QMessageBox.information(self, tr(title), tr('请先切换到要烧录的设备标签页。'))
            return
        if slot not in self.views or self.removing_slot == slot or self.closing:
            return
        view = self.views[slot]
        if slot in self.ota_requests:
            show_status(self, '该设备正在升级，请等待结果')
            return
        def usb_mode():
            # A ready session is not required: after an interrupted flash the
            # application may not start, but the ROM loader still answers on
            # the port this channel last connected to.
            return self.channel_modes.get(slot) == 'usb'
        if not usb_mode():
            QMessageBox.information(self, tr(title), tr('请先把该设备切换到 USB直连 并连接，再把 .bin 固件拖入窗口。'))
            return
        state = self.channel_states.get(slot, {})
        ready = state.get('transport') == 'usb' and state.get('value') == 'ready'
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr('选择 v2mini 应用固件'), '', tr('ESP32-C5 应用镜像 (*.bin)'))
            if not path:
                return
        from .firmware_update import read_image, image_metadata
        try:
            image = read_image(path)
            metadata = image_metadata(image)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr(title), tr(str(exc)))
            return
        if self.confirm_action(title,
                f'通过 USB 将 {i18n.raw(Path(path).name)} 烧录到设备 {slot}？\n版本：{metadata["version"] or "未知"}'
                f'\n构建 SHA：{metadata["build"][:16]}…\n大小：{metadata["size"]} 字节'
                + ('\n采集会断开，设备将进入 ROM 下载模式；写入期间请勿拔线。' if ready else
                   '\n设备当前未连接：将按上次连接的 USB 设备身份进入 ROM 下载模式（可用于救回无法启动的设备）；写入期间请勿拔线。')
                + '\n镜像写入首个启动分区并经 MD5 校验，设置（NVS）保留。', '开始烧录'):
            if (self.closing or self.views.get(slot) is not view or self.removing_slot == slot
                    or slot in self.ota_requests or not usb_mode()):
                return
            self.ota_sequence += 1
            self.ota_requests[slot] = self.ota_sequence
            # Send the confirmed snapshot, not whatever the file holds later.
            self.runtime.call(slot, 'usbFlash', [image, self.ota_sequence])

    def wifi_ready(self, slot):
        state = self.channel_states.get(slot, {})
        return state.get('transport') == 'wifi' and state.get('value') == 'ready'

    def ota_target(self, slot):
        """The connection a Wi-Fi OTA is meant for: this channel view, session and analyzer."""
        state = self.channel_states.get(slot, {})
        return dict(slot=slot, view=self.views.get(slot), name=state.get('name') or '',
                    identity=dict(epoch=state.get('epoch'), ip=state.get('ip', ''), device=state.get('device', '')))

    def ota_target_current(self, target):
        """True while the chosen device is still the one connected on its tab."""
        slot = target['slot']
        return (not self.closing and target['view'] is not None and self.views.get(slot) is target['view']
                and self.removing_slot != slot and slot not in self.ota_requests and self.wifi_ready(slot)
                and self.ota_target(slot)['identity'] == target['identity'])

    def ota_target_label(self, target):
        ip = target['identity'].get('ip')
        name = target['name']
        return f'设备 {target["slot"]}' + (f' · {i18n.raw(name)}' if name else '') + (f' · {i18n.raw(ip)}' if ip else '')

    def pick_wifi_device(self, title):
        """Target of a Wi-Fi connected device chosen by the user, else None."""
        slots = [slot for slot in sorted(self.views) if self.wifi_ready(slot) and slot != self.removing_slot]
        if not slots:
            QMessageBox.information(self, tr(title), tr('请先通过 Wi-Fi 连接要升级的分析仪；蓝牙和 USB 连接不能 Wi-Fi 升级。'))
            return None
        targets = [self.ota_target(slot) for slot in slots]
        if len(targets) == 1:
            return targets[0]
        labels = [tr(self.ota_target_label(target) + (' · 正在升级' if target['slot'] in self.ota_requests else ''))
                  for target in targets]
        current = self.current_slot()
        label, ok = QInputDialog.getItem(self, tr(title), tr('选择要升级的设备（Wi-Fi 已连接）：'), labels,
                                         slots.index(current) if current in slots else 0, False)
        if not ok or self.closing:
            return None
        target = targets[labels.index(label)]
        # The list was a snapshot; the device may have changed while it was open.
        return target if self.ota_target_current(target) else self.ota_target_changed(title, target)

    def ota_target_changed(self, title, target):
        if not self.closing:
            QMessageBox.information(self, tr(title), tr(f'{self.ota_target_label(target)} 已断开、换连、被删除或正在升级，'
                                    '本次未开始升级。请重新选择设备。'))
        return None

    def update_firmware_online(self):
        """Wi-Fi OTA with the image downloaded from the release page."""
        title = 'Wi-Fi 联网升级固件'
        if self.closing:
            return
        target = self.pick_wifi_device(title)
        if target is None:
            return
        if target['slot'] in self.ota_requests:
            show_status(self, '该设备正在升级，请等待结果')
            return
        self.firmware_fetcher.start(target)

    def update_firmware(self, path=None, slot=None, target=None):
        """Local image. target: a device chosen earlier (release download fallback)."""
        slot = target['slot'] if target is not None else self.current_slot() if slot is None else slot
        if slot is None:
            QMessageBox.information(self, tr('Wi-Fi 固件升级'), tr('请先切换到要升级的设备标签页。'))
            return
        if slot not in self.views or self.removing_slot == slot or self.closing:
            return
        if slot in self.ota_requests:
            show_status(self, '该设备正在升级，请等待结果')
            return
        state = self.channel_states.get(slot, {})
        if state.get('transport') != 'wifi' or state.get('value') != 'ready':
            QMessageBox.information(self, tr('Wi-Fi 固件升级'), tr('请先通过 Wi-Fi 连接要升级的分析仪。'))
            return
        if target is None:
            target = self.ota_target(slot)
        elif not self.ota_target_current(target):
            self.ota_target_changed('Wi-Fi 固件升级', target)
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr('选择 v2mini 应用固件'), '', tr('ESP32-C5 应用镜像 (*.bin)'))
            if not path:
                return
        from .firmware_update import read_image
        try:
            image = read_image(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr('Wi-Fi 固件升级'), tr(str(exc)))
            return
        self.confirm_wifi_ota(target, image, i18n.raw(Path(path).name))

    def confirm_wifi_ota(self, target, image, label):
        """Confirm and send an already validated image (local file or release download).

        The request carries the connection identity the user confirmed; the
        channel refuses it if the tab has since reconnected or changed device.
        """
        from .firmware_update import image_metadata
        title = 'Wi-Fi 固件升级'
        slot = target['slot']
        if not self.ota_target_current(target):
            self.ota_target_changed(title, target)
            return
        metadata = image_metadata(image)
        if self.confirm_action(title,
                f'将 {label} 安装到 {self.ota_target_label(target)}？\n版本：{metadata["version"] or "未知"}'
                f'\n构建 SHA：{metadata["build"][:16]}…\n大小：{metadata["size"]} 字节'
                '\n采集会断开；提交启动切换后会核对完整构建标识。', '开始升级'):
            if not self.ota_target_current(target):
                self.ota_target_changed(title, target)
                return
            self.ota_sequence += 1
            self.ota_requests[slot] = self.ota_sequence
            # The confirmed snapshot is the exact byte sequence sent, even if
            # the source file is replaced while the confirmation dialog is open.
            self.runtime.call(slot, 'firmwareUpdate', [image, self.ota_sequence, dict(target['identity'])])

    def file_action(self, slot, name, args):
        if name == 'importConfig':
            path, _ = QFileDialog.getOpenFileName(self, tr('导入当前设备配置'), '', tr('CAN Scope 配置 (*.json)'))
            if path:
                if Path(path).stat().st_size > 1048576:
                    raise ValueError('配置文件超过 1 MB')
                text = Path(path).read_text('utf-8-sig')
                self.views[slot].page().runJavaScript('desktopImport('+json.dumps(text)+')')
            return
        if name == 'exportCsv' and self.csv_worker.busy:
            raise ValueError('CSV 导出正在进行或窗口已关闭')
        extension = 'csv' if name == 'exportCsv' else 'json'
        if len(args) != 1 or (type(args[0]) not in (str, dict) if extension == 'csv' else type(args[0]) is not str):
            raise ValueError('导出参数无效')
        value = args[0] if extension == 'csv' else json.loads(args[0])
        path, _ = QFileDialog.getSaveFileName(self, tr('导出当前设备'), f'can-scope-channel-{slot}.{extension}', f'*.{extension}')
        if not path:
            return
        if extension == 'json':
            Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), 'utf8')
        else:
            view = self.views[slot]
            self.csv_worker.submit(path, value, lambda path, error: self.csv_finished.emit(slot, view, path, error))
            show_status(self, '正在导出 CSV…')
            return
        show_status(self, '已导出 ' + i18n.raw(path), 5000)

    @Slot(int, object, str, str)
    def csv_completed(self, slot, view, path, error):
        if self.closing or self.views.get(slot) is not view:
            return
        show_status(self, 'CSV 导出失败：' + error if error else '已导出 ' + i18n.raw(path), 8000)

    def closeEvent(self, event):
        self.closing = True
        self.app_updater.shutdown()
        self.firmware_fetcher.shutdown()
        self.csv_worker.close()
        # Any queued window-state reconciliation must stop with this window.
        self.chart_window_slot = None
        self.chart_restore_generation += 1
        self.chart_restore_pending = None
        # Stop WebChannel callbacks before joining workers or destroying Chromium.
        self.home_timer.stop()
        for view in (*self.views.values(), self.home_view):
            if view is not None:
                view.page().setWebChannel(None)
                view.stop()
        self.runtime.message.disconnect(self.deliver)
        self.runtime.removed.disconnect(self.channel_removed)
        try:
            self.runtime.stop()
        except Exception:
            pass
        event.accept()


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke', type=Path, help='offline UI smoke test; writes PNG and report')
    parser.add_argument('--wifi-diag-log', type=Path, help='Linux only: private numeric-only per-second UART/Wi-Fi diagnostics JSONL')
    options = parser.parse_args()
    if options.smoke and sys.stderr is not None:
        import faulthandler
        faulthandler.enable()
        faulthandler.dump_traceback_later(30, repeat=True)
    app = QApplication(sys.argv[:1])
    app.setOrganizationName('Qianmo')
    app.setApplicationName('CAN Scope Desktop')
    temp = tempfile.TemporaryDirectory(prefix='can-desktop-smoke-', ignore_cleanup_errors=True) if options.smoke else None
    folder = Path(temp.name) if temp else Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        folder.chmod(0o700)
    log_path = fault_log.setup(folder)
    fault_log.LOG.info('CAN Scope Desktop %s started', __version__)
    diagnostic_log = None
    if options.wifi_diag_log:
        if sys.platform != 'linux' or options.smoke:
            parser.error('--wifi-diag-log 仅用于 Linux 真实 Wi-Fi 会话')
        from .wifi_diagnostics import NumericLog
        diagnostic_log = NumericLog(options.wifi_diag_log)
    # The smoke run checks the Chinese interface, so it does not follow the system language.
    system_language = 'zh' if options.smoke else i18n.system_language(QLocale.system().uiLanguages())
    window = Window(folder, bool(options.smoke), diagnostic_log, system_language)
    window.log_path = log_path
    restore_hooks = fault_log.install_hooks(window.fault.emit)
    window.show()
    if options.smoke:
        options.smoke.parent.mkdir(parents=True, exist_ok=True)
        from .smoke import run
        run(app, window, options.smoke)
    code = app.exec()
    restore_hooks()
    if options.smoke:
        print("Smoke event loop exited", flush=True)
    # Destroy pages before profiles so Chromium releases its storage handles.
    for view in (*window.views.values(), window.home_view):
        page = view.page() if view is not None else None
        if page is not None and isValid(page):
            delete(page)
    for profile in window.profiles:
        if isValid(profile):
            delete(profile)
    if temp:
        temp.cleanup()
    if diagnostic_log:
        diagnostic_log.close()
    return code
