# A90 fullscreen Android Auto — engineering plan

Plan for the AA screen-expansion work (Batch B). Two separate tracks:
**engineering** (offline/bench, can progress now) and **deployment**
(gated by the integrity analysis in [A90_Deployment_Integrity_Analysis.md](A90_Deployment_Integrity_Analysis.md)).
Progress on the first does not imply the second.

## Current state

| Component | File | State |
|---|---|---|
| Geometry planner (single crop owner) | `a90_ilm_geometry.c` | **Done.** surface source `(0,120,1280,480)`, surface/layer dest `(0,0,1280,480)`, layer source `(0,0,1280,480)`. Gated on wide profile + panel 1280×480 + buffer 1280×720 + `uncropped==1`. |
| ILM transaction + rollback | `a90_ilm_session.c` | **Done.** Snapshot factory rects, apply, verify readback, restore; reject stale generation/selection. |
| Owner lifecycle adapter | `a90_ilm_events.h` | **Done.** open / ack / pixels / close. |
| Desktop companion + executable/caller guard | `a90_desktop_receive_adapter.c` | **Done** (A1/A2, this branch). |
| Input coordinate map | `a90_fullscreen_input.h` | Built, gated on admitted wide session. **Not wired** to the real AA input encoder. |
| Sidebar policy and publisher | `a90_sidebar_policy.h`, `a90_sidebar_status.c`, `tools/hmi/a90-sidebar.js` | The bench publishes confirmed crop state to the browser. Native file publication and QtWebKit consumption passed offline tests. A90 hardware validation is open. |
| Decoded-frame diagnostic | `a90_pixel_probe.h` | Bench RGB24 reference verify (1280×720). Not a production admission credential. |
| **Decoded-frame margin proof (B1)** | `a90_frame_margin.c`, `a90_decoded_buffer.c` | The worker probes the factory sink pad and sends a measured-frame notice to the desktop owner. The owner waits for ILM to report a 1280×720 surface. The projection bench provisions the connection and exercises it in offline tests. |

The hard architectural choices are already correct: one crop owner, margins
removed once at the surface source, `uncropped` never inferred from
negotiation or buffer size.

## Track 1 — engineering (offline / bench, progress now)

Ordered by value and by what evidence each needs. "Offline" = host +
QEMU-ARM against verified libraries. "Bench" = needs a recovery-capable
unit (authorization + recovery required by AGENTS.md).

### B1. Decoded-frame margin proof  *(offline; keystone)*  — DONE
`a90_frame_margin_verify` proves, from the captured decoded pixels alone,
that the frame is 1280×720 with exactly 120 uniform letterbox rows at top
and bottom and content reaching both active edges (pinning the margin to
120, not 119 or 121). The fill is sampled from the frame, not trusted from
the caller. `a90_fullscreen_admit.h` makes this the sole constructor of
`A90GeometryInput.uncropped`, so a frame that fails the proof yields
`uncropped=0` and the geometry planner refuses the wide crop. Verified
host + emulated ARM: `test_a90_frame_margin` (valid bpp1/3, non-zero fill,
padded stride; wrong dims/bpp, short buffer, dirty margins, inner band,
119/121 boundaries) and `test_a90_fullscreen_admit` (proved frame → WIDE;
failing frame → REJECTED with factory geometry untouched). Full suite
150 passed, 28 skipped. Bench diagnostic, not a cryptographic credential.

### B2. Input coordinate ABI recovery  *(needs library evidence)*
Before wiring `a90_fullscreen_coded_pixel`, establish the native AA input
protocol's coordinate convention from the actual encoder call sites — the
header deliberately refuses to assume it. Static disassembly of the input
path in the AA/HMI libraries.
**Evidence needed:** the input-handling library (may require a firmware
extract we do not currently hold). **Until then:** keep the map unwired.

### B3. Input wiring  *(offline, after B2)*
Connect the map to the encoder only where its ABI requires `y+120`, gated
on the admitted wide session. Host test with a shim encoder; ARM build.
**Blocked on:** B2.

### B4. Sidebar wiring

The [HTML5 subscriber](../tools/hmi/a90-sidebar.js) uses the factory
`androidautoMain` page, `prjActive` and task manager classes, and the
desktop manager's popup and camera state. Its CSS selector applies only to
`androidautoRightPlaceholder`. Factory page loss, native visibility,
projection changes, popups and camera events restore the placeholder.

