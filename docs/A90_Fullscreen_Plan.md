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
| Sidebar policy | `a90_sidebar_policy.h`, `tools/hmi/a90-sidebar.js` | Desktop decision and factory HTML5 subscriber verified offline. The native-to-HMI publisher and target validation are open. |
| Decoded-frame diagnostic | `a90_pixel_probe.h` | Bench RGB24 reference verify (1280×720). Not a production admission credential. |
| **Decoded-frame margin proof (B1)** | `a90_frame_margin.c`, `a90_fullscreen_admit.h` | **Done.** Proves 1280×720 with exactly 120 uniform letterbox rows top/bottom from the pixels alone; sole constructor of `uncropped`. A failing frame cannot admit the wide crop (host + ARM tested). |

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

A local publisher should read `a90ProjectionSidebar.state()`, call
`a90_owner_sidebar_policy` on the desktop ILM owner thread with the current
surface lifetime and phone selection, then deliver the result in order
through `a90ProjectionSidebar.apply(epoch, policy, remainingMs)`. The
subscriber rejects replies from earlier HMI states, checks factory state
again before hiding the placeholder and sets a timeout of at most one
second on each update. Live publisher transport and factory frame delivery
remain open. [Factory event evidence](ETM_Carlinkit_CL11_CL13_Findings.md#cl13--html5-sidebar-and-decoder-configuration)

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

The companion no longer applies fullscreen geometry on pipeline admission.
The desktop owner expects an acknowledged selection and a decoded frame via
`a90_owner_observe_frame`. The callback measures the margins and uses the
existing ILM session for geometry changes and restoration. The factory frame
delivery and surface lifecycle callbacks still need to be connected and
qualified against the actual A90 runtime.

The default `liba90_fullscreen.so.1` build contains the desktop owner.
The stock HIGH application's `/aap/bin/bcm_aap` needs
`libh264streaming.so.0.1`. The stock `hmi_desktop_manager` needs ILM libraries
and has no direct streaming-library dependency. The desktop
companion's build checks that it imports no worker symbols. The separate
producer still needs decoded-frame delivery to the desktop owner and
qualification with the actual A90 sink.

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
