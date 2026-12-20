# A90 physical deployment & recovery runbook

Specialist-ready procedure for installing the fullscreen-AA companion
(`liba90_fullscreen.so.1`) onto an owner's own A90 ETM by direct eMMC
access, and recovering if anything goes wrong.

**Status of this document.** The deployment *mechanism* below is derived
from static analysis of the owner's own firmware and is internally
consistent, but the companion has only been **build-verified (ARM) and
host-tested (x86-64 interposition)** — it has **not** been run on the
target. First on-target execution happens at step 7; treat everything
until a confirmed boot as a plan, not a proven result.

**What this is not.** No cryptographic signature is forged, defeated, or
bypassed anywhere in this procedure. The factory FFC RSA-2048 signature
gates the *USB installer path*, which this procedure does not use — the
eMMC is written directly, as the owner editing their own storage. The
factory authentication mechanisms are left intact. This is consistent with
AGENTS.md: no third-party signature is defeated and no unauthorized key is
used.

---

## 1. Why a direct eMMC write is the route (evidence this rests on)

| Control | Finding | Consequence | Where proven |
|---|---|---|---|
| Install-time FFC signature | RSA-2048, enforced by `FlashingHmi` on-device | USB patch impossible without OEM key — **not used here** | `A90_FFC_Patch_Feasibility.md` A10/B4 |
| Boot-time re-verification | **None** (flash-time-only): kernel FIT unsigned/unhashed, no dm-verity/IMA/root-hash | A directly-written partition **boots unmodified-check** | `A90_Deployment_Integrity_Analysis.md` **D3** |
| Runtime integrity (`fisd`) | Soft: MD5 vs signed DB → raises a diagnostic **DTC** only; covers root partition, **not** `/mnt/hmi` | A companion on `/mnt/hmi` is **not scanned**; no block/brick | `A90_Deployment_Integrity_Analysis.md` **D2** |

Net: files written to `/mnt/hmi` run at boot, are not scanned by `fisd`,
and are not re-verified by the loader. The only obstacle is physical
one-time write access to the eMMC.

---

## 2. eMMC partition map (`/dev/mmcblk2`, from the `.mount` units)

| Partition | Mount | FS | Options | Role |
|---|---|---|---|---|
| `mmcblk2p1` | `/var` | ext4 | `rw` | persistent writable |
| `mmcblk2p2` | `/home` | ext4 | `ro` | — |
| **`mmcblk2p3`** | **`/mnt/hmi`** | **ext4** | **`ro`** | **HMI binaries + `/mnt/hmi/lib` — TARGET** |
| `mmcblk2p5` | `/mnt/tuners_fw` | ext4 | `ro` | — |
| `mmcblk2p6` | `/mnt/speech` | ext4 | `ro` | — |
| `mmcblk2p9` | `/mnt/data/user_manual` | ext4 | `ro` | — |
| `mmcblk2p10` | `/mnt/data/nav` | ext4 | `ro` | — |
| `p7`/`p8` | — | — | — | aufs / sw_update areas (referenced by `earlystarter`) |
| root (`/`) | `/` | — | aufs base | holds `/etc`; mounted by `earlystarter` before systemd |
| `ubi1:storagefs` | `/storage` | ubifs | `ro` | NAND (separate from eMMC) |

`ro` here is only a *mount flag*; editing the partition image off-chip is
unrestricted. The target is **`mmcblk2p3`** (`/mnt/hmi`), a plain ext4
partition.

---

## 3. The change set (minimal)

The companion interposes GStreamer + HMI symbols inside one process. Its
identity guard checks `SHA-256(/proc/self/exe)` and **only activates in
the pinned target**:

- Pinned target: **`hmi_desktop_manager`**, SHA-256
  `781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74`
  (a second target hash `80cd27f7…` is also pinned; confirm which binary
  it is before relying on it — the desktop-manager path below is the
  confirmed one).
- Off-target, the guard returns early (no effect) — so an over-broad
  `LD_PRELOAD` is self-limiting.

Companion artifact to install:

