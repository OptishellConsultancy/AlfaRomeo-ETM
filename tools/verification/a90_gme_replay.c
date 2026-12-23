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
#include "a90_gme_performance.h"
#include "a90_sidebar_status.h"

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

static int parse_payload(const char *text, uint8_t *output)
{
    size_t len = strlen(text);
    if (len != 8 && len != 10)
        return 0;
    for (size_t offset = 0; offset < len; offset += 2) {
        if (!isxdigit((unsigned char)text[offset]) ||
            !isxdigit((unsigned char)text[offset + 1]))
            return 0;
        char pair[3] = {text[offset], text[offset + 1], '\0'};
        output[offset / 2] = (uint8_t)strtoul(pair, NULL, 16);
    }
    return (int)(len / 2);
}

static void format_reading(char output[64], A90GmeReading reading)
{
    if (reading.remaining_ms)
        snprintf(output, 64, "{\"value\":%.6f,\"remainingMs\":%" PRIu32 "}",
                 reading.value, reading.remaining_ms);
    else
        strcpy(output, "null");
}

static void format_snapshot(char output[256], A90GmeSnapshot snapshot)
{
    char oil[64], boost[64], torque[64];
    format_reading(oil, snapshot.oil_pressure_psi);
    format_reading(boost, snapshot.boost_pressure_psi);
    format_reading(torque, snapshot.engine_torque_nm);
    snprintf(output, 256, "{\"oilPressurePsi\":%s,\"boostPressurePsi\":%s,\"engineTorqueNm\":%s}",
             oil, boost, torque);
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
    A90GmePerformance state = {0};
    a90_gme_performance_begin(&state, 1);
    char line[128];
    unsigned line_number = 0;
    while (fgets(line, sizeof line, stdin)) {
        ++line_number;
        char time_text[21], module_text[4], did_text[5], payload[11], extra;
        uint64_t received, did;
        uint8_t bytes[5];
        uint64_t wall = 0;
        if (directory >= 0) {
            wall = clock_ms(CLOCK_REALTIME);
            now = clock_ms(CLOCK_MONOTONIC);
            if (!wall || !now) {
                fprintf(stderr, "cannot read the telemetry clocks\n");
                return 1;
            }
        }
        if (sscanf(line, "%20s %3s %4s %10s %c", time_text, module_text,
                   did_text, payload, &extra) != 4 ||
            !number(time_text, 10, &received) || received > now ||
            strlen(did_text) != 4 || !number(did_text, 16, &did) ||
            (strcmp(module_text, "PCM") && strcmp(module_text, "TCM"))) {
            fprintf(stderr, "line %u: expected TIMESTAMP_MS PCM|TCM DID_HEX UDS_HEX|-\n", line_number);
            return 2;
        }
        int length = parse_payload(payload, bytes);
        if (!length && strcmp(payload, "-")) {
            fprintf(stderr, "line %u: expected a four- or five-byte UDS response\n", line_number);
            return 2;
        }
        A90GmeModule module = !strcmp(module_text, "PCM") ? A90_GME_PCM : A90_GME_TRANSMISSION;
        a90_gme_performance_receive(&state, 1, module, (uint16_t)did,
                                    length ? bytes : NULL, (size_t)length, received);
        if (directory >= 0) {
            char readings[256], marker[320];
            format_snapshot(readings, a90_gme_performance_snapshot(&state, now, age));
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
        char readings[256];
        format_snapshot(readings, a90_gme_performance_snapshot(&state, now, age));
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
                "       %s --publish STATUS_DIRECTORY MAXIMUM_AGE_MS < correlated-responses\n",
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
