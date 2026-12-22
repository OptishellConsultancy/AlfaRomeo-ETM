# ARM-emulation harness for the fullscreen companion

This harness records the historical combined desktop and streaming build.
The current default companion is desktop-only. Its worker-import check runs
with `make -C tools/native`, and the desktop interposition coverage lives in
`tests/test_a90_desktop_receive_adapter.py`. Use the historical companion
for the GStreamer cases below.

Runs `liba90_fullscreen.so.1` under `qemu-arm` (user-mode) to verify it on
the target ARM ISA without the vehicle. See
`docs/A90_ARM_Emulation_Verification.md` for results and limits.

## Files
- `driver.c` — minimal ARM program that calls the companion's exported
  `a90_desktop_companion_accepted()` and prints the result.
- `run_emu.sh` — builds a stub lib (for the companion's GStreamer/GLib/ILM
  externals), the `open`/`readlink` shim, and the driver, then runs
  negative/positive/control guard cases under QEMU.
- `libexeshim.c` — redirects the guard's read of `/proc/self/exe` to a
  chosen file (`FAKE_EXE`), so "running inside `hmi_desktop_manager`" can be
  simulated; also traces `abort()` callers.

## Prerequisites
`qemu-arm`, `arm-linux-gnueabihf-gcc`/`readelf`/`objdump`, the extracted
`hmi_desktop_manager` binary, and the built companion
`build/arm/liba90_fullscreen.so.1`.

## Run
Edit the paths at the top of `run_emu.sh` (`COMP`, `HDM`, `SYSROOT`) for your
machine, then:

```
./run_emu.sh
```

## What it can and cannot show
It establishes ARM load/relocation, that the `dlsym(RTLD_NEXT)` interposition
wiring executes, and that the 1280×480 geometry path runs. It cannot drive a
live guard verdict or build the real pipeline — those need the live
GStreamer/ILM/HMI runtime (the unit or a full-system bench image). The
companion NULL-derefs during real pipeline construction against mocks, which
is expected.