| File | Value |
|---|---|
| Name (SONAME) | `liba90_fullscreen.so.1` |
| Arch | ELF 32-bit ARM EABI5, hard-float |
| `NEEDED` | `libc.so.6` (no other runtime deps) |
| SHA-256 | `29220fde3cc172d2cb8fd3fbcfe6924aa455521961d04f51a68cb9bd6d59781e` |
| Exports (guarded entry) | `a90_desktop_companion_accepted` |

### Preferred method — everything on `mmcblk2p3`, zero root edits

`/mnt/hmi` is plain ext4 and **not** in the `fisd` DB, so keeping all
changes here means nothing the scanner watches is touched and no root-fs
overlay handling is needed.

1. Copy the companion to `/mnt/hmi/lib/liba90_fullscreen.so.1`
   (`/mnt/hmi/lib` is already in the loader path via
   `/etc/ld.so.conf.d/hmilibs.conf`).
2. Rename the real binary `/mnt/hmi/bin/hmi_desktop_manager` →
   `/mnt/hmi/bin/hmi_desktop_manager.real` (**do not modify its bytes** —
   its hash must stay `781564ff…` so the guard still matches after exec).
3. Create a wrapper at `/mnt/hmi/bin/hmi_desktop_manager` (mode 0755,
   owner matching the original):
   ```sh
   #!/bin/sh
   export LD_PRELOAD="/mnt/hmi/lib/liba90_fullscreen.so.1${LD_PRELOAD:+:$LD_PRELOAD}"
   exec /mnt/hmi/bin/hmi_desktop_manager.real "$@"
   ```
   `exec` makes `/proc/self/exe` resolve to the unmodified `.real` binary
   → guard passes. `Type=notify`/`WatchdogSec` still work because the env
   (incl. `$NOTIFY_SOCKET`) is inherited across `exec`.

Nothing on the root partition changes; `fisd` sees nothing (its scope is
the root partition and does not include `/mnt/hmi`).

### Alternative method — env-file injection (one root edit, still `fisd`-silent)

The desktop-manager unit already does `EnvironmentFile=/etc/environ/weston.ini`,
and `/etc/environ` is **not** in the `fisd` DB (confirmed: the DB's `/etc`
scope is `dbus-1, dlt*.conf, fis, fstab, group, ld.so.conf, passwd,
shadow, systemd, udev, vmostd.conf` — no `environ`). So appending one line
to `/etc/environ/weston.ini`:

```
LD_PRELOAD=/mnt/hmi/lib/liba90_fullscreen.so.1
```

injects the companion into `hmi_desktop_manager` without editing any
`fisd`-covered file. Use this only if the root-fs overlay (aufs) is
writable in the dumped image in a way that persists; otherwise prefer the
`/mnt/hmi` wrapper. **Do not** edit `HMI_BL_DesktopManager.service`
itself — unit files under `/etc/systemd` *are* in the `fisd` DB (124
entries) and would raise a DTC.

---

## 4. Physical procedure (specialist)

> Preferred access: **eMMC ISP** (read/write via test pads, no desolder) if
> the board exposes usable pads — to be determined by in-hand inspection
> (no public pad map exists for this unit). Otherwise **chip-off**
> (desolder BGA, read/write on a programmer, reball/resolder). Either way
> the logical steps are identical.

0. **Full backup first.** Dump the *entire* eMMC to a file
   (`emmc_full_backup_<VIN-or-serial>_<date>.img`) and store it read-only
   off-site. This image — not the generic firmware BIN — is the true
   recovery image: it carries this unit's VIN pairing, `/var`, `/home` and
   calibration. Record its SHA-256.
1. Read `mmcblk2p3` (and, for the alt method, the root partition) from the
   backup; loop-mount read-only to inspect.
2. Apply the step-3 change set to a **copy** of the `mmcblk2p3` image
   (ext4): add the `.so`, rename the binary, add the wrapper. Preserve
   uid/gid/mode of surrounding files.
3. Verify the edited image (section 5) before writing anything back.
4. Write the edited partition back to the eMMC. Leave all other partitions
   untouched.
5. Reassemble; reinstall the unit.

---

## 5. Pre-write verification checklist

Run against the edited partition image (loop-mounted) before flashing:

