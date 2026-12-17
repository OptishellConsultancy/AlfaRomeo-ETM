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
