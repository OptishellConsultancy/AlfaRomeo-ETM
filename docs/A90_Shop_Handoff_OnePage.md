# eMMC service request — Alfa Romeo ETM (one page)

For a phone/data-recovery or board-level repair specialist. The owner
supplies the unit and a prepared companion file. This is a **data edit on
the owner's own storage** — no locked bootloader is unlocked, no signature
is defeated, no anti-theft/VIN data is altered.

## The job
Read the unit's eMMC, add three small items to **one** partition, write it
back. No soldering to logic is required beyond eMMC access itself.

## Access
- **Preferred:** eMMC **ISP** (read/write via test pads, chip stays on the
  board) — if the board exposes usable pads (please check; no published
  pad map exists for this unit).
- **Else:** **chip-off** — desolder the eMMC (BGA), read/write on a
  programmer, reball and resolder.

## Step 0 — MANDATORY backup (this is the recovery image)
Dump the **entire** eMMC to a file and give the owner a copy before any
edit. Writing it back restores the unit completely, including its pairing.
Record the file's SHA-256.

## The edit (all on partition `mmcblk2p3`, filesystem **ext4**)
Mount a copy of `mmcblk2p3` read-write and make exactly these changes:

1. **Add** the owner's file `liba90_fullscreen.so.1` to `/mnt/hmi/lib/`.
   - must be SHA-256 `29220fde3cc172d2cb8fd3fbcfe6924aa455521961d04f51a68cb9bd6d59781e`
2. **Rename** `/mnt/hmi/bin/hmi_desktop_manager` →
   `/mnt/hmi/bin/hmi_desktop_manager.real` — **do not alter its contents**
   (its SHA-256 must stay `781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74`).
3. **Create** `/mnt/hmi/bin/hmi_desktop_manager` (mode 0755, same owner/group
   as the original) containing exactly:
   ```sh
   #!/bin/sh
   export LD_PRELOAD="/mnt/hmi/lib/liba90_fullscreen.so.1${LD_PRELOAD:+:$LD_PRELOAD}"
   exec /mnt/hmi/bin/hmi_desktop_manager.real "$@"
   ```

Do **not** touch any other partition. Do **not** modify any file under
`/etc`, `/usr`, or `/lib`.

## Before writing back — check
- [ ] new `.so` present, SHA-256 == `29220fde…`
- [ ] `hmi_desktop_manager.real` present, SHA-256 == `781564ff…` (unchanged)
- [ ] `hmi_desktop_manager` is the 3-line wrapper, mode 0755, original owner
- [ ] nothing else on `mmcblk2p3` changed vs the backup
- [ ] `e2fsck -fn` on the edited image is clean

Then write the edited `mmcblk2p3` back; leave all other partitions as-is;
reassemble.

## If anything is wrong
Write the **step-0 full backup** back to the eMMC. The unit returns to
exactly its original state.

## Owner's first-boot check (not the shop's)
Unit boots normally; Android Auto fills the screen; rotary knob and audio
behave. If not, restore from the step-0 backup.
