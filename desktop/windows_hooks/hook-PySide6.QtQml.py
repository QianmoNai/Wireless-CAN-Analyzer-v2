"""Collect QtQml dependencies without deploying the full QML import tree."""
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

# The UI uses Widgets and WebEngine. They still need the Qt runtime DLLs,
# but the application loads no QML documents. If that changes, restore the
# stock hook or collect the imported QML modules explicitly.
hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
