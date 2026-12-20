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

## D2 findings — runtime *userspace* integrity (`fisd` / LUPIN FileIntegrityScanner)

Characterizing `btld_00001aba` (D1) addresses only the **boot chain**. A
separate, independent runtime control was found in the root filesystem itself:
a Magneti Marelli file-integrity daemon. This is static evidence from the
hash-verified Poky root extraction (`etm-root-extract/1115420030/ev_fs`,
`ID="poky"` krogoth 2.1.1, ARM EABI5), not a running-target observation.

| Fact | Evidence |
|---|---|
| A daemon scans files against an integrity DB at runtime | `fisd.service`: `BusName=com.magnetimarelli.LUPIN.FileIntegrityScanner`, `ExecStart=/usr/sbin/fisd -s 600 -p 10`, `User=root` |
| It is **enabled** (not dormant) | `fisd.timer` present in `multi-user.target.wants/` |
| The database is **cryptographically signed** | `fisd` links `libcrypto/libssl 1.0.0`; strings `<SignedInfo>`/`<Signature>`/`getSignedInfoDigest`/`checkDigest`/`EVP_PKEY_get1_RSA` — XML-DSig RSA over the DB |
| DB location and size | `/etc/fis/db/00003A.xml`, 837,682 B |
| DB scope | **1,896 records** (1,887 `filetype` + 9 `dirtype`); per-file `<Hash>` is **16 bytes → MD5** |
| What is covered | root (`ev_fs`) partition: `/usr/lib` (590 `.so`, **incl. `libilmControl.so.1.9.1`**), `/usr/bin` (242), `/lib/modules` (700), `/etc/systemd` (**124 unit files**), `/lib/systemd` (53), `/lib/security`, `/usr/sbin`, … |
| What is **not** covered | `/mnt/hmi` (the companion's partition, `mmcblk2p3`) — **0 records**; no `/etc/ld.so.preload` entry; no `/opt` entries in this DB |
| Mismatch handler | every record's `<FisAction>` = `/usr/sbin/default_action` |
| What the handler does | ARM ELF, source `DefaultDTCAction/defaultAction.c`; calls `Dem_SetEventStatus_Env_rpc` on `org.autosar.diagnostics.ddbser.demfw` — raises an **AUTOSAR Dem diagnostic event (a DTC)**. No reboot/wipe/partition-restore path in the binary. |

`kisurecovery` (also present, and referenced from `var.mount`/`home.mount`
`OnFailure=`) is **not** a tamper response — its strings (`SWUpdate Recovery`,
`Session recovery`, `I-Step recovery`) show it recovers *interrupted
SWUpdate sessions*, i.e. flash robustness, not integrity enforcement.

**What D2 settles.** Runtime userspace integrity on the ETM is **soft**: a
covered file whose MD5 no longer matches the signed DB raises a *diagnostic
event*, not a boot block, kill, or restore. The scanner is real and signed
(you cannot add your own file to the DB and re-sign it without the OEM key —
the same RSA wall as the FFC), but its *reaction* does not stop execution.

**What D2 does not settle.** (i) The boot-chain question from D1 (does
`btld_00001aba`/HAB re-verify partitions at boot) is independent and still
open. (ii) The `/etc/fis/db` symlinks `db11 → /opt/fis/db` and
`kisu → /opt/fisdb` point at partitions **not in this extraction**; a second
DB covering other paths cannot be excluded. (iii) What consumes the Dem DTC
(telematics report, warning lamp, dealer-readable code) is unknown.

**Deployment consequence (refines, does not overturn, the bottom line).**
- A companion placed on **`/mnt/hmi`** and loaded without editing any
  FIS-covered root file is **not detected** by the primary DB.
- Editing a **root-partition** systemd unit (e.g. an `aap.service`
  `LD_PRELOAD=` line) *is* covered (124 `/etc/systemd` entries) → it would
  raise a diagnostic DTC on the next scan, though not block execution.
- The hard gate therefore remains purely at **install time** (FFC RSA
  signature, and possibly HAB/bootloader). Runtime integrity is soft and
  partition-scoped. Writing the eMMC still requires a legitimate write path
  (root on the ETM, or physical eMMC access on the owner's own unit); D2
  does not provide one and none is developed here.

## D3 findings — boot-chain re-verification (2026-12-20)

This resolves the question D1 left open and D2 flagged as independent: **does
the boot chain re-verify the rootfs/HMI/data partitions at startup, or is
cryptographic verification only enforced at FLASH time?** Static evidence from
the verified firmware (`GIORGIO_L1_19163A.090_000_061.bin`, SHA `7ef17228…`).
The FFC container holds **21 blocks**; the boot chain was isolated and the
kernel images parsed at the device-tree level.

**Verdict: FLASH-TIME-ONLY for the application partitions.** No boot-time
signature or hash check gates the rootfs, HMI (`mmcblk2p3`) or data partitions.
The only cryptographic seal on their *content* is the FFC RSA-2048 signature at
install time (fact A10 / FlashingHmi). The boot chain authenticates the
*bootloader* (HAB), not the partitions a runtime companion would touch.

| Fact | Evidence |
|---|---|
| The production kernel ships as a **U-Boot FIT** image | block `swfl_0000246d` (3,236,759 B, SHA `a4acde6d…`, target `0x3000000`): FDT magic `d00dfeed` at offset 0; `/images/kernel@1` = `Linux-4.1.15 i.MX6`, 2,953,000 B |
| That FIT is **unsigned and unhashed** | FDT strings block is 97 B; the *only* property names are `description, #address-cells, data, type, arch, os, compression, load, entry, default, kernel, fdt, timestamp`. **No `signature`, `hash`, `algo`, `value`, `key-name-hint`, `hashed-nodes`, `required` or `sign-images` anywhere.** |
| `/configurations` carry no verification | `conf@1…@5` (per panel: i.MX6QP/DP/DL × 1280×480 / 800×480) contain only `description`, `kernel`, `fdt` — **no `signature@1` subnode**. `/images/*` contain no `hash@1` subnode. |
| The second (factory/EOL) kernel is likewise unsigned | block `swfl_0000246b` (18,511,259 B, SHA `8b24fc40…`, target `0x3800000`): same minimal FIT schema, verified-boot property names **NONE**; description `EOL image using Linux kernel fdt-based` |
| Kernel cmdline carries **no verity / no root-hash** | FIT/DTB `/chosen` bootargs seen: `noinitrd console=ttymxc0,115200` (prod) / `console=ttymxc3,115200` (EOL). No `dm-verity`, `dm=`, `verity`, `ima_appraise`, or root-hash parameter. |
| Rootfs mounts plainly (corroborates) | D2: `/etc/fstab` `/dev/root / auto defaults`; no `veritysetup`/`cryptsetup`/`veritytab`, no IMA/EVM policy. |

**The logical lock.** U-Boot verified boot (`CONFIG_FIT_SIGNATURE`) can only
authenticate a FIT that *contains* signature nodes, and only *rejects* an
unsigned image when signatures are mandatory. The factory ships this
unsigned, unhashed FIT **and the unit boots it** — so FIT authentication is
not mandatory in this U-Boot, and the kernel→rootfs handoff is not gated by a
signature the kernel would then enforce (there is no verity root-hash to
enforce, and no IMA policy to appraise).

**What D3 settles.** A directly-written eMMC (rootfs `ev_fs`, HMI `/mnt/hmi`,
or data) **would boot** a modified partition — nothing in the boot chain
re-checks partition content cryptographically. The companion's target,
`/mnt/hmi`, is gated by *neither* a boot-time check (D3) *nor* the runtime FIS
DB (D2). The entire cryptographic wall is at install time (FFC RSA).

**What D3 does NOT settle (honest limits).**
- U-Boot proper (blocks `swfl_0000245b…00002250`, targets `0x4000–0x340000`)
  is stored in an **unrecognised/compressed container** (`compression=UNKNOWN`,
  no ASCII strings) and was **not** disassembled. The non-enforcement
  conclusion is a *logical* inference from the unsigned factory FIT, not a
  reading of U-Boot's verify path. Decompressing/analysing U-Boot would
  upgrade this from inference to direct evidence.
- The i.MX **HAB** state (SRK fuses) lives in SoC efuses, not in this image,
  and can only be read from the physical unit. HAB authenticates the
  bootloader, not the app partitions, so it does not change the verdict — but
  it is not *confirmed* from these files.
- This is **static** firmware evidence, not a running-target observation.
- D2's open item (a possible second FIS DB on `/opt/fis/db` / `/opt/fisdb`,
  partitions not extracted) is unchanged.

**Combined bottom line (D1+D2+D3).** The ETM's integrity model is: **hard
cryptographic gate at FLASH time** (FFC RSA, enforced — A10), **soft
diagnostic-only monitoring at runtime** (fisd, root partition, DTC — D2), and
**no boot-time partition re-verification** (D3). Consequently the firmware
companion is blocked only by the *install* path. A legitimate way to write the
owner's own eMMC (physical access, or ISP/in-system pads — unverified whether
this board exposes them) would place and run the companion without defeating
any signature. Forging the FFC/HAB signature, patching the bootloader to skip
a check, or exploiting a verification flaw remain out of scope (AGENTS.md) and
are **not** required by this finding.

