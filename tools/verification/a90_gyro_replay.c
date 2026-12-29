#define _POSIX_C_SOURCE 200809L
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <time.h>
#include <unistd.h>
#include "a90_gyro_native.h"
#include "a90_sidebar_status.h"

/* Replays/publishes the Tier-1 CGyro_Data fields (lateral/longitudinal G,
 * yaw rate, slope) that a90_gyro_native.c decodes from the native object
 * offsets documented in docs/A90_Gyro_Native_Contract.md.
 *
 * There is NO proven acquisition path yet. This tool only replays a trace
 * of "TIMESTAMP_MS HEX26" lines, where HEX26 is the 13-byte object-field
 * range (offset +0x7c..+0x88) as it would be captured by a future hook into
 * the process that owns the live CGyro_Data object (hmi_mycar - not present
 * in the current firmware extraction, so that hook has not been built or
 * verified the way the fullscreen companion's load path was).
 *
 * Output/publish schema deliberately covers only these four fields; the
 * other Tier-1 signals (speed, gear, fuel, oil level, ambient temperature,
 * odometer, engine status) have no decoder yet and are left out, so the
 * HUD correctly shows them as unavailable rather than fabricated.
 *
 * See a90_gyro_native.h: displayed g/deg-per-s/percent values are an
 * UNCALIBRATED PLACEHOLDER scale, not a measurement.
 */

static int number(const char *text, unsigned base, uint64_t *output)
{
    if (!isdigit((unsigned char)text[0]))
        return 0;
    char *end;
    errno = 0;
    uintmax_t value = strtoumax(text, &end, base);
    if (errno || *end || value > UINT64_MAX)
        return 0;
    *output = (uint64_t)value;
    return 1;
}

static int parse_fields(const char *text, uint8_t *output)
{
    if (strlen(text) != A90_GYRO_NATIVE_FIELD_BYTES * 2)
        return 0;
    for (size_t offset = 0; offset < A90_GYRO_NATIVE_FIELD_BYTES * 2; offset += 2) {
        if (!isxdigit((unsigned char)text[offset]) || !isxdigit((unsigned char)text[offset + 1]))
            return 0;
        char pair[3] = {text[offset], text[offset + 1], '\0'};
        output[offset / 2] = (uint8_t)strtoul(pair, NULL, 16);
    }
    return 1;
}

static void format_reading(char output[64], A90GyroReading reading)
{
    if (reading.remaining_ms)
        snprintf(output, 64, "{\"value\":%.6f,\"remainingMs\":%" PRIu32 "}",
                 reading.value, reading.remaining_ms);
    else
        strcpy(output, "null");
}

static void format_snapshot(char output[384], A90GyroSnapshot snapshot)
{
    char lateral[64], longitudinal[64], yaw[64], slope[64];
    format_reading(lateral, snapshot.lateral_g);
    format_reading(longitudinal, snapshot.longitudinal_g);
    format_reading(yaw, snapshot.yaw_deg_s);
    format_reading(slope, snapshot.slope_percent);
    snprintf(output, 384,
             "{\"lateralG\":%s,\"longitudinalG\":%s,\"yawRate\":%s,\"slope\":%s}",
             lateral, longitudinal, yaw, slope);
}

static uint64_t clock_ms(clockid_t clock)
{
    struct timespec timestamp;
    if (clock_gettime(clock, &timestamp) != 0 || timestamp.tv_sec < 0)
        return 0;
    return (uint64_t)timestamp.tv_sec * 1000 + (uint64_t)timestamp.tv_nsec / 1000000;
}

static int consume(int directory, uint64_t now, uint32_t age)
{
    A90GyroNative state = {0};
    a90_gyro_native_begin(&state, 1);
    char line[64];
    unsigned line_number = 0;
    while (fgets(line, sizeof line, stdin)) {
        ++line_number;
        char time_text[21], fields_text[A90_GYRO_NATIVE_FIELD_BYTES * 2 + 1], extra;
        uint64_t received;
        uint8_t bytes[A90_GYRO_NATIVE_FIELD_BYTES];
        uint64_t wall = 0;
        if (directory >= 0) {
            wall = clock_ms(CLOCK_REALTIME);
            now = clock_ms(CLOCK_MONOTONIC);
            if (!wall || !now) {
                fprintf(stderr, "cannot read the telemetry clocks\n");
                return 1;
            }
        }
        if (sscanf(line, "%20s %26s %c", time_text, fields_text, &extra) != 2 ||
            !number(time_text, 10, &received) || received > now ||
            !parse_fields(fields_text, bytes)) {
            fprintf(stderr, "line %u: expected TIMESTAMP_MS HEX26 (13-byte object field range)\n",
                    line_number);
            return 2;
        }
        a90_gyro_native_receive(&state, 1, bytes, sizeof bytes, received);
        if (directory >= 0) {
            char readings[384], marker[448];
            format_snapshot(readings, a90_gyro_native_snapshot(&state, now, age));
            int length = snprintf(marker, sizeof marker,
                "{\"publishedAtMs\":%" PRIu64 ",\"readings\":%s}\n", wall, readings);
            if (length <= 0 || (size_t)length >= sizeof marker ||
                !a90_status_replace(directory, "performance", ".performance.next", marker, (size_t)length)) {
                fprintf(stderr, "cannot write Performance status in the HMI directory\n");
                return 1;
            }
        }
    }
    if (ferror(stdin)) {
        perror("read telemetry trace");
        return 1;
    }
    if (directory < 0) {
        char readings[384];
        format_snapshot(readings, a90_gyro_native_snapshot(&state, now, age));
        puts(readings);
    }
    return 0;
}

int main(int argc, char **argv)
{
    int publish = argc == 4 && !strcmp(argv[1], "--publish");
    uint64_t now = 0, age;
    if ((!publish && (argc != 3 || !number(argv[1], 10, &now))) ||
        !number(argv[argc - 1], 10, &age) || age == 0 || age > INT32_MAX) {
        fprintf(stderr, "usage: %s NOW_MS MAXIMUM_AGE_MS < trace.txt\n"
                "       %s --publish STATUS_DIRECTORY MAXIMUM_AGE_MS < correlated-fields\n",
                argv[0], argv[0]);
        return 2;
    }
    if (!publish)
        return consume(-1, now, (uint32_t)age);

    int directory = a90_sidebar_status_open(argv[2]);
    if (directory < 0) {
        fprintf(stderr, "%s: expected a private HMI status directory\n", argv[2]);
        return 1;
    }
    int lock = openat(directory, ".performance.lock", O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB) != 0) {
        perror("lock Performance publisher");
        return 1;
    }
    (void)unlinkat(directory, "performance", 0);
    int result = consume(directory, now, (uint32_t)age);
    (void)unlinkat(directory, "performance", 0);
    close(lock);
    close(directory);
    return result;
}
