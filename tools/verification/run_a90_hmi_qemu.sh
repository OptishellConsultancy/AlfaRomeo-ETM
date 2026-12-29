#!/usr/bin/env bash
# Open the packaged page with the stock ARM Qt libraries in a desktop window.
set -euo pipefail

die() { printf '%s\n' "$*" >&2; exit 1; }

tools_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$tools_dir/../.." && pwd)

# Take the lock before reading the firmware so repeated clicks cannot queue windows.
command -v flock >/dev/null || die "Missing WSL tool: flock (util-linux)."
[[ -d "${XDG_RUNTIME_DIR:-}" ]] || die "No desktop session found. Open the preview in WSLg or a Wayland session."
exec {preview_lock}>"$XDG_RUNTIME_DIR/a90-hmi-preview.lock"
flock -n -E 73 "$preview_lock" || {
    [[ $? -eq 73 ]] || die "Could not lock the A90 preview."
    echo "The A90 preview is already opening or open."
    exit 0
}

if [[ $# -eq 0 || ( $# -eq 2 && "$1" == --windows-folder ) ]]; then
    candidate=
    if [[ $# -eq 2 ]]; then
        candidate=$(wslpath -a "$2") || die "Cannot open the Windows build folder: $2"
    else
        for folder in "$HOME/a90-etm-build/out" "$repo/build/full-candidate" "$repo/out" "$repo/build/a90-telemetry-bench"; do
            [[ -f "$folder/CUSTOM.bin" && -f "$folder/CUSTOM_FFC.xml" ]] || continue
            if [[ -z "$candidate" || "$folder/CUSTOM.bin" -nt "$candidate/CUSTOM.bin" ]]; then
                candidate=$folder
            fi
        done
    fi
    [[ -n "$candidate" && -f "$candidate/CUSTOM.bin" && -f "$candidate/CUSTOM_FFC.xml" ]] ||
        die "No build found. Run build.bat first or pass a folder containing CUSTOM.bin and CUSTOM_FFC.xml to preview.bat."

    inputs="$repo/build/a90-preview"
    headers="$inputs/qt5-headers"
    for directory in "$headers" /usr/include/*/qt5 /usr/include/qt5; do
        [[ -f "$directory/QtWebKitWidgets/QWebView" && -f "$directory/QtWidgets/QApplication" ]] || continue
        headers=$directory
        break
    done
    set -- "$candidate/CUSTOM.bin" "$candidate/CUSTOM_FFC.xml" "$inputs/ev_fs" "$inputs/system" "$headers"
fi

if [[ $# -lt 5 || $# -gt 6 ]]; then
    echo "usage: $0 [CUSTOM.bin CUSTOM_FFC.xml STOCK_ROOT STOCK_SYSTEM QT5_HEADERS [SNAPSHOT_JSON]]" >&2
    exit 2
fi

for tool in python3 qemu-arm arm-linux-gnueabihf-gcc debugfs; do
    command -v "$tool" >/dev/null || die "Missing WSL tool: $tool. See the preview setup in README.md."
done
python=python3
if ! "$python" -c 'import ziglang' 2>/dev/null; then
    python="$HOME/.venvs/etm/bin/python3"
    [[ -x "$python" ]] && "$python" -c 'import ziglang' 2>/dev/null ||
        die "Missing Python package ziglang. Install it in the ETM virtual environment shown in README.md."
fi

firmware=$(realpath -e "$1") || die "Missing firmware build: $1"
manifest=$(realpath -e "$2") || die "Missing firmware manifest: $2"
runtime=$(realpath -e "$3") || die "Missing stock A90 root filesystem: $3"
system=$(realpath -e "$4") || die "Missing stock A90 system directory: $4"
headers=$(realpath -e "$5") || die "Missing Qt 5 development headers: $5"
snapshot=()
if [[ $# -eq 6 ]]; then
    snapshot+=("$(realpath -e "$6")")
fi

qt="$system/qt5"
for input in "$runtime/lib/ld-linux-armhf.so.3" "$qt/lib/libQt5WebKitWidgets.so.5" \
    "$qt/plugins/platforms/libqwayland-generic.so" "$headers/QtWidgets/QApplication" \
    "$headers/QtWebKitWidgets/QWebView"; do
    if [[ ! -f "$input" ]]; then
        echo "Missing A90 runtime or Qt development input: $input" >&2
        exit 1
    fi
done

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
echo "Opening firmware build $firmware"
PYTHONPATH="$tools_dir${PYTHONPATH:+:$PYTHONPATH}" "$python" - "$firmware" "$manifest" "$work" <<'PY'
from pathlib import Path
import sys
from preview_a90_hmi import extract_hmi, read_assets

firmware, manifest, directory = map(Path, sys.argv[1:])
image = directory / "hmi.ext4"
print(f"Packaged HMI SHA-256: {extract_hmi(firmware, manifest, image)}")
read_assets(image, directory, ("performance.html", "performance.css", "performance.js"))
PY

# Compile with the public Qt 5 declarations and link against the firmware's ABI.
"$python" -m ziglang c++ -target arm-linux-gnueabihf.2.23 -mcpu=cortex_a9 \
    -DQT_NO_VERSION_TAGGING -fPIC -fno-exceptions -O2 -I"$headers" \
    -I"$headers/QtCore" -I"$headers/QtGui" -I"$headers/QtWidgets" \
    -c "$tools_dir/capture_a90_stock_qt.cpp" -o "$work/render.o"
if ! arm-linux-gnueabihf-gcc -no-pie -nostdlib -Wl,--dynamic-linker=/lib/ld-linux-armhf.so.3 \
    "$(arm-linux-gnueabihf-gcc -print-file-name=crt1.o)" "$work/render.o" \
    "$qt/lib/libQt5WebKitWidgets.so.5" "$qt/lib/libQt5WebKit.so.5" \
    "$qt/lib/libQt5Widgets.so.5" "$qt/lib/libQt5Gui.so.5" "$qt/lib/libQt5Core.so.5" \
    "$runtime/usr/lib/libstdc++.so.6" "$runtime/lib/libc.so.6" "$runtime/lib/libgcc_s.so.1" \
    -Wl,--allow-shlib-undefined -o "$work/render" 2>"$work/link.log"; then
    cat "$work/link.log" >&2
    exit 1
fi

echo "Opening A90 Technical Dials in a 1280×480 window. Close the window to exit."
qemu-arm -L "$runtime" \
    -E "LD_LIBRARY_PATH=$qt/lib:$system/lib:$system/usr/lib:$runtime/usr/lib" \
    -E QT_QPA_PLATFORM=wayland -E "QT_PLUGIN_PATH=$qt/plugins" \
    -E "QT_QPA_FONTDIR=$qt/lib/fonts" \
    "$work/render" "$work/performance.html" --window "${snapshot[@]}"
