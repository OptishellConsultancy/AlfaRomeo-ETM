# A90 offline runtime dependency closure

Target: A90 090.000.061. This is offline dependency listing, not a launch
of the application or qualification for vehicle use.

## Verified result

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
