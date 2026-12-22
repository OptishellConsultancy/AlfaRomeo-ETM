#include "a90_gme_performance.h"

/* 2.0 GME candidate contract. Verify the ECU software variants and the
 * readings against independent instrumentation before enabling on A90.
 * Source: ObdMetrics giulia_2.0_gme.json at 6fced6dcf3271fe3e22b1ae61eff3eda64b71b2f. */

int a90_gme_performance_begin(A90GmePerformance *state, uint64_t session)
{
    if (!state || session <= state->session)
        return 0;
    *state = (A90GmePerformance){.session = session, .active = 1};
    return 1;
}

void a90_gme_performance_disconnect(A90GmePerformance *state, uint64_t session)
{
    if (state && session == state->session)
        *state = (A90GmePerformance){.session = session};
}

int a90_gme_performance_receive(A90GmePerformance *state, uint64_t session,
    A90GmeModule module, uint16_t did, const uint8_t *response, size_t length,
    uint64_t received_ms)
{
    if (!state || !state->active || state->session != session)
        return 0;

    A90PerformanceSample *sample;
    switch (did) {
    case A90_GME_DID_OIL_PRESSURE: sample = &state->oil; break;
    case A90_GME_DID_BOOST_PRESSURE: sample = &state->boost; break;
    case A90_GME_DID_ATMOSPHERIC_PRESSURE: sample = &state->atmosphere; break;
    case A90_GME_DID_ENGINE_TORQUE: sample = &state->torque; break;
    default: return 0;
    }
    A90GmeModule expected = did == A90_GME_DID_ENGINE_TORQUE ? A90_GME_TRANSMISSION : A90_GME_PCM;
    if (module != expected || received_ms < sample->received_ms)
        return 0;

    A90PerformanceValue measurement = {0, 0};
    size_t expected_length = did == A90_GME_DID_OIL_PRESSURE ? 4 : 5;
    if (response && length == expected_length && response[0] == 0x62 &&
        response[1] == (did >> 8) && response[2] == (did & 0xff)) {
        int32_t raw = response[3];
        if (expected_length == 5)
            raw = (raw << 8) | response[4];
        measurement.value = raw;
        if (did == A90_GME_DID_OIL_PRESSURE)
            measurement.value = raw * 40;  /* 0.04 bar per count, stored in mbar. */
        if (did == A90_GME_DID_ENGINE_TORQUE)
            measurement.value = raw - 500;
        measurement.valid = did != A90_GME_DID_ATMOSPHERIC_PRESSURE || raw > 0;
    }
    a90_performance_update(sample, measurement, received_ms);
    sample->received_ms = received_ms;
    return sample->measurement.valid;
}

static A90GmeReading read_sample(const A90PerformanceSample *sample, uint64_t now_ms,
                                uint32_t maximum_age_ms)
{
    A90PerformanceValue value = a90_performance_read(sample, now_ms, maximum_age_ms);
    return value.valid
        ? (A90GmeReading){value.value, maximum_age_ms - (uint32_t)(now_ms - sample->received_ms)}
        : (A90GmeReading){0, 0};
}

A90GmeSnapshot a90_gme_performance_snapshot(const A90GmePerformance *state,
    uint64_t now_ms, uint32_t maximum_age_ms)
{
    if (!state || !state->active || maximum_age_ms > INT32_MAX)
        return (A90GmeSnapshot){0};

    const double mbar_per_psi = 68.9475729;
    A90GmeSnapshot snapshot = {0};
    snapshot.oil_pressure_psi = read_sample(&state->oil, now_ms, maximum_age_ms);
    snapshot.oil_pressure_psi.value /= mbar_per_psi;
    snapshot.engine_torque_nm = read_sample(&state->torque, now_ms, maximum_age_ms);

    A90GmeReading boost = read_sample(&state->boost, now_ms, maximum_age_ms);
    A90GmeReading atmosphere = read_sample(&state->atmosphere, now_ms, maximum_age_ms);
    if (boost.remaining_ms && atmosphere.remaining_ms) {
        snapshot.boost_pressure_psi.value = (boost.value - atmosphere.value) / mbar_per_psi;
        snapshot.boost_pressure_psi.remaining_ms = boost.remaining_ms < atmosphere.remaining_ms
            ? boost.remaining_ms : atmosphere.remaining_ms;
    }
    return snapshot;
}