Artifacts (kept outside Git, under the firmware extraction dir / WSL
`~/d3-bootchain/`): extracted FIT blocks `10_swfl_0000246d.bin`
(`a4acde6d…`), `11_swfl_0000246b.bin` (`8b24fc40…`), and the boot-chain
blocks `01_btld_00001aba.bin` (`349eb65a…`, matches A-fact) and
`02–09_swfl_*`.

## D4 findings — a *second* signature layer: per-SWE RSA-1024 partition trailers (2026-12-20)

Discovered while building the offline repack pipeline (`tools/extraction/ffc_repack.py`).
The container-wide RSA-2048 XML-DSig (A10) is **not the only** authenticating
signature in the FFC. Each flashable partition ("SWE" — software entity) carries
its **own** signature in a binary trailer, verified by a **different** AandS
operation. Static evidence from the verified firmware and the extracted rootfs
(`~/etm-root-extract/.../ev_fs`).

**The trailer.** 12 of the 21 blocks end in a 396-byte `BINARY-SEGMENT` whose
target is `0x…FFE00` (e.g. HMI block `swfl_0000225f` → `0x737FFE00`). Decoded
layout (big-endian):

| Offset | Bytes | Meaning |
|---|---|---|
| `0x00` | `07`/`08` | entity type (`flsl`/`swfl`) |
| `0x01`–`0x04` | e.g. `0000225F` | block-id number |
| `0x05`–`0x07` | `5A 00 3D` | constant marker |
| `0x08`–`0x0B` | `00 00 00 20` | field (algo/len id) |
| `0x0C`–`0x8B` | 128 bytes, high-entropy | **RSA-1024 signature** |
| `0x8C`–… | `03 "HMI"` | length-prefixed SWE label, then zero pad |

