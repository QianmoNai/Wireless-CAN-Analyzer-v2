#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")"

# The project may live on an NTFS mount whose permission mapping removes the
# executable bit from QtWebEngineProcess. Keep the helper on the native Linux
# filesystem and point Qt at that copy before starting the application.
python_bin=".venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
fi
webengine_source="$(find .venv -type f -path '*/PySide6/Qt/libexec/QtWebEngineProcess' -print -quit)"
if [[ -z "$webengine_source" ]]; then
    printf 'QtWebEngineProcess was not found in the desktop environment\n' >&2
    exit 1
fi
native_fallback="$HOME/Documents/Project/BLE-CAN-Scope/desktop/.venv/bin/python"
if [[ ! -x "$webengine_source" && -x "$native_fallback" ]]; then
    # The v2 checkout is on a permission-mapped NTFS mount. The native
    # environment provides a matching Qt WebEngine runtime on this host.
    python_bin="$native_fallback"
else
    webengine_dir="${XDG_DATA_HOME:-$HOME/.local/share}/can-scope-v2/PySide6/Qt"
    webengine_target="$webengine_dir/libexec/QtWebEngineProcess"
    webengine_source_root="${webengine_source%/libexec/QtWebEngineProcess}"
    mkdir -p "$webengine_dir/libexec"
    if [[ ! -x "$webengine_target" || "$webengine_source" -nt "$webengine_target" ]]; then
        install -m 755 "$webengine_source" "$webengine_target"
    fi
    ln -sfn "$webengine_source_root/lib" "$webengine_dir/lib"
    ln -sfn "$webengine_source_root/resources" "$webengine_dir/resources"
    ln -sfn "$webengine_source_root/translations" "$webengine_dir/translations"
    export QTWEBENGINEPROCESS_PATH="$webengine_target"
fi

exec "$python_bin" main.py "$@"