- [ ] `/mnt/hmi/lib/liba90_fullscreen.so.1` present; SHA-256 ==
      `29220fde…`; `file` reports ARM EABI5; `arm-…-objdump -p` shows
      `SONAME liba90_fullscreen.so.1`, `NEEDED libc.so.6` only.
- [ ] `/mnt/hmi/bin/hmi_desktop_manager.real` present; SHA-256 ==
      `781564ff…` (**unchanged** — guard depends on it).
- [ ] `/mnt/hmi/bin/hmi_desktop_manager` is the wrapper, mode 0755, owner
      == original; wrapper `exec`s `…hmi_desktop_manager.real`.
- [ ] No file under `/etc/systemd`, `/usr/lib`, `/usr/bin` or any other
      `fisd`-covered path was modified (diff against the backup; the
      `fisd` DB `/etc/fis/db/00003A.xml` is unchanged).
- [ ] ext4 image passes `e2fsck -fn`.
- [ ] (If alt method) only `/etc/environ/weston.ini` changed on root; it
      gained exactly the one `LD_PRELOAD=` line.

---

## 6. First-boot validation (on-target, previously unverified)

After reinstall, on first boot confirm:

- [ ] Unit boots to the normal HMI (no boot loop; `earlystarter` did not
      enter sw_update recovery).
- [ ] Android Auto renders fullscreen at 1280×480.
- [ ] Rotary controller navigates AA correctly; audio path normal.
- [ ] Small-screen HMI, CarPlay, camera, input and notifications still
      work (companion is guarded + additive, but confirm).
- [ ] No new persistent DTC related to file integrity (expected none,
      since no `fisd`-covered file changed).

If AA does not go fullscreen or the manager faults: the companion is
additive and guarded, so reverting is just restoring `mmcblk2p3` from the
backup — see section 7.

---

## 7. Recovery

- **Primary:** write `emmc_full_backup_…img` (step 0) back to the eMMC —
  restores the unit bit-for-bit, including VIN pairing. This is why step 0
  is mandatory and must precede any edit.
- **Partition-level:** if only `mmcblk2p3` was touched, restoring just that
  partition from the backup is sufficient.
- **Last-resort reference:** the factory firmware BIN
  (`GIORGIO_L1_19163A.090_000_061.bin`, SHA-256 `7ef17228…`, MD5
  `effa07eb…`) documents the stock partition contents, but reflashing it
  via USB needs the signed installer path and does **not** restore
  unit-specific pairing — the full eMMC backup is the real safety net.

---

## 8. Residual risks & open items (honest)

- **Companion is not yet target-proven.** Build-verified + host-tested
  only; first real run is step 6. Function (fullscreen geometry, input,
  audio) is expected from static analysis, not confirmed on hardware.
- **Root-fs overlay structure** (aufs base + branches on `p7`/`p8`/`/var`)
  is not fully characterized; it only matters for the *alternative*
  method. The preferred `/mnt/hmi` method avoids it entirely.
- **Possible second `fisd` DB** on `/opt/fis/db` / `/opt/fisdb` (symlinks
  `db11`/`kisu` → partitions not yet extracted) could, in principle, cover
  other paths. The change set touches only `/mnt/hmi`, which no observed
  DB covers — but confirm on the dumped image that no DB lists `/mnt/hmi`.
- **U-Boot verify path** is a strong inference, not a disassembly (its
  block is compressed/opaque; see D3). The unsigned, booting kernel FIT
  makes boot-time enforcement very unlikely, but a bench first-boot is the
  real confirmation.
- **BGA rework risk** (chip-off path): physical risk to the unit; the full
  backup mitigates data loss but not a damaged board. ISP (if pads exist)
  avoids this.
- **Hardware access requires removing the unit** — this is the one cost
  that cannot be eliminated without an OEM-signed install path, which does
  not exist for a private owner.

---

## 9. Provenance

All hashes and paths above were read from the owner's own firmware
extraction (reference `GIORGIO_L1_19163A.090_000_061.bin`, SHA-256
`7ef17228…`): Poky/krogoth root `etm-root-extract/…/ev_fs`, HMI partition
`hmi-extract/`, companion `build/arm/liba90_fullscreen.so.1`. See
`Offline_Build_And_Verification_Workflow.md` for how the companion is
built and the partition images are produced.
