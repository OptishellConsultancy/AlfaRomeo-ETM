#ifndef A90_GME_PERFORMANCE_H
#define A90_GME_PERFORMANCE_H

#include "a90_performance_sample.h"

enum {
    A90_GME_DID_OIL_PRESSURE = 0x130a,
    A90_GME_DID_BOOST_PRESSURE = 0x195a,
    A90_GME_DID_ATMOSPHERIC_PRESSURE = 0x1956,
    A90_GME_DID_ENGINE_TORQUE = 0x1018
};

typedef enum {
    A90_GME_PCM,
    A90_GME_TRANSMISSION
} A90GmeModule;

typedef struct {
    A90PerformanceSample oil;
    A90PerformanceSample boost;
    A90PerformanceSample atmosphere;
    A90PerformanceSample torque;
    uint64_t session;
    int active;
} A90GmePerformance;

typedef struct {
    double value;
    uint32_t remaining_ms;
} A90GmeReading;

typedef struct {
    A90GmeReading oil_pressure_psi;
    A90GmeReading boost_pressure_psi;
    A90GmeReading engine_torque_nm;
} A90GmeSnapshot;

/* Session IDs increase across vehicle changes and transport reconnects.
 * Begin with a zero-initialized store. Clear on disconnect. */
int a90_gme_performance_begin(A90GmePerformance *state, uint64_t session);
void a90_gme_performance_disconnect(A90GmePerformance *state, uint64_t session);

/* The read-only transport verifies ECU identity and correlates the response
 * to the requested DID before calling. Pass NULL on request failure.
 * The response starts at UDS SID 0x62 and excludes transport padding. */
int a90_gme_performance_receive(A90GmePerformance *state, uint64_t session,
    A90GmeModule module, uint16_t did, const uint8_t *response, size_t length,
    uint64_t received_ms);

/* All clocks are monotonic milliseconds. An absent gauge has remaining_ms=0. */
A90GmeSnapshot a90_gme_performance_snapshot(const A90GmePerformance *state,
    uint64_t now_ms, uint32_t maximum_age_ms);

#endif