The guarded desktop refreshes `/var/volatile/tmp/a90-projection-status/wide`
every 200 ms while the owner confirms fullscreen geometry, and clears it
on rollback or disconnect. The packaged [reader](../tools/hmi/a90-sidebar-feed.js)
loads the marker only in active Android Auto, rejects timestamps older than
the current HMI epoch, and expires the state after at most 600 ms. The
directory and marker are accessible to the shared `hmi` service account.
The stock `gui-player` has SHA-256
`7bc8c023e19c82a1b3e1f549fc3704b090c5f4e972367c45a7d44005d19cd48c`
and sets WebKit attribute 19 to true at `0x1d314–0x1d31c`, enabling local
file access. [QtWebKit attribute definition](https://github.com/qt/qtwebkit/blob/5.6/Source/WebKit/qt/Api/qwebsettings.h#L48-L72) · [Factory event evidence](ETM_Carlinkit_CL11_CL13_Findings.md#cl13--html5-sidebar-and-decoder-configuration)

The overlay tool accepts the exact stock A90 index and preserves other HTML
entries. Use an offline filesystem copy for further staging:

```bash
python3 -m tools.hmi.stage_a90_sidebar /path/to/stock/HTML5/index.html build/sidebar-overlay
node tests/test_a90_sidebar_hmi.js
```

### B5. Lifecycle & failure qualification  *(offline + bench)*
Offline: profile transitions wide↔small, reselection both directions,
reconnect, failure injection, rollback integration — extend the existing
host/ARM suite. Bench (gated): actual display/touch/CarPlay/camera/
notifications, startup latency, phone negotiation.
**Offline part:** now. **Bench part:** authorization + recovery only.

## Track 2 — deployment (gated)

### D1. Characterize `btld_00001aba`  *(blocked: firmware not on disk)*
Extract the bootloader block from the original firmware and determine
whether it enforces **runtime secure boot / partition re-verification**, or
only flash-time FFC signature. This single fact decides whether the
`LD_PRELOAD` companion (which fits the factory's own mechanism — see the
integrity analysis) has any legitimate deployment path. Characterization
only; no bypass. **Needs:** path to `GIORGIO_L1_19163A.090_000_061.bin`
(SHA `7ef17228…`) or the 14 `ETM_SW_A90_2.7z` volumes.

### D2. Deployment conclusion
- If flash-time-only **and** a legitimate write path exists → a minimal
  one-line `LD_PRELOAD` unit edit deploys the companion.
- Otherwise → fullscreen stays bench/offline; no legitimate flash short of
  OEM signing. Report honestly either way.

## What this plan will not do

Forge or bypass the FFC signature, defeat secure boot, obtain root by
exploit, or write the signed eMMC to run unsigned code. The engineering
track produces a correct, bench-qualified implementation; whether it can
be delivered depends entirely on D1/D2.

## Current companion entry point

The desktop owner receives a measured-frame notice from the registered
worker after wide acknowledgement. It checks screen 0 and surface 30 via
ILM before applying the crop. In the verified A90 ILM library,
`ilm_getScreenResolution` is at `0x4298`. The size event at `0x2950`
stores the width and height at object offsets `0x30` and `0x34`.
The surface getter copies from `0x18`, putting those dimensions at record
offsets `0x18` and `0x1c`. The notice expires after one second
and the owner discards it on profile change or disconnect.

The default `liba90_fullscreen.so.1` build contains the desktop owner.
The stock HIGH application's `/aap/bin/bcm_aap` needs
`libh264streaming.so.0.1`. The stock `hmi_desktop_manager` needs ILM libraries
and has no direct streaming-library dependency. The desktop
companion's build checks that it imports no worker symbols. Build the separate
worker using `tools.native.build_a90_factory_bridge --ipc-libc` with the exact
A90 libc and adjacent libpthread. This build installs a read-only buffer
probe on the factory sink. The observer requires progressive I420, YV12,
NV12 or NV21 and verifies luma and chroma margins. The guarded desktop
starts the local listener and the worker reconnects after a factory
session reset. Actual phone, sink, and sidebar behavior on the unit remain
open.

The software H.264 pipeline exercises the sink probe and pixel-exact crop.
A QEMU check using A90's ARM GStreamer 1.8 libraries accepted a decoded
buffer layout with padded NV12 strides and rejected a changed chroma margin.

The [dual-profile candidate build](A90_Dual_Registration_Experiment.md)
emits the ARM AAP executable separately from the default FFC candidate.

## Historical first-test companion build

`tools/native/Makefile` previously produced a combined
`build/arm/liba90_fullscreen.so.1` (22 KB, ARMv7-a Thumb-2, GLIBC ≤ 2.17).
The following describes that historical build:

    cd tools/native && make

The `.so` is an LD_PRELOAD companion for the desktop manager process.
It interposes 7 symbols (5 GStreamer/GLib + 2 HMI) and auto-triggers
the wide profile when the h264_streaming worker opens admission:

1. `gst_element_link_filtered` → factory bridge attaches on pipeline build
2. `g_async_queue_pop/try_pop/push` → bridge tracks worker queue lifecycle
3. `gst_object_unref` → bridge tracks pipeline destruction
4. `GetEHMessage` → desktop adapter drives ILM owner dispatch
5. `SemaphoreMutexTake` → scoped notification timeout

Auto-wide trigger: on first worker admission, submits a wide reconfigure
ticket (stream caps 1280×720, overlay rect 1280×720); on completion, a
monitor thread applies ILM geometry directly (surface source crops the
120 px margins, layer/surface dest 1280×480 fullscreen).

**First-test limitations:** no rollback on disconnect (stays wide until
reboot), no frame margin proof (uncropped not verified from pixels), no
sidebar suppression, no IPC-based projection owner. These are addressed
in subsequent increments.
