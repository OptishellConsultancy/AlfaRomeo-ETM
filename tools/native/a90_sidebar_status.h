#ifndef A90_SIDEBAR_STATUS_H
#define A90_SIDEBAR_STATUS_H

#include <stddef.h>
#include <stdint.h>

#define A90_SIDEBAR_STATUS_DIR "/var/volatile/tmp/a90-projection-status"

int a90_sidebar_status_open(const char *path);
int a90_status_replace(int directory, const char *name, const char *temporary,
                       const char *contents, size_t length);
int a90_sidebar_status_write(int directory, uint64_t wall_ms);
void a90_sidebar_status_clear(int directory);

#endif
