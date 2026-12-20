#!/bin/bash
# ARM-emulation verification of the companion's identity guard.
set -u
SRC=/mnt/c/Users/SIRSH/AppData/Local/Temp/claude/s/901847089489/scratchpad/emu
COMP=/mnt/d/REPOS/AlfaRomeo-ETM/build/arm/liba90_fullscreen.so.1
HDM=/home/jshelley/hmi-extract/bin/hmi_desktop_manager
SYSROOT=/usr/arm-linux-gnueabihf
# NOTE: running against the cross toolchain's ARM glibc 2.39 (back-compatible
# with the companion's GLIBC_2.4/2.17 imports). The target car runs glibc 2.23;
# the guard path (open/read/hash/compare + pthread_once) is libc-version-
# independent, so this validates ARM execution + guard logic, not 2.23 ABI quirks.
CC=arm-linux-gnueabihf-gcc
RE=arm-linux-gnueabihf-readelf
W=~/emu_test

rm -rf "$W"; mkdir -p "$W"; cd "$W" || exit 1
cp "$COMP" ./liba90_fullscreen.so.1
cp "$HDM"  ./fake_exe
cp "$SRC/libexeshim.c" "$SRC/driver.c" .

echo "companion sha256: $(sha256sum ./liba90_fullscreen.so.1 | cut -d' ' -f1)"
echo "fake_exe sha256 : $(sha256sum ./fake_exe | cut -d' ' -f1)  (= pinned 781564ff...)"

echo; echo "=== generate stub lib for the companion's interposition externals ==="
# Define the companion's UND gst_/ilm_/h264/g_object_set/g_type_check symbols
# (functions as no-ops, data objects as zeros) so it can load without the
# real HMI/GStreamer stack. The guard path does not call any of these.
$RE -W --dyn-syms ./liba90_fullscreen.so.1 2>/dev/null | awk '
  BEGIN{print "/* auto-generated stubs */"; print "char g_dummy[65536];"}
  {
    ndx=$7; type=$4; name=$8;
    if (ndx=="UND" && name ~ /^(gst_|ilm_|h264|g_|_ZN14h264_streaming)/) {
      if (type=="OBJECT") { printf("long sob_%d __asm__(\"%s\") = 0;\n", n, name); }
      else               { printf("void *sfn_%d(void) __asm__(\"%s\"); void *sfn_%d(void){return g_dummy;}\n", n, name, n); }
      n++;
    }
  }
  END{ printf("/* %d stubs */\n", n) }' > libstub.c
# The companion resolves the REAL versions of its own interposed exports via
# dlsym(RTLD_NEXT,...) and aborts if absent. Provide them here (loaded after
# the companion) so that presence check passes.
cat >> libstub.c <<'EOF'
/* real-symbol targets for the companion's dlsym(RTLD_NEXT) presence check */
extern char g_dummy[];
void *gst_element_link_filtered(void){return g_dummy;}
void *gst_object_unref(void){return g_dummy;}
void *g_async_queue_pop(void){return g_dummy;}
void *g_async_queue_try_pop(void){return g_dummy;}
void *g_async_queue_push(void){return g_dummy;}
EOF
tail -1 libstub.c
$CC -shared -fPIC -o libstub.so libstub.c || { echo "stub build FAIL"; exit 1; }

echo; echo "=== build shim + driver ==="
$CC -shared -fPIC -o libexeshim.so libexeshim.c -ldl || { echo "shim build FAIL"; exit 1; }
# driver: a90_desktop_companion_accepted resolved at runtime from preloaded companion
$CC -o driver driver.c -pthread -Wl,--unresolved-symbols=ignore-all || { echo "driver build FAIL"; exit 1; }
echo "built OK:"; file driver | sed 's/,.*//'

# companion BEFORE stub so the companion's dlsym(RTLD_NEXT,...) finds the
# real(=stub) gst/glib symbols that come after it in load order.
PRE="./liba90_fullscreen.so.1:./libstub.so:./libexeshim.so"
QARM="timeout 25 qemu-arm -L $SYSROOT -E LD_LIBRARY_PATH=.:$SYSROOT/lib:$SYSROOT/usr/lib"

echo; echo "=== TEST A: NEGATIVE (/proc/self/exe = driver) -> expect accepted=0 ==="
$QARM -E LD_PRELOAD="$PRE" ./driver; echo "exit=$?"

echo; echo "=== TEST B: POSITIVE (feed real hmi_desktop_manager) -> expect accepted=1 ==="
$QARM -E LD_PRELOAD="$PRE" -E FAKE_EXE="$W/fake_exe" ./driver; echo "exit=$?"

echo; echo "=== TEST C: CONTROL (feed wrong bytes = companion itself) -> expect accepted=0 ==="
$QARM -E LD_PRELOAD="$PRE" -E FAKE_EXE="$W/liba90_fullscreen.so.1" ./driver; echo "exit=$?"

echo; echo "=== TEST D: strace guard file access (positive) ==="
$QARM -strace -E LD_PRELOAD="$PRE" -E FAKE_EXE="$W/fake_exe" ./driver 2>&1 | grep -iE "/proc/self/exe|fake_exe|\[shim\]" | head -12
