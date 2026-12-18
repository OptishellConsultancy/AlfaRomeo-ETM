# A90 deployment integrity analysis (Batch E)

Where the fullscreen-AA companion would have to land on the unit, and
which integrity control gates each option. Offline inspection of the
hash-verified `A90_verified_desktop_geometry_inputs` extraction only. No
integrity bypass is developed or proposed here — this characterizes the
control so Batch E can conclude honestly.

## The engineering vs. deployment split

The fullscreen work (negotiation, ILM geometry controller, desktop
companion with the A1/A2 executable guard) is a **runtime** modification
delivered as an `LD_PRELOAD` companion plus an ILM config. It does not
rewrite factory binaries. So the deployment question is narrow: *can that
companion be placed and loaded through a legitimate path?*

## What the factory layout shows

From `rootfs/ev_fs/etc/systemd/system`:

| Fact | Evidence |
|---|---|
| The HMI binaries run from a **separate eMMC partition** | `HMI_BL_DesktopManager.service`: `ExecStart=/mnt/hmi/bin/hmi_desktop_manager` |
| That partition is mounted **read-only** | `mnt-hmi.mount`: `What=/dev/mmcblk2p3`, `Type=ext4`, `Options=ro,nosuid,nodev,noatime,...` |
| `/mnt/hmi/lib` is in the global loader path | `etc/ld.so.conf.d/hmilibs.conf` → `/mnt/hmi/lib` |
| **The factory already uses `LD_PRELOAD` via editable unit files** | `aap.service`: `Environment=LD_PRELOAD=/usr/lib/librtbal.so.1:/opt/system/lib/libalsadltlogger.so`; `HMI_BL_MDProjection.service`: `Environment=LD_PRELOAD=/usr/lib/librtbal.so.1` |

Two consequences:

1. **Our companion fits the factory's own mechanism exactly.** Deploying it
   is, at minimum, adding one path to a service's `LD_PRELOAD=` line (or
   placing the `.so` in a loader path) — not patching any binary. This is
   the smallest-footprint deployment and matches how the factory loads
   `librtbal`/`libalsadltlogger` today.

2. **But every candidate target file sits in a signed firmware block.**
   - The HMI partition (`mmcblk2p3`, `/mnt/hmi`) is the common HMI image
     `swfl_0000225f` (132,523,008 bytes, SHA-256 `ccfeea0a…`), carried in
     the FFC manifest.
   - The systemd unit files live in the common ext/`ev_fs` root image,
     also an FFC-signed block.
   Changing either changes its block SHA-256 → fails the RSA-2048 manifest
   signature **at flash time**.

## The precise blocker

Legitimate deployment of the fullscreen companion requires **both**:

- (a) a way to write the file (companion `.so`, or the one-line unit edit)
  to the eMMC, and
- (b) that write not be undone or rejected by boot-time verification.

On (a): the HMI partition is mounted `ro`, but a read-only mount is not a
cryptographic control — it is the write path (root on the ETM) that is
gated. **The SGW bypass cable does not provide this**: SGW is a CAN-layer
diagnostic gate; writing eMMC needs code execution / root on the ETM
itself, which is a different control.

On (b): **undetermined from this extraction.** No `dm-verity`, FIT image,
or verified-boot artifact appears in what was extracted — but the extract
is partial (geometry inputs), and the bootloader block `btld_00001aba`
(present in the firmware, not yet extracted) is where any secure-boot /
rootfs re-verification chain would live.

## The one fact that decides viability

Whether a legitimately-obtained root/write path would *suffice*, or is
itself defeated at boot, hinges entirely on **whether `btld_00001aba`
enforces secure boot / partition re-verification at runtime**:

- **If flash-time signature only** (no runtime re-verification): the
  blocker reduces to obtaining a legitimate write/root path. The FFC
  signature would then not gate a runtime companion at all.
- **If runtime secure boot exists**: deployment is gated regardless of how
  files are written, and there is no legitimate path short of OEM signing.

Characterizing `btld_00001aba` (offline, to understand the control — not
to defeat it) is the decisive Batch E step. Until it is done, the honest
status is: **fullscreen AA is engineering-complete-in-progress but has no
confirmed legitimate deployment path.**

## D1 findings — `btld_00001aba` extracted and first-pass characterized

Extracted offline from the verified firmware (`GIORGIO_L1_19163A.090_000_061.bin`,
SHA `7ef17228…`, MD5 `effa07eb…`) via its FFC manifest.

| Fact | Value |
|---|---|
| FFC absolute source offset | `0x166AEAA` |
| Block version | `090_000_049` (bootloader versioned separately from the 061 app) |
| Segments | 4, each 1:1 (uncompressed), target base `0x40000`, span `0xC0000` (786,432 B) |
| Block SHA-256 (source and assembled image) | `349eb65a…` — **matches** the recorded block hash |

First-pass analysis of the assembled image:

- **Not encrypted.** Overall entropy 4.7; per-64 KB 3.5–6.9 over the first
  half, then a near-zero fill tail — raw code/tables, not a ciphertext.
- **No ASCII strings** — no U-Boot/barebox banner, no paths, no crypto-library
  names. Begins with ARM-Thumb-style code and structured (incrementing)
  tables. This is a **low-level loader stage**, not the Linux/U-Boot stage.
- **No `gzip`/`xz`/`FIT`/`uImage`/i.MX-IVT magic** in the scanned header, and
  no `dm-verity`/`mmcblk`/`ubi`/`rootfs`/`verify`/`RSA`/`SHA` artifacts.

**What this does and does not settle.** It does **not** reveal any runtime
re-verification of the rootfs/HMI partitions — but absence of strings in a
low-level stage is not proof of absence. A definitive answer needs:

1. Disassembly of this stage and of the main application boot chain (the
   kernel/FIT and the stage that mounts `mmcblk2p3`), to see whether any
   stage hashes/signature-checks the app partitions at boot; and
2. the SoC secure-boot configuration (e.g. i.MX HAB SRK fuses), which lives
   in mask ROM and efuses — **not** in this firmware image at all, so it
   cannot be determined from these files alone.

**Deployment bottom line, unchanged by D1.** Even if no runtime rootfs
re-verification exists, deploying the companion still requires a *legitimate*
way to write the signed eMMC partitions (root on the ETM). The SGW bypass
does not provide that, and obtaining it by exploit is out of scope. So the
honest status remains: **no confirmed legitimate deployment path for the
fullscreen companion.** D1 narrowed, but did not open, the question.

Artifacts (kept outside Git, with the firmware): `btld_00001aba.img` under
the firmware extraction directory.

## Out of scope

Obtaining root by exploit, remounting/writing the signed eMMC to run
unsigned code, and defeating any secure-boot chain found in the bootloader.
These are integrity bypasses (AGENTS.md). This document stops at
characterizing the control.
