#ifndef A90_SHA256_H
#define A90_SHA256_H
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint32_t h[8];
    uint64_t length;
    unsigned char block[64];
    size_t used;
} A90Sha256;

void a90_sha256_init(A90Sha256 *s);
void a90_sha256_update(A90Sha256 *s, const void *data, size_t size);
void a90_sha256_final(A90Sha256 *s, unsigned char digest[32]);
/* 1 only when the whole file was read and matches the lowercase hex digest. */
int a90_sha256_file_matches(const char *path, const char *hex);
#endif
