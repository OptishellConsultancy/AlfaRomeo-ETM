# A90 companion — ARM-emulation verification

Moving `liba90_fullscreen.so.1` one rung up the verification ladder: from
**host-tested (x86-64 interposition)** to **executed on the target ARM ISA
under emulation**. This is still not on-vehicle or on-bench; section 5 is
explicit about what emulation can and cannot establish.

- Tooling: `qemu-arm` 8.2.2 (user-mode), `arm-linux-gnueabihf-gcc`,
  ARM glibc. Companion SHA-256 `29220fde…`.
- Harness (reproducible): `tools/verification/arm_emu/` — a minimal ARM
  driver that calls the companion's exported `a90_desktop_companion_accepted`,
  an auto-generated stub library for the companion's GStreamer/GLib/ILM
  externals, and an `open`/`readlink` shim that lets the guard's read of
  `/proc/self/exe` be pointed at a chosen file.
- Emulation note: run against a newer ARM glibc than the car's 2.23 (the
  cross toolchain's), which is backward-compatible with the companion's
  `GLIBC_2.4/2.17` imports. The exercised logic (dynamic-symbol resolution,
  file read, hashing, thread spawn) is libc-version-independent.

## 1. Loads and relocates on ARM — PASS

The ARM dynamic linker maps and relocates the companion and runs its
`INIT_ARRAY` constructors. No ELF/ABI malformation; the 32-bit ARM EABI5
object is valid on the target ISA (not merely on x86-64).

## 2. Interposition wiring executes on ARM — PASS (empirical)

At init the companion resolves the **real** versions of five of its own
interposed exports via `dlsym(RTLD_NEXT, …)` and **aborts if any is absent**:

`gst_element_link_filtered`, `gst_object_unref`, `g_async_queue_pop`,
`g_async_queue_try_pop`, `g_async_queue_push`.

This was confirmed by toggling it: with those symbols **absent** after the
companion in load order the process `abort()`s at companion offset `0x2947`
(the presence check at `0x293c→0x2942`); providing them (loaded *after* the
companion, matching `RTLD_NEXT` semantics) **removes the abort**. So the
LD_PRELOAD interposition machinery — the mechanism the whole fullscreen
approach depends on — is intact and correct on the ARM target.

## 3. Reaches the 1280×480 geometry path on ARM — PASS

Past the presence check, the companion:
- spawns its worker thread (`strace`: `clone(CLONE_VM|…)`), and
- the second constructor enters its geometry/wait path — a 50 ms poll loop
  (`clock_nanosleep … 50000000 ns`) with the fullscreen constants compiled
  in (`mov.w r3,#1280 (0x500)`, `mov.w r5,#480 (0x1e0)` at `0x14be–0x14c2`).

So the fullscreen geometry logic is real ARM code on the target path, not a
host-only artifact.

## 4. Identity guard — statically decompiled, precise

`a90_desktop_companion_accepted()` returns a flag computed once via
`pthread_once(guard_init)` (`guard_init` @ `0x156c`). `guard_init`:

1. resolves two symbols via `dlsym(RTLD_NEXT, …)`; aborts if absent;
2. `dladdr()` on the resolved address and validates a module base/offset
   relationship (`addr − 0x19bf4 == dli_*`), i.e. checks it is loaded into
   the expected host module layout;
3. calls the hash/verify routine (`0x4270`) **twice** — once per pinned
   SHA-256 — over `/proc/self/exe`;
4. sets `accepted = 1` (struct offset `+8`, the value `accepted()` returns)
   **only if** the module-layout check and a hash match both pass.

Pinned hashes: `781564ff…` = **`hmi_desktop_manager`** (verified by hashing
the real extracted binary) and `80cd27f7…` (second permitted target). The
guard is therefore a **combined module-layout + SHA-256-of-executable**
check, stronger than a plain exe-hash, and it fails safe (no match → `0`).

## 5. What emulation did NOT establish — needs the bench

Driving the guard to a live `accepted()=1/0` verdict, and confirming the
fullscreen pipeline actually builds, require the **real** GStreamer/ILM/HMI
runtime. The companion's constructor performs genuine pipeline construction
(`gst_element_factory_make`, caps/link, ILM surface/layer calls); against
no-op or dummy-returning mocks it **NULL-derefs during real pipeline setup**
(`SIGSEGV`, `si_addr=NULL`), because those calls expect real GStreamer
objects. This is itself evidence the companion does real media work rather
than stubbed behavior — but it means:

- the runtime **accept/reject decision** of the guard, and
- fullscreen geometry actually being applied to real surfaces,

can only be confirmed on a system with the live HMI stack (the unit, or a
full-system bench image running weston + ILM + the HMI services). QEMU
user-mode cannot supply that. The honest status is unchanged by this work:
**not target-proven; first real execution is on the bench per the
deployment runbook.** What *is* newly established: the object is ARM-valid,
its interposition wiring and geometry path execute on the target ISA, and
the identity guard is fully characterized.

## Reproduction

```
tools/verification/arm_emu/run_emu.sh   # adjust the paths at the top first
```
(Requires qemu-arm, arm-linux-gnueabihf-gcc, the extracted
`hmi_desktop_manager`, and the built companion.)
