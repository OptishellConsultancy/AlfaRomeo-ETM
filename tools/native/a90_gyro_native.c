#include "a90_gyro_native.h"
#include <string.h>

int a90_gyro_native_decode(const uint8_t *object_fields, size_t length, A90GyroNativeRaw *out)
{
    if (!object_fields || length < A90_GYRO_NATIVE_FIELD_BYTES || !out)
        return 0;
    out->lateral_failure      = object_fields[0] != 0;
    out->lateral_raw          = (uint16_t)(object_fields[2] | (object_fields[3] << 8));
    out->longitudinal_failure = object_fields[4] != 0;
    out->longitudinal_raw     = (uint16_t)(object_fields[6] | (object_fields[7] << 8));
    out->yaw_failure          = object_fields[8] != 0;
    out->yaw_raw              = (uint16_t)(object_fields[10] | (object_fields[11] << 8));
    out->slope_raw            = object_fields[12];
    return 1;
}

int a90_gyro_native_begin(A90GyroNative *state, uint64_t session)
{
    if (!state || session <= state->session)
        return 0;
    *state = (A90GyroNative){.session = session, .active = 1};
    return 1;
}

void a90_gyro_native_disconnect(A90GyroNative *state, uint64_t session)
{
    if (state && session == state->session)
        *state = (A90GyroNative){.session = session};
}

int a90_gyro_native_receive(A90GyroNative *state, uint64_t session,
    const uint8_t *object_fields, size_t length, uint64_t received_ms)
{
    A90GyroNativeRaw raw;
    if (!state || !state->active || state->session != session ||
        !a90_gyro_native_decode(object_fields, length, &raw))
        return 0;

    A90PerformanceValue lateral = {raw.lateral_raw, !raw.lateral_failure};
    A90PerformanceValue longitudinal = {raw.longitudinal_raw, !raw.longitudinal_failure};
    A90PerformanceValue yaw = {raw.yaw_raw, !raw.yaw_failure};
    /* No failure flag is documented for slope; treat it as always-valid
     * when the buffer itself decodes (see the header's layout caveat). */
    A90PerformanceValue slope = {raw.slope_raw, 1};
    a90_performance_update(&state->lateral, lateral, received_ms);
    a90_performance_update(&state->longitudinal, longitudinal, received_ms);
    a90_performance_update(&state->yaw, yaw, received_ms);
    a90_performance_update(&state->slope, slope, received_ms);
    return 1;
}

/* UNCALIBRATED placeholder scale - see the header's warning and the
 * contract doc. Centres assume a symmetric signed 12-bit/8-bit encoding
 * (midpoint = zero); full-scale values are typical automotive ESP sensor
 * ranges, NOT a vehicle-specific calibration. */
#define A90_GYRO_CENTER_12BIT 2048.0
#define A90_GYRO_CENTER_8BIT 128.0
#define A90_GYRO_FULL_SCALE_G 1.5
#define A90_GYRO_FULL_SCALE_DEG_S 180.0
#define A90_GYRO_FULL_SCALE_SLOPE_PCT 50.0

static A90GyroReading read_sample(const A90PerformanceSample *sample, uint64_t now_ms,
    uint32_t maximum_age_ms, double center, double full_scale)
{
    A90PerformanceValue value = a90_performance_read(sample, now_ms, maximum_age_ms);
    if (!value.valid)
        return (A90GyroReading){0, 0};
    return (A90GyroReading){
        (value.value - center) / center * full_scale,
        maximum_age_ms - (uint32_t)(now_ms - sample->received_ms)
    };
}

A90GyroSnapshot a90_gyro_native_snapshot(const A90GyroNative *state, uint64_t now_ms,
    uint32_t maximum_age_ms)
{
    if (!state || !state->active || maximum_age_ms > INT32_MAX)
        return (A90GyroSnapshot){0};
    A90GyroSnapshot snapshot;
    snapshot.lateral_g = read_sample(&state->lateral, now_ms, maximum_age_ms,
        A90_GYRO_CENTER_12BIT, A90_GYRO_FULL_SCALE_G);
    snapshot.longitudinal_g = read_sample(&state->longitudinal, now_ms, maximum_age_ms,
        A90_GYRO_CENTER_12BIT, A90_GYRO_FULL_SCALE_G);
    snapshot.yaw_deg_s = read_sample(&state->yaw, now_ms, maximum_age_ms,
        A90_GYRO_CENTER_12BIT, A90_GYRO_FULL_SCALE_DEG_S);
    snapshot.slope_percent = read_sample(&state->slope, now_ms, maximum_age_ms,
        A90_GYRO_CENTER_8BIT, A90_GYRO_FULL_SCALE_SLOPE_PCT);
    return snapshot;
}
