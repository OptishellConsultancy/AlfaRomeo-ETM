# A90 accepted-profile producer gate (offline)

Target: exact A90 090.000.061 stock bcm_aap and streaming library. This
increment does not enable dual advertisement or alter geometry ownership,
HMI, CarPlay, firmware packaging or integrity checks. Use both generated
ELFs and the same companion build together; do not install these candidates.

## Execution boundaries

| Stock address | Change |
|---|---|
| 0x160574 | Resolve actual selected vector entry (existing selection probe). Submit profile 1/2, or invalidate on unknown selection. Preserve original callback trace. Return 0 on acknowledgement, -1 otherwise. |
| 0x2b6f64 | Preserve callback result instead of overwriting it with zero. |
| 0x160738 | Check accepted-profile acknowledgement before original playback-start callback and its semaphore notification. |
| 0x160794 | Explicit Play operation; check admission again at forwarding, never independently of the current acknowledgement. |
| 0x166090 / 0x166094 | Redirect common frame/codec-config PushData and preserve its boolean result. The original rejection paths remain. |
| 0x166000 / 0x166034 | Revoke acknowledgement in original start/stop session helpers; replay first instructions. |
| 0x14d548 | Original streaming Stop call now revokes acknowledgement before forwarding. |

The AAP callback submits the same embedded type-7 ticket used by the
factory worker bridge. Only the worker applies stopped-state reconfiguration.
The producer polls for completion using the target GStreamer monotonic clock,
a 500 ms acknowledgement deadline, and existing usleep import (1 ms polling).
The deadline is a decision limit, not a hard real-time bound on mutex
acquisition or GStreamer calls. Timeout, invalid selection, reset and shutdown
revoke authorization; a cancelled queued ticket cannot subsequently apply.
A successfully reselected 800x480 profile restores the exact retained stock
caps object. Rejection does not silently reinterpret a wide phone stream as
800x480. A fresh successful selection is required before forwarding data.

A separate producer mutex serializes admission changes with the original
Play/PushData/Stop calls and shutdown/drain. The worker guard is not held
across normal factory calls that synchronously enqueue a ticket. Existing
types 1–6 remain factory-owned. Factory Stop is always forwarded.

## ELF and native ABI

The new generator, based on the byte-verified stock bcm_aap, redirects the
three existing unversioned R_ARM_JUMP_SLOT imports. The renamed Play entry
takes an explicit operation selector; every original Play call site is
accounted for. The three redirected symbols are zero-value SHN_UNDEF entries.
Although this executable's GNU hash includes undefined entries, those
entries cannot supply definitions; their old hash values remain untouched
so existing definition lookup, bucket layout and index-based relocations
are preserved. This assumption requires target loader qualification.
The companion is explicitly DT_NEEDED; relocated PHDR, hooks and expanded
dynstr are appended in an RX LOAD. Exactly seven original instruction words
change; no registration/advertisement instruction changes. All unrelated
import names, relocation records and defined symbols stay unchanged.

The companion import audit additionally checks the three original factory
streaming exports and usleep. It links against the exact three A90 target
libraries. The factory streaming ELF generator remains unchanged.

## Offline evidence (2026-12-17)

- 74/74 full regression tests, no failures or skips (63 previous + 5
  producer host tests + 6 ARM/ELF tests).
- Host synthetic factory entry points submit normal type-1, 3 and 4
  tickets into real GLib queues. A real GStreamer pipeline and capsfilter
  exercise wide acknowledgement, exact small restoration, timeout, shutdown,
  reset, and pre-acknowledgement rejection.
- Unicorn executes actual ARM callback and control stubs, verifies selectors,
  status, register/stack preservation and rejected Play entry.
- Exact-original static ELF tests verify symbol, relocation, instruction
  scope and rollback.
- Exact-target ARM compile/link and import audit passed.

Candidate hashes (SHA-256):
- bcm_aap: `cee7842a7b9ef0c5db9a31448a9b2659f0f00699318cb759b1b4aeefb4b80321`
- companion: `491d712fac67b2470210004b415d6e2e3d07692dcde6d4f9984dd057ee8055d2`
- factory streaming candidate (unchanged):
  `23fd4a9529ee49e88c8e4e4fa43fa6f0b857b355da8eb9115654efb87f52c2db`

