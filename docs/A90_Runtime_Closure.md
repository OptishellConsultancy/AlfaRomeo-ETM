# A90 offline runtime dependency closure

Target: A90 090.000.061. This is offline loader and isolated runtime qualification, not a launch
of the application or qualification for vehicle use.

## Stage 1 eager relocation and isolated runtime qualification

On QEMU ARM 8.2.2 (Cortex-A9) the exact A90 glibc interpreter honors
`LD_TRACE_LOADED_OBJECTS=1` with `LD_WARN=1` and `LD_BIND_NOW=1` as an
eager relocation check: a control run without the last two variables showed
version queries but no relocation passes or bindings; the eager run emitted
both. This is the loader's diagnostic path, not a transfer to the application
entry point. Direct `--list` still has the mapping collision described above.

The checker verifies the exact staged provider listing, all eager relocation
passes (except the already self-relocated interpreter), every ELF-required
version query and all 17 candidate/companion symbol bindings in both directions.
It rejects unexpected diagnostics, including undefined symbols, even when
the loader returns zero. The rebuilt Stage 1 base stage covered 52 providers,
273 version checks and 17,679 distinct consumer/provider/symbol bindings.
With factory preloads, it covered 54 providers, 278 version checks and 17,709
bindings. These are counts of distinct trace records, not relocation slots.

```sh
python -m tools.qualification.check_a90_loader "$CHECKPOINT/stage" \
  --relocate --output eager-base.json
python -m tools.qualification.check_a90_loader "$CHECKPOINT/stage" \
  --relocate --factory-preloads "$CHECKPOINT/factory-preloads" --output eager-factory.json
```

[The isolated ARM integration fixture](../tests/test_a90_arm_protocol_integration.py)
maps the actual candidate executable, streaming DSO and rebuilt companion
under Unicorn. With `A90_RUNTIME_STAGE` set it verifies the staged hashes and
uses the staged bytes. It runs the AAP Start routing and callbacks, companion
producer/consumer logic, and the stock streaming BL/PLT instructions for
filtered link (0xd9e8), worker pop (0xab28), shutdown push (0x8bb0), startup
drain (0xc024) and pipeline release (0xaf28). It also runs original ticket
cleanup instructions at 0xa558 through 0xa570. This is instruction-level
qualification of those paths, not a run of the full unmodified factory
worker loop or a replay of systemd startup.

The fixture supplies synthetic protobuf fields, AAP object instances and
factory globals, plus stand-ins for protocol tracing/logging, semaphore,
GLib queues, pthread mutexes, a deterministic GStreamer monotonic clock and
scheduler, GStreamer elements/state/caps/overlay operations, streaming
Play/PushData/Stop/Clear exports, and C++ ticket deallocation. It enables
the guest VFP/NEON state that Linux normally provides. There is no phone
stack, systemd/D-Bus/MOST service session, Wayland/Weston endpoint or VPU/IPU
device in this harness. Existing host tests use real GLib/GStreamer where
applicable, separately from the instruction-level fixture.

Observed: before the worker's first pop, Start and frames are rejected;
with the worker ready, wide caps are applied before acknowledgement,
semaphore and Play. A real profile change rejects active or pending pipeline
states; repeated Start with the applied profile preserves state. Timeout
does not permit frame forwarding. Shutdown cancels pending acknowledgement
and preserves legacy type-6 cleanup; fallback to stopped 800x480 reuses the
exact original caps object. Before the fix, a worker scheduled at exactly
500 ms applied wide caps even though the producer rejected Start. The
producer and worker now check the same publication-time deadline; the worker
rejects an expired queued request before dispatch. This is not a hard
real-time bound on native operations that started before the deadline.

The audited ARM companion was rebuilt against the exact A90 libraries.
The AAP and streaming candidates are unchanged. The full suite passed
**107 tests (98 baseline plus 9), zero failures, errors or skips**.
In addition to the prior test environment, set `A90_RUNTIME_STAGE` to the
verified rebuilt stage to exercise those exact candidate bytes in Unicorn.

No supported recovery-capable A90 bench or live factory service stack was
available. Normal startup beyond the loader trace, constructors, dynamically
loaded plugins, actual thread scheduling, phone negotiation, decoding and
display behavior remain unverified. Dual-resolution advertisement remains
disabled; this is not a fully qualified or deployable candidate.

## Prior Stage 1 dependency listing checkpoint

The private Stage 1 runtime checkpoint uses the three hash-verified
ELFs supplied in A90_Stage1_Offline_Test_Candidate.zip. The AAP and
streaming candidates reproduce byte-for-byte from the stock inputs.
The exact shipped ARM companion passed its ABI and dynamic-import audit.
The applicable LOW application partition (fs225d) and root UBI supplied
the remaining files. The original 14-part archive passed integrity
testing, and all 21 original firmware manifest block hashes matched.

