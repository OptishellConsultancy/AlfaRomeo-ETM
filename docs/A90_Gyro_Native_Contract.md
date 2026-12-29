# A90 native gyro contract

Factory hmi_mycar SHA256: 3aa246dd6a28dc07ad01d560a3c93f9e54a1f1f2f598548e87eb7ac01c175675.

Static evidence from ELF symbols, initialized sections and ARM disassembly:
- CGyro_Data vtable 0x5ea70, address point 0x5ea78.
- Literal at 0x4335c contains 0x5ea78; constructor loads it at 0x42b1c and stores at parent +0xeec at 0x42b20.
- CPxyVehicle::init at 0x3eecc–0x3eedc registers parent +0xeec with function 0x0223.
- Vtable slot at 0x5ea90 contains decoder 0x4228c.
- Decoder accepts status operation 0x0c, delegates 0x0f to base, rejects other operations.
- Status decoding invalidates proxy before reading fields; sets valid only after all reads succeed.
- Native typed fields in order: bool lateral failure (+0x7c), uword lateral (+0x7e), bool longitudinal failure (+0x80), uword longitudinal (+0x82), bool yaw failure (+0x84), uword yaw (+0x86), ubyte slope (+0x88).
- All three uwords are bounded 0..4095; slope 0..255.

These are native object offsets, not wire offsets. Physical scaling, subscription ownership, runtime availability and transport framing remain unqualified. Do not display raw counts as physical units or enable new vehicle requests based on this evidence alone.

## Tier-1 gyro feed: plumbing built, acquisition pending

- `tools/native/a90_gyro_native.h/.c` decode these offsets and track
  per-field freshness; `tools/verification/a90_gyro_replay.c` replays a
  `TIMESTAMP_MS HEX26` trace and can `--publish` the resulting
  `lateralG`/`longitudinalG`/`yawRate`/`slope` snapshot to the HMI's status
  directory, same atomic-replace mechanism as the Tier-2 UDS module.
- `tools/hmi/a90-performance-menu.js` and `tools/hmi/performance.js` consume
  that schema end to end (unit/integration-tested in
  `tests/test_a90_performance_page.js` and `tests/test_a90_gyro_native.py`).
- The byte **offsets above are confirmed** by ARM disassembly. The
  **physical scale is a placeholder** (center=2048 for the three 12-bit
  fields, 128 for the 8-bit slope field; full-scale ±1.5 g / ±180°/s / ±50%,
  typical automotive ESP sensor ranges, not a vehicle-specific calibration).
  Never present its output as a measurement.
- **No live acquisition path exists.** These are native C++ object fields
  inside the `hmi_mycar` process, not a wire message, so getting real bytes
  needs an interposer hook (vtable decoder slot 0x4228c) analogous to the
  fullscreen companion's `LD_PRELOAD` hook into `hmi_desktop_manager`.
  `hmi_mycar` is **not present** in the current firmware extraction
  (`~/etm-root-extract/1115420030/ev_fs`), so that hook cannot yet be built
  or verified. Next step if resumed: locate/extract the partition or
  firmware image containing `hmi_mycar`, disassemble the decoder for
  calling convention, and build+verify the interposer via Unicorn emulation
  before wiring anything to a live vehicle.
