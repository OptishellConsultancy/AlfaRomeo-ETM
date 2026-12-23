#!/usr/bin/env bash
# Build an integrity-complete custom MM-SIGNED-FFC from stock firmware + companion.
#
# Produces an UNAUTHENTICATED CANDIDATE: every recomputable integrity layer is
# correct, but the two authenticating signatures (container RSA-2048, per-SWE
# RSA-1024) are NOT applied here. Signing is a separate, test-key-only step
# (tools/extraction/ffc_sign.py). The vehicle trusts only the OEM public key, for
# which no owner route exists; this script therefore never yields an installable
# release. See docs/A90_FFC_Repack_Pipeline.md.
#
# Nothing here forges, defeats, or bypasses a signature (AGENTS.md).
#
# Requires (WSL/Linux): python3 + lxml, e2fsprogs (debugfs/e2fsck), gzip.
set -euo pipefail

die() { echo "ERROR: $*" >&2; exit 1; }

# --- inputs (override via env) ---
STOCK_BIN="${STOCK_BIN:?set STOCK_BIN to the stock .bin}"
MANIFEST="${MANIFEST:?set MANIFEST to the stock FFC .xml}"
COMPANION="${COMPANION:?set COMPANION to liba90_fullscreen.so.1}"
A90_RUNTIME_ROOT="${A90_RUNTIME_ROOT:-}"
OUT_DIR="${OUT_DIR:-./out}"
WORK="${WORK:-$OUT_DIR/work}"

# --- A90 HMI partition config (defaults match GIORGIO_L1_19163A.090_000_061) ---
HMI_BLOCK="${HMI_BLOCK:-swfl_0000225f}"
HMI_SEG="${HMI_SEG:-swfl_0000225f_41800000}"
TARGET_BIN="${TARGET_BIN:-/bin/hmi_desktop_manager}"       # path INSIDE the ext4
COMPANION_DST="${COMPANION_DST:-/lib/liba90_fullscreen.so.1}"
PRELOAD_PATH="${PRELOAD_PATH:-/mnt/hmi/lib/liba90_fullscreen.so.1}"  # on-device
REAL_ONDEV="${REAL_ONDEV:-/mnt/hmi/bin/hmi_desktop_manager.real}"    # on-device
FUID="${FUID:-2004}"; FGID="${FGID:-2004}"

TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")/../extraction" && pwd)"; export TOOLS
HMI_TOOLS="${TOOLS%/*}/hmi"
for f in "$STOCK_BIN" "$MANIFEST" "$COMPANION"; do [ -f "$f" ] || die "missing: $f"; done
command -v debugfs >/dev/null || die "debugfs not found (install e2fsprogs)"
mkdir -p "$WORK" "$OUT_DIR"

echo "==> 1/6 extract HMI payload ($HMI_SEG) from stock image"
read -r SRC_START SRC_END COMP < <(python3 - "$MANIFEST" "$HMI_BLOCK" "$HMI_SEG" <<'PY'
import sys; sys.path.insert(0, __import__("os").environ["TOOLS"])
import ffc_container as ffc
c = ffc.parse_manifest(sys.argv[1])
b = next(b for b in c.blocks if b.block_id == sys.argv[2])
s = next(s for s in b.segments if s.short_name == sys.argv[3])
print(s.source_start, s.source_end, s.compression or "NONE")
PY
)
dd if="$STOCK_BIN" of="$WORK/hmi.payload" bs=1M iflag=skip_bytes,count_bytes \
   skip="$SRC_START" count="$((SRC_END - SRC_START + 1))" status=none
echo "    payload bytes: $((SRC_END - SRC_START + 1)) (compression=$COMP)"

echo "==> 2/6 decompress partition image"
gzip -dc "$WORK/hmi.payload" > "$WORK/hmi.ext4"
echo "    ext4 bytes: $(stat -c%s "$WORK/hmi.ext4")  sha256: $(sha256sum "$WORK/hmi.ext4" | cut -c1-16)…"

echo "==> 3/6 install companion, wrapper and A90 HMI assets"
HMI_HTML=/data/HTML5
overlay_work="$(mktemp -d "$WORK/a90-hmi.XXXXXX")"
trap 'rm -rf -- "$overlay_work"' EXIT
debugfs -R "dump $HMI_HTML/index.html \"$overlay_work/stock-index.html\"" "$WORK/hmi.ext4" 2>/dev/null
projection_runtime=0
hmi_flags=(--with-performance)
if [[ -n "$A90_RUNTIME_ROOT" ]]; then
    projection_runtime=1
    hmi_flags+=(--with-runtime-sidebar)
    native_tools="${TOOLS%/*}/native"
    telemetry="$overlay_work/a90_gme_telemetry"
    python3 -m ziglang cc -target arm-linux-gnueabihf.2.23 -mcpu=cortex_a9 \
      -std=c11 -O2 -Wall -Wextra -Werror -I"$native_tools" -o "$telemetry" \
      "${TOOLS%/*}/verification/a90_gme_replay.c" \
      "$native_tools/a90_gme_performance.c" "$native_tools/a90_sidebar_status.c"
fi
python3 "$HMI_TOOLS/stage_a90_sidebar.py" "$overlay_work/stock-index.html" \
  "$overlay_work/overlay" "${hmi_flags[@]}"

