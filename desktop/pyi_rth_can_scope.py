"""Configure DLL search paths for the bundled PySide6 wheel on Windows."""

import os
import sys


if sys.platform == 'win32' and hasattr(sys, '_MEIPASS'):
    for folder in (
        sys._MEIPASS,
        os.path.join(sys._MEIPASS, 'PySide6'),
        os.path.join(sys._MEIPASS, 'shiboken6'),
    ):
        if os.path.isdir(folder):
            try:
                os.add_dll_directory(folder)
            except (FileNotFoundError, OSError):
                pass