The recursive audit resolved **52 providers**, with no missing or ambiguous
providers or static symbol/version errors. The two AAP service preloads add
two providers; no new recursive dependency was required. The exact A90
interpreter (/lib/ld-2.23.so, installed as /lib/ld-linux-armhf.so.3) has
SHA-256 `679136f35a8bb3202782e77b6a9b478d638b10cd250c591a48c32a4833bfbfa4`.

QEMU ARM user-mode 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20), Cortex-A9, listed
all 52 base providers and all 54 with the factory preloads using the
candidate's normal PT_INTERP mapping. The complete regression suite
passed **98 tests**, with no failures, errors or skips (89 baseline plus
9 loader regressions).

## Why direct invocation fails

In direct `--list` mode, QEMU maps the loader's RX PT_LOAD at guest
`0x00400000–0x00420000`. The loader maps the candidate's appended RX
PT_LOAD with `MAP_FIXED` at `0x00360000` for `0xD9000` bytes, replacing
that already mapped loader segment. The fault is `SIGILL` at guest PC
`0x00419b48`. At that VA, the loader file's instruction bytes
(`1e ff 2f e1`, ARM `bx lr`, file offset `0x19b48`) have been replaced
by the candidate's dynamic string bytes (`45 76 00 5f`, file offset
`0x409b48`). This is guest address-space overlap before library listing,
not a missing provider or an unsupported CPU instruction in the stock
loader. The raw traces and ELF program headers are in the private ZIP.

With normal PT_INTERP startup, QEMU maps the candidate first and maps the
interpreter elsewhere. Guest `LD_TRACE_LOADED_OBJECTS=1` makes the exact
A90 interpreter list providers and exit before transferring control to the
application. This is the default checker mode. It is not a fallback from
a failed direct check. Direct mode remains available for diagnosis and
returns failure for this candidate; no failed run is promoted to a pass.

## Reproduce from verified inputs

Use the original A90 archives or pre-extracted, hash-verified firmware.
Verify the original manifest and the root image against
[the pinned extractor](../tools/extraction/extract_root.py). Do not
substitute B66 or generic Linux libraries. The [producer gate build
notes](A90_AAP_Producer_Gate.md) identify the exact stock files and build
commands. The audit checks the integrated ELF bytes against the exact
stock generators, hashes the three native libraries, and audits the
companion's imports.

```sh
python -m tools.qualification.audit_a90_runtime \
  --original-aap "$ETM_ORIGINAL_AAP" --original-stream "$ETM_ORIGINAL_STREAM" \
  --target-libs "$A90_TARGET_LIBS" --aap "$CANDIDATES/bcm_aap" \
  --stream "$CANDIDATES/libh264streaming.so.0.1" \
  --companion "$CANDIDATES/liba90_factory_bridge.so" \
  --tree "$A90_ROOTFS" --tree "$A90_FS225D" \
  --report audit.json --stage stage
```

If distinct providers conflict, establish the stock search paths from verified
service and library configuration before using `--provider NAME=PATH`. This
closure did not require overrides. For the completed private checkpoint,
extract into a fresh directory and verify `sha256sum --strict -c SHA256SUMS.txt`
before running the following from the repository root with its Python
environment and QEMU ARM user-mode:

```sh
python -m tools.qualification.check_a90_loader "$CHECKPOINT/stage" \
  --output loader-base.json
python -m tools.qualification.check_a90_loader "$CHECKPOINT/stage" \
  --factory-preloads "$CHECKPOINT/factory-preloads" --output loader-factory.json
python -m tools.qualification.check_a90_loader "$CHECKPOINT/stage" \
  --mode direct --output loader-direct.json    # Expected failure on this candidate
```

The checker verifies every staged SHA-256, the exact loader identity and
the ELF's PT_INTERP. It requires each listed provider to match its exact
stage path. The factory overlay is verified against its manifest and
its ELF dependency edges, then combined with the base in a private
temporary stage without changing either input. Guest library settings
are explicit; host LD/QEMU environment overrides are not inherited.
Direct mode inhibits the loader cache; PT_INTERP mode does not pass
that flag and rejects any out-of-stage result. Nonzero exit status,
stderr diagnostics, timeout, malformed listings, missing libraries and
unexpected paths fail the check. The JSON captures the invoked command
and result, including failures; an existing output is not overwritten.

Run `python -m unittest discover -s tests -v` with the four
`ETM_ORIGINAL_*` input variables and `A90_TARGET_LIBS` set as in the
producer gate notes to reproduce the zero-skip run.

## Qualification limits

Neither a passing listing nor the static audit establishes eager/lazy
relocation completeness, constructors, application execution, runtime
plugin availability, real factory scheduling, phone negotiation,
decoding, compositor output or vehicle behavior. No firmware deployment
or integrity bypass was performed; dual-resolution advertisement remains
disabled.
