#ifndef A90_PERFORMANCE_SAMPLE_H
#define A90_PERFORMANCE_SAMPLE_H
#include "a90_performance_decode.h"
/* Owner-thread state. Times are monotonic milliseconds, not wall clock.
 * Clear on transport disconnect or vehicle session change.
 * The caller supplies an acquisition-specific freshness limit.
 */
typedef struct {
    A90PerformanceValue measurement;
    uint64_t received_ms;
} A90PerformanceSample;
static inline void a90_performance_clear(A90PerformanceSample *s) {
    if (s) { s->measurement.valid=0; s->measurement.value=0; s->received_ms=0; }
}
static inline void a90_performance_update(A90PerformanceSample *s, A90PerformanceValue v, uint64_t now_ms) {
    if (!s) return;
    if (!v.valid || (s->measurement.valid && now_ms < s->received_ms)) {
        a90_performance_clear(s); return;
    }
    s->measurement=v; s->received_ms=now_ms;
}
static inline A90PerformanceValue a90_performance_read(const A90PerformanceSample *s, uint64_t now_ms, uint64_t max_age_ms) {
    A90PerformanceValue unavailable={0,0};
    if (!s || !s->measurement.valid || !max_age_ms || now_ms < s->received_ms ||
        now_ms-s->received_ms >= max_age_ms) return unavailable;
    return s->measurement;
}
#endif
