#ifndef A90_PERFORMANCE_DECODE_H
#define A90_PERFORMANCE_DECODE_H
#include <stdint.h>
#include <stddef.h>
/* Diagnostic response payload starts with positive response SID, not CAN/ISO-TP framing.
 * Reference: ClaudeMarais/AlfaRomeoGiulia_DashboardInfo_ESP32-S3,
 * OBD2Calculations.h blob a6f7e023980f90e6daadb13caa579dc61d1345e2.
 * Candidate 2.0 petrol contract; not evidence of A90 transport availability.
 * Caller must authenticate ECU, correlate request and enforce freshness.
 */
typedef struct { int32_t value; int valid; } A90PerformanceValue;
static inline A90PerformanceValue a90_performance_decode(uint16_t did, const uint8_t *p, size_t n) {
    A90PerformanceValue out = {0, 0};
    if (!p || n != 5 || p[0] != 0x62 || p[1] != (did >> 8) || p[2] != (did & 255)) return out;
    switch (did) {
    case 0x1302: out.value = p[4]; break; /* oil temperature, Celsius */
    case 0x195a: out.value = ((int32_t)p[3] << 8) | p[4]; break; /* pressure, mbar; not gauge boost */
    case 0x1004: out.value = p[4]; break; /* battery, decivolts */
    default: return out;
    }
    out.valid = 1;
    return out;
}
#endif
