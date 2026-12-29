#ifndef A90_GYRO_NATIVE_H
#define A90_GYRO_NATIVE_H
#include "a90_performance_sample.h"

/* Decode and freshness-track the CGyro_Data fields documented in
 * docs/A90_Gyro_Native_Contract.md: native object offsets confirmed by ARM
 * disassembly of the factory hmi_mycar binary (SHA256
 * 3aa246dd28dc07ad01d560a3c93f9e54a1f1f2f598548e87eb7ac01c175675).
 *
 * UNLIKE the UDS trio in a90_gme_performance.c, there is no wire format
 * here: these are in-process C++ object fields, only readable by something
 * that hooks the documented vtable decoder slot inside the process that
 * owns the CGyro_Data object and reports its raw byte range. That hook is
 * NOT implemented here and has not been built: hmi_mycar is not present in
 * the current firmware extraction, so its calling convention has not been
 * confirmed by disassembly/emulation the way the fullscreen companion's
 * load path was. a90_gyro_native_decode() below is the verified-offsets
 * half only; feeding it live bytes from the vehicle is the open problem -
 * see the contract doc and tools/verification/a90_gyro_replay.c's header.
 *
 * IMPORTANT: the byte OFFSETS are confirmed; the PHYSICAL SCALE is not.
 * a90_gyro_native_snapshot()'s output is an UNCALIBRATED placeholder for
 * visual HUD use only, never a measurement, until checked against real
 * sensor ground truth.
 */

#define A90_GYRO_NATIVE_FIELD_BYTES 13 /* object offset +0x7c..+0x88 inclusive */

typedef struct {
    int lateral_failure, longitudinal_failure, yaw_failure;
    uint16_t lateral_raw, longitudinal_raw, yaw_raw; /* each bounded 0..4095 */
    uint8_t slope_raw;                               /* bounded 0..255 */
} A90GyroNativeRaw;

/* object_fields must point at object-base+0x7c and span at least
 * A90_GYRO_NATIVE_FIELD_BYTES bytes. Returns 0 (leaving *out untouched) if
 * length is too short; 1 otherwise (individual fields may still be marked
 * failed via the *_failure flags). The 1-byte-bool-then-pad-then-uword
 * layout is reconstructed from the documented offsets themselves
 * (+0x7e - +0x7c == 2, consistent with a 1-byte bool, a 1-byte alignment
 * pad, then a 2-byte little-endian uword), not independently confirmed. */
int a90_gyro_native_decode(const uint8_t *object_fields, size_t length, A90GyroNativeRaw *out);

typedef struct {
    A90PerformanceSample lateral, longitudinal, yaw, slope;
    uint64_t session;
    int active;
} A90GyroNative;

typedef struct {
    double value;
    uint32_t remaining_ms;
} A90GyroReading;

typedef struct {
    A90GyroReading lateral_g;
    A90GyroReading longitudinal_g;
    A90GyroReading yaw_deg_s;
    A90GyroReading slope_percent;
} A90GyroSnapshot;

/* Session IDs increase across vehicle changes and transport reconnects.
 * Begin with a zero-initialized store. Clear on disconnect. */
int a90_gyro_native_begin(A90GyroNative *state, uint64_t session);
void a90_gyro_native_disconnect(A90GyroNative *state, uint64_t session);

/* object_fields/length as a90_gyro_native_decode(); received_ms is the
 * local monotonic receipt time. Returns 0 on a session mismatch or a
 * malformed buffer. */
int a90_gyro_native_receive(A90GyroNative *state, uint64_t session,
    const uint8_t *object_fields, size_t length, uint64_t received_ms);

/* All clocks are monotonic milliseconds. An absent/stale/failed reading has
 * remaining_ms=0. Scale: see the UNCALIBRATED placeholder warning above. */
A90GyroSnapshot a90_gyro_native_snapshot(const A90GyroNative *state,
    uint64_t now_ms, uint32_t maximum_age_ms);

#endif
