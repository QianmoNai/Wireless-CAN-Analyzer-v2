#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
venv_dir="$(realpath -m -- "${CAN_SCOPE_VENV:-$project_dir/.venv}")"
python_bin="$venv_dir/bin/python"
if [[ ! -x "$python_bin" ]]; then
    printf 'Python environment unavailable: %s. Create desktop/.venv or set CAN_SCOPE_VENV.\n' "$venv_dir" >&2
    exit 1
fi
# Ask the selected interpreter for its own Qt tree; never borrow another repo.
webengine_source_root="$("$python_bin" -c 'from pathlib import Path; import PySide6; print(Path(PySide6.__file__).resolve().parent / "Qt")')"
webengine_source="$webengine_source_root/libexec/QtWebEngineProcess"
if [[ ! -f "$webengine_source" ]]; then
    printf 'QtWebEngineProcess was not found in %s\n' "$venv_dir" >&2
    exit 1
fi
# Permission-mapped volumes may remove executable bits. Copy only the helper
# onto the native filesystem, with its libraries/resources from the same Qt.
# Identity includes both source path and content, isolating environments/updates.
webengine_key="$( { printf '%s\n' "$webengine_source_root"; sha256sum -- "$webengine_source"; } | sha256sum | cut -c1-24)"
webengine_dir="${XDG_DATA_HOME:-$HOME/.local/share}/can-scope-v2/qt/$webengine_key"
webengine_target="$webengine_dir/libexec/QtWebEngineProcess"
mkdir -p "$webengine_dir/libexec"
if [[ ! -x "$webengine_target" ]]; then
    helper_temp="$(mktemp "$webengine_dir/libexec/.helper-XXXXXX")"
    trap 'rm -f -- "$helper_temp"' EXIT
    install -m 755 "$webengine_source" "$helper_temp"
    mv -f -- "$helper_temp" "$webengine_target"
fi
ln -sfn "$webengine_source_root/lib" "$webengine_dir/lib"
ln -sfn "$webengine_source_root/resources" "$webengine_dir/resources"
ln -sfn "$webengine_source_root/translations" "$webengine_dir/translations"
export QTWEBENGINEPROCESS_PATH="$webengine_target"
cd "$project_dir"
exec "$python_bin" main.py "$@"
