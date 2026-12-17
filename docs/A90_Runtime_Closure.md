# A90 offline runtime dependency closure

Target: A90 090.000.061. This increment prepares loader qualification
without launching the application or enabling any new advertisement.

## Recovery status (2026-12-17)

The existing verified checkpoint contains the original executable and
streaming library plus the three exact native GStreamer/GObject libraries.
It does not contain the target interpreter or full runtime closure.

The original Downloads.7z Library volume inventory contained all 14 volumes.
An attempted fresh transfer timed out. Only 002 and 007 were subsequently
observed on disk, each exactly 471,859,200 bytes. The other twelve were
absent. No archive integrity or extraction result is claimed for this
attempt. The previous verified native-dependency checkpoint remains intact.

The local execution environment cannot install QEMU via its apt command
(no writable package lists or dpkg lock). No exact target loader or
QEMU ARM user-mode executable was available. The loader check itself has
not run.

## New tools and offline evidence

`tools.qualification.audit_a90_runtime`:

- Verifies both candidate ELFs byte-for-byte against existing generators
  using the hash-gated stock A90 inputs.
- Verifies all three known native-library hashes and reruns the companion
  ARM dynamic-import audit.
- Reads ARM ELF DT_NEEDED, DT_SONAME, interpreter, version requirements and
  strong imported/exported symbol names from supplied firmware directories.
- Resolves transitive dependencies by filename or SONAME. Distinct-byte
  duplicate providers are rejected unless an explicit exact file is
  selected. The two integrated candidate libraries and three exact
  native libraries cannot be overridden.
- Does not follow extracted symlinks into the host system. Does not use
  host libraries. A complete stage has a flat lib directory containing
  byte-identical copies under their required names plus the executable
  and hash manifest. No stage is created from an incomplete closure.
- Checks version-definition availability and strong symbol names when
  all dependencies are present. This is a conservative static test,
  not a simulation of actual loader symbol/version resolution.

`tools.qualification.check_a90_loader` verifies the stage bytes and
runs only the recovered interpreter's --list operation under QEMU
with an explicit library path, inhibited cache and sanitized environment.
All listed library locations must match the checked stage. It captures
the actual loader output. It deliberately does not execute bcm_aap's
application entry point. Successful listing would not prove eager/lazy
relocation completeness, real factory scheduling, plugin availability
or decoding. This runner is currently unexecuted; its manifest and
output validation are tested with synthetic fixtures.

Actual partial inventory: **5 resolved providers, 38 known missing,
0 ambiguous providers**. The 5 are the integrated streaming library,
the companion and the three recovered exact target libraries. Further
transitive dependencies can be discovered only after the missing
providers are recovered.

First missing set:
```
ld-linux-armhf.so.3
libBCMSpy.so
libCommonAPI-DBus.so.3
libCommonAPI.so.3
libasound.so.2
libboost_signals.so.1.60.0
libbtl.so
libbtlutil.so
libc.so.6
libcmmstring.so
libcrypto.so.1.0.0
libdl.so.2
libdlt.so.2
libffi.so.6
libgcc_s.so.1
libgdk_pixbuf-2.0.so.0
libgio-2.0.so.0
libglib-2.0.so.0
libgmodule-2.0.so.0
libgstapp-1.0.so.0
libgstbase-1.0.so.0
libgstwayland-1.0.so.0
libhwmap.so.2
liblog.so.0.1
libm.so.6
libnative-runtime-env.so.1
liborc-0.4.so.0
libpcre.so.1
libpthread.so.0
librt.so.1
libsd-watchdog.so.1
libssl.so.1.0.0
libstdc++.so.6
libsystemconfiguration.so.0
libusb-0.1.so.4
libvmostcpp.so.1
libwayland-client.so.0
libz.so.1
```

Observed full regression: 89/89 tests passed, zero failures and zero
skips (79 previous, 10 runtime-audit tests). Actual partial inventory
performed with all three known native-library hashes verified and
existing generators reproduced exact candidate bytes. No proprietary
binary is committed.

## Recover and run locally from the original firmware

Use the already available original Downloads archive or previously
extracted verified A90 090.000.061 firmware. Verify archive integrity,
firmware manifest block hashes, and the known root UBI SHA-256 from
`tools/extraction/extract_root.py` before accepting runtime files.
Use the applicable fs225d application partition and verified rootfs,
adding other exact A90 firmware partitions only if a dependency
requires one. Do not substitute generic Linux or B66 libraries.

Generate the three candidates into a fresh private directory, setting
`ETM_ORIGINAL_AAP`, `ETM_ORIGINAL_STREAM` and `A90_TARGET_LIBS`
as in A90_AAP_Producer_Gate.md. The remaining variables below are the
actual extracted rootfs directory and applicable application partition.

```sh
python -m tools.qualification.audit_a90_runtime \
  --original-aap "$ETM_ORIGINAL_AAP" \
  --original-stream "$ETM_ORIGINAL_STREAM" \
  --target-libs "$A90_TARGET_LIBS" \
  --aap /tmp/a90-candidates/bcm_aap \
  --stream /tmp/a90-candidates/libh264streaming.so.0.1 \
  --companion /tmp/a90-candidates/liba90_factory_bridge.so \
  --tree "$A90_ROOTFS" --tree "$A90_FS225D" \
  --report /tmp/a90-runtime-closure.json \
  --stage /tmp/a90-runtime-stage
```

If the audit reports ambiguities, establish the factory library search
path from the original service startup configuration and use
`--provider NAME=/exact/extracted/path` only with evidence. Do not
choose a provider by its filename or timestamp. The generated manifest
records each selected file's SHA-256. Missing dependencies must be
recovered recursively until the report is complete.

A complete stage may be placed in a private checkpoint ZIP with the
verified root/partition provenance and SHA-256 manifest. Do not add
original or generated firmware binaries to Git. Re-extract the ZIP to
a fresh directory and verify its manifest before using it.

On a Linux host with QEMU ARM user-mode available:

```sh
python -m tools.qualification.check_a90_loader /tmp/a90-runtime-stage \
  --output /tmp/a90-loader-list.json
```

Record the QEMU version, exact interpreter hash, runtime manifest,
loader-list output and result. No vehicle deployment or integrity-check
bypass is required. Dual advertisement remains disabled pending actual
loader and real target ordering qualification.
