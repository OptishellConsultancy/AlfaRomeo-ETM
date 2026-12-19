# A90 fullscreen companion — offline build & verification workflow

One reproducible pipeline that ties together companion build, FFC container
handling, partition reconstruction, and verification. Everything here is
**offline** and stops at the OEM signing gate (see
[A90_FFC_Patch_Feasibility.md](A90_FFC_Patch_Feasibility.md)). No step flashes a
vehicle, and no step forges or bypasses a signature. An offline candidate
produced by this workflow is **bench-only** and must never be represented as an
installable release.

## Verification vocabulary (used consistently below and in all docs)

| Term | Meaning | Done? |
|------|---------|-------|
| **Static analysis** | Reading/ disassembling binaries and manifests, recomputing hashes/checksums offline | **Yes** — extensively |
| **Host test** | Running the companion logic on the x86-64 dev host (native interposition harness, pytest) | **Yes** — 128 passed |
| **ARM emulation** | Running ARM artifacts under `qemu-arm` on the host | **Partial** — loader/`.so` load checks only |
| **Physical bench test** | Running on real ETM hardware off-vehicle | **No** — requires the unit on a bench |
| **Vehicle runtime** | Running installed in the car | **No** — gated on signing + recovery |

Do not describe any artifact as "bench-verified" or "vehicle-verified" until the
corresponding row is actually done.

## Stage 0 — Prerequisites (WSL Ubuntu)

```
sudo apt install gcc-arm-linux-gnueabihf qemu-user e2fsprogs
python3 -m venv ~/.venvs/etm && . ~/.venvs/etm/bin/activate
pip install lxml pyelftools cffi unicorn ubi_reader pytest
```

Reference firmware (kept immutable, outside Git): `D:\Firmware\ETM\` (A90) and
`D:\Firmware\ETM\M90\`. Hashes in the evidence ledger below.

## Stage 1 — Build the companion (self-contained, reproducible)

```
make -C tools/native            # -> build/arm/liba90_fullscreen.so.1
make -C tools/native symbols    # list interposition + diagnostic exports
```

Output: ARMv7-a Thumb-2 hard-float shared object, GLIBC ≤ 2.17, built with
`-DA90_INTERPOSE`. Target libraries (GStreamer, GLib, ILM, factory) are resolved
at load time via `RTLD_NEXT`, not linked.

## Stage 2 — FFC container handling (reusable, A90 + M90)

`tools/extraction/ffc_container.py` parses any `MM-SIGNED-FFC` manifest and
provides:

```
# Recompute every non-crypto integrity field and compare to the manifest:
python -I tools/extraction/ffc_container.py verify  ETM_FFC.xml <firmware.bin>

# Split the image into per-segment files:
python -I tools/extraction/ffc_container.py extract  ETM_FFC.xml <bin> <outdir>

