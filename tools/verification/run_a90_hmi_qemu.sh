#!/usr/bin/env bash
# Open the packaged page with the stock ARM Qt libraries in a desktop window.
set -euo pipefail

if [[ $# -lt 5 || $# -gt 6 ]]; then
    echo "usage: $0 CUSTOM.bin CUSTOM_FFC.xml STOCK_ROOT STOCK_SYSTEM QT5_HEADERS [SNAPSHOT_JSON]" >&2
    exit 2
fi

tools_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
firmware=$(realpath -e "$1")
manifest=$(realpath -e "$2")
runtime=$(realpath -e "$3")
system=$(realpath -e "$4")
headers=$(realpath -e "$5")
snapshot=()
if [[ $# -eq 6 ]]; then
    snapshot+=("$(realpath -e "$6")")
fi

qt="$system/qt5"
for input in "$runtime/lib/ld-linux-armhf.so.3" "$qt/lib/libQt5WebKitWidgets.so.5" \
    "$qt/plugins/platforms/libqwayland-generic.so" "$headers/QtWidgets/QApplication"; do
    if [[ ! -f "$input" ]]; then
        echo "Missing A90 runtime or Qt development input: $input" >&2
        exit 1
    fi
done

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
PYTHONPATH="$tools_dir${PYTHONPATH:+:$PYTHONPATH}" python3 - "$firmware" "$manifest" "$work" <<'PY'
from pathlib import Path
import sys
from preview_a90_hmi import extract_hmi, read_assets

firmware, manifest, directory = map(Path, sys.argv[1:])
image = directory / "hmi.ext4"
print(f"Packaged HMI SHA-256: {extract_hmi(firmware, manifest, image)}")
read_assets(image, directory, ("performance.html", "performance.css", "performance.js"))
PY

# Compile with the public Qt 5 declarations and link against the firmware's ABI.
python3 -m ziglang c++ -target arm-linux-gnueabihf.2.23 -mcpu=cortex_a9 \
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