Reproduce with the existing exact firmware inputs, GStreamer host runtime,
Unicorn 2.1.4, pyelftools and Zig 0.15.2:

```sh
python -m tools.native.build_a90_factory_bridge "$ETM_ORIGINAL_STREAM" "$A90_TARGET_LIBS" /tmp/liba90_factory_bridge.so
python -m tools.patching.build_a90_factory_bridge "$ETM_ORIGINAL_STREAM" /tmp/libh264streaming.so.0.1
python -m tools.patching.build_a90_aap_gate "$ETM_ORIGINAL_AAP" /tmp/bcm_aap
# Set ETM_ORIGINAL_AAP, ETM_ORIGINAL_STREAM, ETM_ORIGINAL_LMC, ETM_ORIGINAL_ILM
python -m unittest discover -s tests -v
```

## Qualification boundary

No stock executable or target loader was executed. Actual phone callback
ordering, worker startup, semaphore timing, callback status handling by the
protocol stack, concurrent stock teardown, target decoding, and loader
resolution remain unverified. A refused attach or timeout deliberately
fails closed; this is not evidence that a stock phone will renegotiate
automatically. The original stock image is unchanged. Target qualification
is required before dual advertisement is enabled. No firmware binaries
are committed or deployed.

## Protocol-path qualification increment (2026-12-17)

Static execution trace against the same exact A90 binaries:

- MediaSinkBase::routeMessage at 0x224250 routes message 0x8001
  to handleStart at 0x22451c; 0x224520–0x224534 preserve the result.
- MediaSinkBase::handleStart at 0x224118 calls vtable+0x34 at
  0x224134 (VideoSink::handleMediaConfiguration 0x2b6f50), tests the
  result at 0x224138–0x22413c, and only then invokes playbackStart
  (vtable+0x2c, 0x2b6f6c). Both vtables were read from stock bcm_aap.
- Media Stop at 0x22415c invokes playbackStop (0x2b6f7c ->
  0x160814). That callback invokes h264ClearFrameBuffer, not
  h264StreamingStop. The streaming export creates a type-5 ticket
  at 0x8f50–0x8f68, dispatched at 0xa5e0; the active path sends a
  custom GStreamer event at 0xaf84–0xafb4, not a pipeline NULL transition.
  The separate type-3 Stop path requests NULL at 0xa988–0xa98c.

This exposes a defect in the previous gate: it rejected even an unchanged
profile if the factory pipeline was not NULL. The worker now acknowledges
a validated same-profile request without modifying caps, render rectangle
or pipeline state. Any actual profile change still requires confirmed NULL
state with no pending transition. A different selection during active
playback fails closed; no automatic stop is introduced into factory Media
Stop. The exact 800x480 fallback remains possible when stopped.

New integration fixture maps the actual candidate AAP ELF and newly built
ARM companion LOAD segments and binds companion relocations and the three
AAP import slots by symbol name. It executes the original message routing,
Start handler, stock vtable entries, patched callback, actual ARM native
producer/worker, actual Play callback and common frame helper. The
protobuf parser, trace, semaphore, factory streaming exports, GLib queue,
mutex, clock and GStreamer APIs are synthetic external shims; thread
interleaving is explicit at usleep. The fixture does not execute the
original target loader, the streaming worker executable, target decode or
a phone stack. Host GStreamer tests independently exercise real pipeline
state and caps identity.

Observed: 79 tests passed, zero failures and zero skips (74 baseline,
2 host repeat-Start tests, 3 ARM integrated protocol tests).
Integrated tests cover success ordering (type-7, caps, worker completion,
semaphore, Play, frame), invalid/timeout rejection and late ticket discard,
same-profile active restart, active changed-profile rejection and stopped
fallback. The original AAP and streaming ELF candidates are unchanged.
Rebuilt companion SHA-256:
`b79de3ca00c0536ae2923bdeeec6d996f1e285bdcefdaf94ce7ed6aeca91f93a`.

For the full zero-skip suite, set `A90_TARGET_LIBS` to the directory
containing the three exact target libraries in addition to the four
`ETM_ORIGINAL_*` inputs above. The integration fixture compiles the ARM
companion itself; it does not accept a previously built binary.

Target loader/real scheduling qualification is still pending, and dual
advertisement remains disabled. The recovered checkpoints contain no
target interpreter or complete runtime dependency set, and no recovery-
capable target bench is available in this execution environment.