# Rebuild the image from per-segment files (lossless; prints SHA-256):
python -I tools/extraction/ffc_container.py reassemble ETM_FFC.xml <segdir> <out.bin>
```

Integrity layers it reproduces **without secrets**:

- per-segment 16-bit `<CHECKSUM>` = **CRC-16/ARC** of the segment source bytes;
- per-block `<FW-CHECKSUM>` = **SHA-256** of the block's concatenated source;
- `<ContainerDigest>` = **SHA-256** of the whole `.bin`.

The container-wide RSA-2048 XML-DSig `<ds:SignatureValue>` is **not** generated
here — that is the signing gate (Stage 5). A round-trip `extract` →
`reassemble` reproduces the reference `.bin` byte-for-byte (digest match), which
is the prerequisite for any faithful content modification.

## Stage 3 — Partition reconstruction (needs the proprietary baseline)

The companion is delivered inside two partition payloads of the FFC image. This
stage requires the baseline partition images extracted from the reference
firmware, which are proprietary and stay outside Git.

1. **HMI partition** (`swfl_0000225f`, mounted at `/mnt/hmi`): add the companion
   to the library path. Verified mechanism (offline, via `debugfs`):
   ```
   debugfs -w -R "rm /lib/liba90_fullscreen.so.1" hmi.ext4   # if replacing
   printf 'write %s /lib/liba90_fullscreen.so.1\nquit\n' build/arm/liba90_fullscreen.so.1 \
     | debugfs -w hmi.ext4
   debugfs -R "ls -l /lib" hmi.ext4 | grep liba90_fullscreen   # confirm present
   ```
2. **Root `ev_fs`**: wire `LD_PRELOAD` into the desktop-manager unit. The unit
   `etc/systemd/system/HMI_BL_DesktopManager.service` runs
   `/mnt/hmi/bin/hmi_desktop_manager` (`Type=notify`, `WatchdogSec=10`,
   `EnvironmentFile=/etc/environ/weston.ini`). `LD_PRELOAD` is already an
   established pattern in sibling units (GenKit, NavKit, …), so adding
   `Environment=LD_PRELOAD=/lib/liba90_fullscreen.so.1` to `[Service]` is
   in-pattern. Because it is an `LD_PRELOAD`, the companion must not delay
   `sd_notify` readiness or the 10 s watchdog — the constructor spawns its
   monitor detached and returns immediately (see `tools/native/a90_companion.c`).
   After editing, rebuild the UBI volume with the generated
   `create_ubi_img-*.sh` (`mkfs.ubifs` + `ubinize`).

> Reconciliation note: the exact target rootfs layout (ext4 vs the UBIFS
> `ev_fs`, and whether `/lib` or `/mnt/hmi/lib` is the companion's home) must be
> confirmed against the live unit before trusting a reconstructed image. Treat
> the commands above as the verified *method*; the precise paths are a static
> deduction, not a bench-confirmed fact.

## Stage 4 — Repackage the FFC container

Rebuild the manifest and `.bin` so every **non-cryptographic** field is correct
for the modified payload:

1. Recompute each touched segment's CRC-16/ARC and write it to `<CHECKSUM>`.
2. Recompute each touched block's SHA-256 and write it to `<FW-CHECKSUM>`.
3. Recompute `<ContainerDigest><CDValue>` over the rebuilt `.bin`.
4. Recompute the XML-DSig `<ds:Reference>` `<ds:DigestValue>` (remove the
   `<ds:Signature>` preserving its tail, inclusive-c14n, SHA-256).

The pipeline **stops here**. The `<ds:SignatureValue>` is left for Stage 5.

## Stage 5 — Signing gate (the honest stop)

The container is sealed by RSA-2048 (256-byte `<ds:SignatureValue>`, key held
by the OEM, not embedded). The on-device updater **enforces** it (disassembly of
`FlashingHmi::OnSignatureResult` — see feasibility doc fact A10). Therefore:

- Offline validation may use **self-generated test keys**, with the output
  clearly labelled bench-only.
- Producing an **installable** release requires a legitimate OEM/dealer signing
  route. Forging the signature, using an unauthorized key, or relying on a
  verification flaw are all out of bounds (AGENTS.md) and are not pursued.

## Stage 6 — Verification

```
python -m pytest tests/ -q                                   # host tests
python -I tools/extraction/ffc_container.py verify <xml> <bin>   # reference integrity
make -C tools/native symbols                                 # interposition exports
python tools/qualification/check_a90_loader.py ...           # loader/guard checks
```

## Evidence ledger (verified this effort)

| Item | Value |
|------|-------|
| A90 `.bin` SHA-256 | `7ef17228839bbe31250a5f2c29ae05afd4d43844da1d1274b9dfd65b3f5012bb` |
| A90 `.bin` MD5 | `effa07eb…` ; size 1,479,547,218 |
| A90 `ETM_FFC.xml` SHA-256 | `bf0aa9b696de81fc064fecbabfead9e091fe6c0ac69383eb61c7ffc4b589ce13` |
| A90 FFC verify | 82/82 segment CRC-16/ARC, 21/21 block SHA-256, container digest ✔, sig 256 B, no KeyInfo |
| M90 `.bin` | `U2_19425A.002_010_041.bin`, size 1,352,693,474 |
| M90 FFC verify | 88/88 segment CRC-16/ARC, 22/22 block SHA-256, container digest ✔, sig 256 B, no KeyInfo |
| FFC round-trip | `extract`→`reassemble` reproduces A90 `.bin` (`7ef17228…`) byte-identically |
| Updater | `usr/bin/FlashingHmi` SHA-256 `f8705a84a78adb936c3d9fa27890189883f305a8f515a04c9d43d425a813be22` |
| Signature enforcement | `OnSignatureResult(bool)` @0x2fcc0: valid→`RunStateMachine(3)`, invalid→`RunStateMachine(0)` (no flash) |
| Host test suite | 128 passed, 28 skipped, 38 subtests, 0 failures |
| Companion | `liba90_fullscreen.so.1`, ARMv7-a Thumb-2, GLIBC ≤ 2.17 |

## What remains (and what blocks it)

- **Physical bench / vehicle verification of the companion** — blocked on
  hardware access; not performed. All companion evidence to date is static +
  host-test.
- **Installable release** — blocked on legitimate OEM signing (Stage 5).
- Everything else in this workflow (build, FFC handling, offline repackaging up
  to the signature, verification) is complete and reproducible offline.
