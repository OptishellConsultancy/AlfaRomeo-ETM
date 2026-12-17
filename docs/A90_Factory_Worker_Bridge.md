# A90 factory worker bridge — offline candidate

Target 090.000.061, original libh264streaming.so.0.1 SHA-256
`a1edeb511d25e474125998753b480d286c7f6997aa9057ecf8a264f140017815`.
This historical increment did not alter bcm_aap or enable dual profile advertisement.
The subsequent [AAP producer gate](A90_AAP_Producer_Gate.md) implements the
producer hooks and records the newer companion build and qualification status.

## Factory boundary evidence and integration

| Original boundary | Action |
|---|---|
| Construction 0xd9e8 | Replace filtered-link import with guarded native attach. Verify the source, parser and caps against exported factory globals; use the factory pipeline and video sink. If attach rejects, call the original import. |
| Worker blocking pop 0xab28 | Register the actual factory queue on first pop after attach. Consume only the exact bridge-owned type-7 ticket pointer; pass all original tickets unmodified to factory dispatch. |
| Shutdown push 0x8bb0 (type 6), join 0x8bf8 | Close admission and reject uncollected acknowledgements before forwarding the original ticket. |
| Startup queue drain 0xc024 | Cancel bridge requests without applying; pass normal tickets to existing cleanup 0xc030–0xc044. |
| Pipeline release 0xaf28 (plus init-error unref paths) | Clear borrowed stream handles and retained caps before passing the release to the stock operation. |

Factory ticket allocation and delete at 0xa568–0xa570 remain unchanged for
types 1–6. The bridge owns its single embedded ticket; it never enters the
factory dispatch tables or C++ delete path. Request ID is independent of
factory progressive ID. Request data remains immutable until physically
removed and completion collected. Queue publication, completion, shutdown
and reset use a native pthread mutex. No lock is held over a blocking pop.
The target ARM mutex is 24 bytes (matches the exported factory ticket
creation mutex size). Reconfiguration remains restricted to a stopped
pipeline and restores the exact factory caps on fallback.

The producer-facing API is nonblocking: submit returns a nonzero request ID
or zero for refusal; take returns pending, applied, rejected or unknown.
Only the future bcm_aap integration may gate playback on a completed
request. A shutdown cancels a pending or uncollected acknowledgement.
If a stale ticket has not physically left its queue, admission remains
closed; it cannot be reused for a new pipeline. The factory startup
drain consumes outstanding tickets without performing reconfiguration.

## ELF candidate and ABI

The generator adds the companion as DT_NEEDED and redirects exactly five
existing undefined imports (unversioned, R_ARM_JUMP_SLOT). The new read-only
LOAD contains the relocated program header table and expanded dynamic
string table. The original code, GOT, relocation tables, export names and
GNU hash are unchanged. No new executable segment is added to the factory
library. The stock file is hash-gated and exact restoration uses the
known original; output is new, not in-place.

The companion ARM build links the three exact recovered GStreamer/GObject
libraries. Its intentional unresolved imports are the verified six factory
globals and five existing factory runtime imports (GLib queue and pthread
mutex operations). The build audits every undefined symbol and the direct
NEEDED set; no toolchain libc stub is a direct dependency. The original
factory already depends on GLib and libpthread; their runtime resolution
of these companion imports is not tested on the target loader. The
companion is not a firmware package.

## Reproduction

Use the hash-verified checkpoints outside Git, GCC/GStreamer host runtime,
Unicorn 2.1.4, pyelftools and Zig 0.15.2.

```sh
python -m tools.native.build_a90_factory_bridge "$ETM_ORIGINAL_STREAM" "$A90_TARGET_LIBS" /tmp/liba90_factory_bridge.so
python -m tools.patching.build_a90_factory_bridge "$ETM_ORIGINAL_STREAM" /tmp/libh264streaming.bridge.so.0.1
# Set ETM_ORIGINAL_AAP, ETM_ORIGINAL_LMC, ETM_ORIGINAL_ILM and ETM_ORIGINAL_STREAM
python -m unittest discover -s tests -v
```

Observed offline results, 2026-12-17: 63 tests passed, zero failures and
zero skips (47 baseline, 11 real GLib/GStreamer bridge tests, 5 ELF tests).
Host fixture provides factory global symbols and normal ticket markers,
not a running stock ETM executable. Wayland overlay is not connected to a
display; fakesink is used for pipeline state transitions. ARM compilation
and import audit passed; static ELF relocation/scope and exact rollback
passed. Observed SHA-256:
- companion: `9546cf99d12273c0db3e55f64c55e2e05fb80445bd455cfe1325a74a48369331`
- factory candidate: `23fd4a9529ee49e88c8e4e4fa43fa6f0b857b355da8eb9115654efb87f52c2db`

## Remaining qualification and implementation

1. Integrate producer at bcm_aap callback 0x160574; establish a bounded
   acknowledgement gate before any Play or first frame, reject invalid
   accepted profiles, prove shutdown and error propagation.
2. Only after producer/worker ordering is qualified, add dual-resolution
   advertisement and validate negotiation independently of decoder output.
3. Integrate ILM geometry (one crop owner only) and confirmed HMI sidebar
   state, including fallback/reselection/exit, small display, CarPlay,
   camera and notification priority.
4. Develop independent ABI-25 Performance Pages telemetry integration.
5. Qualify target loader, actual factory concurrency and decoding on a
   recovery-capable bench; establish supported signed installation and
   recovery. No integrity bypass or target deployment in this work.
