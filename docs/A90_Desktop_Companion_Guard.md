# A90 desktop companion executable and caller guard

Batch A items A1 (exact executable guard) and A2 (semaphore caller gate)
for the `LD_PRELOAD` desktop companion built by
`tools/native/build_a90_desktop_owner.py`.

## Static evidence

| Input | SHA-256 |
|---|---|
| `fs225f/bin/hmi_desktop_manager` | `781564ff5dcfc4b60592d175c409da9186021b01f6904c4cf0d7c3b986c35f74` |
| `fs225f/lib/libhmi_event_handler.so.25.2.81.0` | `80cd27f7ab6537c357f323cc724310ad5d6b154c2784ecb8bca40c1c6546dc02` |

- `hmi_desktop_manager` is `ET_EXEC` (non-PIE ARM), so the Body call site
  return address `0x2d76c` is an absolute runtime address.
- Event handler `C_HMI_BaseTransport::GetEHMessage(unsigned long, unsigned long)`
  is at `0x19bf4` (size `0x158`). It calls `CAKSemaphore::SemaphoreMutexTake`
  through the PLT (`0x1014c`, `R_ARM_JUMP_SLOT 0x388bc`) twice:
  - `0x19c24`: notification mutex `this+0x24`, caller's ns/sec passed
    through; returns to `0x19c28` = `GetEHMessage+0x34`.
  - `0x19c58`: queue mutex `this+0x0c`, `0,0`; returns to `+0x68`.

Command: `arm-linux-gnueabihf-objdump -d --start-address=0x19bf4 --stop-address=0x19d4c <event>`.

## Behaviour

`tools/native/a90_desktop_receive_adapter.c`, on the first interposed call
(`pthread_once`):

1. Resolves the factory receive and semaphore functions with `RTLD_NEXT`
   (aborts if missing, as before).
2. Accepts the process only if the factory receive is at load offset
   `0x19bf4` and both `/proc/self/exe` and the file backing it
   (`dladdr`) match the hashes above (`tools/native/a90_sha256.c`).
3. If it is not accepted, the companion is inert: `a90_desktop_receive`
   delegates to factory code, so no ILM dispatch happens and the
   notification scope is never opened.
4. The semaphore hook redirects only a take made while the receive
   scope is open on the same thread **and** returning to exactly
   `GetEHMessage+0x34`. All other callers use the factory function
   unchanged.

`a90_desktop_companion_accepted()` reports the decision for probes.

The builder embeds the desktop hash and audits that the expected desktop
and event hashes are each present exactly once. The test-only option
`--accept-test-executable SHA256` replaces the desktop hash. It requires
`--event`, a non-factory hash and `test` in the output name, and must not
be used for a candidate package.

## Verification (WSL, zig 0.15.2, qemu-arm 8.2.2)

Host: `tests.test_a90_sha256` (hashlib comparison across block
boundaries, exact file match) and `tests.test_a90_desktop_receive_adapter`
(caller-site gate). Full discovery: 146 run, OK, 28 skipped (factory
inputs not set in the environment).

ARM, with `$ROOT`, `$EVENT` and `$LIBPATH` as in the handover:

```bash
OUT=/tmp/a90_a1a2; mkdir "$OUT"
python -m ziglang cc -target arm-linux-gnueabihf.2.23 -mcpu=cortex_a9 \
  tools/native/a90_desktop_preload_probe.c -pthread -ldl -o "$OUT/a90_preload_probe"
python -m tools.native.build_a90_desktop_owner "$ROOT/usr/lib/libilmControl.so.1.9.1" \
  "$ROOT/lib/libc.so.6" "$OUT/liba90_desktop_owner.so" \
  --pthread "$ROOT/lib/libpthread.so.0" --event "$EVENT"
python -m tools.native.build_a90_desktop_owner "$ROOT/usr/lib/libilmControl.so.1.9.1" \
  "$ROOT/lib/libc.so.6" "$OUT/liba90_desktop_owner_test.so" \
  --pthread "$ROOT/lib/libpthread.so.0" --event "$EVENT" \
  --accept-test-executable "$(sha256sum "$OUT/a90_preload_probe" | cut -d' ' -f1)"
qemu-arm -L "$ROOT" -E LD_PRELOAD="$OUT/liba90_desktop_owner.so" \
  -E LD_LIBRARY_PATH="$LIBPATH" "$OUT/a90_preload_probe" rejected
qemu-arm -L "$ROOT" -E LD_PRELOAD="$OUT/liba90_desktop_owner_test.so" \
  -E LD_LIBRARY_PATH="$LIBPATH" "$OUT/a90_preload_probe" accepted
```

Results:

- Production companion `5a1b4a2492097276353c4f8bb78841f146f50a754eae6fc3128f44489f1be8ed`,
  identical on rebuild. `rejected`: guard rejects the probe, semaphore
  delegation passes, receive keeps factory blocking for the 100 ms hold
  (101.9 ms; the scoped path would return after about 20 ms), unrelated
  caller passes. Exit 0.
- Test companion for probe `deaba863…` (`913d87d0…`). `accepted`: guard
  accepts, scoped timeout 20.55 ms (proving the `+0x34` site matches under
  emulation), empty-queue semantics preserved, unrelated caller passes.
  Exit 0.

## Limits

- Under QEMU user mode `/proc/self/exe` is emulated. The guard on the
  target kernel, inside the real desktop process, is unverified.
- Hashing happens once, on the first interposed call on whichever thread
  makes it; its latency on Cortex-A9 is not measured.
- The guard compares files on disk, not mapped memory.
- Restricting `LD_PRELOAD` to the desktop service (service configuration),
  dispatcher reinvocation after timeout, and non-empty queue handling at
  the production call site remain open.
