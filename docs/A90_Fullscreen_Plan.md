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
| Sidebar policy | `a90_sidebar_policy.h` | Built. **Not wired** to real HMI foreground/interruption or the placeholder. |
| Decoded-frame diagnostic | `a90_pixel_probe.h` | Bench RGB24 reference verify (1280×720). Not a production admission credential. |

The hard architectural choices are already correct: one crop owner, margins
removed once at the surface source, `uncropped` never inferred from
negotiation or buffer size.

## Track 1 — engineering (offline / bench, progress now)

Ordered by value and by what evidence each needs. "Offline" = host +
QEMU-ARM against verified libraries. "Bench" = needs a recovery-capable
unit (authorization + recovery required by AGENTS.md).

### B1. Decoded-frame margin proof  *(offline; keystone)*
Make `uncropped=1` impossible to set except from an independent frame
measurement. Add `a90_frame_margin.*`: take a captured decoded frame
(plane, stride, dims), confirm 1280×720 with the top/bottom 120 rows as
letterbox margin and the central 1280×480 as content, and emit a
measurement token the observe path requires. Generalizes `a90_pixel_probe`
from the exact synthetic pattern to a margin check. Framed as bench
diagnostic, not a production credential. Host tests for pass, wrong size,
wrong margin, partial/短 buffers.
**Evidence available now:** yes (synthetic frames). **Blocks:** nothing.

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

### B4. Sidebar wiring  *(needs HMI signal evidence)*
Wire `a90_sidebar_policy` to the real HMI foreground + interruption state
and to `androidautoRightPlaceholder` only. Needs the HMI projection/state
signals identified (hmi_bl_mdprojection / desktop manager). Suppress only
on confirmed wide projection; restore on every transition.
**Evidence needed:** HMI state routing (partly in the geometry extract we
hold; confirm). **Risk:** must never touch camera/notifications/other modes.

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

## Immediate next step

B1 (decoded-frame margin proof) — fully offline, unblocked, and the
keystone that makes crop admission depend on a real measurement. In
parallel, D1 as soon as the firmware image is available.