The 128-byte field is **not** `SHA-256(payload)`, `SHA-256(decompressed)`, the
block `FW-CHECKSUM`, nor any chunked/merkle hash of the partition that was tried
— consistent with a signature, not a content hash.

**Why RSA-1024, and what verifies it.** `/usr/sbin/sig-verify` (ARM ELF) states
its contract in plain strings:

```
Use: sig-verify <hash> <signature>
<hash> must be 16 bytes MD5 or 20 bytes SHA1
<signature> must be 128 bytes long
```

and links `N9CPxyAandS19CVerifySweSignatureE` + `N9CPxyAandS13CCheckSigSha1E`. A
128-byte signature over a 16/20-byte digest is **RSA-1024**. The AandS security
API therefore exposes three distinct operations, two of which are separate from
the container check:

| AandS op | Role | Reproducible offline? |
|---|---|---|
| `CVerifyPKCS1Signature` | container RSA-2048 XML-DSig | only with FCA key — **enforced** (A10) |
| `CVerifySweSignature` | **per-SWE RSA-1024**, trailer | only with a per-SWE key |
| `CCheckSigSha1` / `CCheckSigDigest` | digest check feeding the above | n/a (hash) |

**Where it runs.** In the Linux rootfs only the **client proxies** exist
(`CPxyAandS` = *CPxy* = CommonAPI proxy); `FlashingHmi` and `sig-verify` both
link them. The real AandS service is reached over VMOST/MOST —
`libvmostpluginimc` forwards registrations to the **FADO side** (the secured
companion node). **No SWE/AandS trust-anchor key is present in the rootfs**
(only SSH host keys and the standard CA bundle). So both the container and
per-SWE verifications execute on a secured processor whose code and keys are
**not in this image**.

**What D4 settles.** There are **two** key-gated signatures, not one. A modified
partition invalidates (a) the container RSA-2048 *and* (b) that partition's
RSA-1024 SWE trailer signature. "If we had the FCA container key" is therefore
**not sufficient on its own** for the USB-FFC path — the per-SWE signature is a
second, independent barrier.

**What D4 does NOT settle (honest limits).**
- Whether `CVerifySweSignature` is actually **invoked as a flash-gating step**
  (per block) during a USB update, or is a residual/diagnostic capability, is
  **unproven**: the deciding logic lives on the secured FADO/VMOST node, not in
  the extracted rootfs. The container check *is* confirmed gating (A10); the
  per-SWE check's enforcement is not.
- The exact bytes the SWE signature covers (compressed payload vs decompressed
  partition; MD5 vs SHA-1) could not be pinned, because verifying it needs the
  OEM public key, which is on that secured node. So the trailer is **left
  unchanged** by the repack and flagged, not recomputed.

**Interaction with D3.** D4 concerns the **install (USB-FFC)** path only. The
direct-eMMC route (D3) writes partition content without going through
`FlashingHmi`/AandS at all, so it is gated by **neither** signature — D4 does
not change the D3 conclusion, it reinforces why the install path is the harder
one.

## Out of scope

Obtaining root by exploit, remounting/writing the signed eMMC to run
unsigned code, and defeating any secure-boot chain found in the bootloader.
These are integrity bypasses (AGENTS.md). This document stops at
characterizing the control.
