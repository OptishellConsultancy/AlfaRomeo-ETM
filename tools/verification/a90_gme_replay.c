#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "a90_gme_performance.h"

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

static void print_reading(const char *name, A90GmeReading reading)
{
    printf("\"%s\":", name);
    if (reading.remaining_ms)
        printf("{\"value\":%.6f,\"remainingMs\":%" PRIu32 "}",
               reading.value, reading.remaining_ms);
    else
        printf("null");
}

int main(int argc, char **argv)
{
    uint64_t now, age;
    if (argc != 3 || !number(argv[1], 10, &now) || !number(argv[2], 10, &age) ||
        age == 0 || age > INT32_MAX) {
        fprintf(stderr, "usage: %s NOW_MS MAXIMUM_AGE_MS < trace.txt\n", argv[0]);
        return 2;
    }

    A90GmePerformance state = {0};
    a90_gme_performance_begin(&state, 1);
    char line[128];
    unsigned line_number = 0;
    while (fgets(line, sizeof line, stdin)) {
        ++line_number;
        char time_text[21], module_text[4], did_text[5], payload[11], extra;
        uint64_t received, did;
        uint8_t bytes[5];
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
    }
    if (ferror(stdin)) {
        perror("read telemetry trace");
        return 1;
    }
    A90GmeSnapshot snapshot = a90_gme_performance_snapshot(&state, now, (uint32_t)age);
    putchar('{');
    print_reading("oilPressurePsi", snapshot.oil_pressure_psi);
    putchar(',');
    print_reading("boostPressurePsi", snapshot.boost_pressure_psi);
    putchar(',');
    print_reading("engineTorqueNm", snapshot.engine_torque_nm);
    puts("}");
    return 0;
}