cat > "$WORK/wrapper.sh" <<EOF
#!/bin/sh
# Fullscreen companion wrapper. Preloads the companion, then execs the
# unchanged OEM binary so /proc/self/exe keeps the pinned identity hash.
export LD_PRELOAD=$PRELOAD_PATH
export A90_PROJECTION_RUNTIME=$projection_runtime
exec $REAL_ONDEV "\$@"
EOF
cat > "$overlay_work/install.txt" <<EOF
link $TARGET_BIN ${TARGET_BIN}.real
unlink $TARGET_BIN
write "$WORK/wrapper.sh" $TARGET_BIN
write "$COMPANION" $COMPANION_DST
sif $TARGET_BIN mode 0100755
sif $TARGET_BIN uid $FUID
sif $TARGET_BIN gid $FGID
sif $COMPANION_DST mode 0100644
sif $COMPANION_DST uid $FUID
sif $COMPANION_DST gid $FGID
rm $HMI_HTML/index.html
mkdir $HMI_HTML/html/apps/performance
sif $HMI_HTML/html/apps/performance uid $FUID
sif $HMI_HTML/html/apps/performance gid $FGID
EOF

mapfile -d '' -t hmi_assets < <(cd "$overlay_work/overlay" && find . -type f -print0 | sort -z)
if [[ "$projection_runtime" == 1 ]]; then
    cat >> "$overlay_work/install.txt" <<EOF
write "$telemetry" /bin/a90_gme_telemetry
sif /bin/a90_gme_telemetry mode 0100755
sif /bin/a90_gme_telemetry uid $FUID
sif /bin/a90_gme_telemetry gid $FGID
EOF
fi
for asset in "${hmi_assets[@]}"; do
    relative="${asset#./}"
    destination="$HMI_HTML/$relative"
    printf 'write "%s" %s\nsif %s mode 0100644\nsif %s uid %s\nsif %s gid %s\n' \
        "$overlay_work/overlay/$relative" "$destination" "$destination" \
        "$destination" "$FUID" "$destination" "$FGID" >> "$overlay_work/install.txt"
    mkdir -p "$overlay_work/readback/$(dirname "$relative")"
    printf 'dump %s "%s"\n' "$destination" "$overlay_work/readback/$relative" \
        >> "$overlay_work/readback.txt"
done
debugfs -w -f "$overlay_work/install.txt" "$WORK/hmi.ext4" >/dev/null 2>"$overlay_work/install.log"
debugfs -f "$overlay_work/readback.txt" "$WORK/hmi.ext4" >/dev/null 2>"$overlay_work/readback.log"
diff -qr "$overlay_work/overlay" "$overlay_work/readback" ||
    die "HMI asset readback mismatch in $WORK/hmi.ext4"
if [[ "$projection_runtime" == 1 ]]; then
    debugfs -R "dump /bin/a90_gme_telemetry \"$overlay_work/telemetry.readback\"" "$WORK/hmi.ext4" 2>/dev/null
    cmp -s "$telemetry" "$overlay_work/telemetry.readback" || die "Performance publisher readback mismatch"
fi
e2fsck -fn "$WORK/hmi.ext4" >/dev/null 2>&1 || die "fsck failed on edited image"
echo "    ${TARGET_BIN}.real sha256: $(debugfs -R "dump ${TARGET_BIN}.real $WORK/_r" "$WORK/hmi.ext4" 2>/dev/null; sha256sum "$WORK/_r" | cut -c1-16)… (guard-pinned, must be unchanged)"
rm -f "$WORK/_r"

echo "==> 4/6 re-gzip (normalise header OS byte to 0xff)"
gzip -9 -n -c "$WORK/hmi.ext4" > "$WORK/hmi_edit.gz"
printf '\xff' | dd of="$WORK/hmi_edit.gz" bs=1 seek=9 count=1 conv=notrunc status=none
gzip -dc "$WORK/hmi_edit.gz" | cmp -s - "$WORK/hmi.ext4" || die "re-gzip round-trip mismatch"
echo "    new payload bytes: $(stat -c%s "$WORK/hmi_edit.gz")  (delta $(( $(stat -c%s "$WORK/hmi_edit.gz") - (SRC_END - SRC_START + 1) )))"

replacements=(--replace "$HMI_BLOCK:$HMI_SEG:$WORK/hmi_edit.gz")
if [[ -n "$A90_RUNTIME_ROOT" ]]; then
    echo "==> Build offline Android Auto worker and stage both A90 app partitions"
    PYTHONPATH="${TOOLS%/*/*}${PYTHONPATH:+:$PYTHONPATH}" \
      python3 -m tools.packaging.stage_a90_projection "$STOCK_BIN" "$MANIFEST" \
        "$A90_RUNTIME_ROOT" "$overlay_work"
    for block in swfl_0000225d swfl_0000225e; do
        segment="${block}_1EA00000"
        replacements+=(--replace "$block:$segment:$overlay_work/$segment.gz")
    done
    echo "    Offline bench image. Factory startup and sidebar delivery need A90 qualification. Live telemetry is pending."
fi

echo "==> 5/6 repack container (retile + recompute CRC-16 / block-SHA / digest)"
python3 "$TOOLS/ffc_repack.py" "$MANIFEST" "$STOCK_BIN" \
  "$OUT_DIR/CUSTOM.bin" "$OUT_DIR/CUSTOM_FFC.xml" \
  "${replacements[@]}" | sed 's/^/    /'

echo "==> 6/6 verify integrity layers 1-5"
python3 "$TOOLS/ffc_container.py" verify "$OUT_DIR/CUSTOM_FFC.xml" "$OUT_DIR/CUSTOM.bin" | sed 's/^/    /'

cat <<EOF

Done. Unauthenticated candidate written:
  $OUT_DIR/CUSTOM.bin
  $OUT_DIR/CUSTOM_FFC.xml   (<ds:SignatureValue> = placeholder)

Next (TEST KEY ONLY — will NOT flash on the vehicle):
  python3 $TOOLS/ffc_sign.py $OUT_DIR/CUSTOM_FFC.xml $OUT_DIR/CUSTOM_FFC.signed.xml --gen-test-key $OUT_DIR/test_rsa2048.pem
EOF
