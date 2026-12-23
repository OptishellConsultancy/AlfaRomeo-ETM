#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_sidebar_status.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>

#if defined(__arm__) && defined(__GLIBC__)
/* ARM glibc 2.23 exports the versioned stat entry, with version 3 for
 * the 32-bit userspace stat structure used by this build. */
extern int __fxstat(int, int, struct stat *);
static int directory_stat(int fd, struct stat *st) { return __fxstat(3, fd, st); }
#else
static int directory_stat(int fd, struct stat *st) { return fstat(fd, st); }
#endif

int a90_sidebar_status_open(const char *path)
{
    if (mkdir(path, 0700) != 0 && errno != EEXIST)
        return -1;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        return -1;
    struct stat st;
    if (directory_stat(fd, &st) == 0 && S_ISDIR(st.st_mode) &&
        st.st_uid == geteuid() && (st.st_mode & 07777) == 0700)
        return fd;
    close(fd);
    return -1;
}

void a90_sidebar_status_clear(int directory)
{
    (void)unlinkat(directory, "wide", 0);
}

int a90_status_replace(int directory, const char *name, const char *temporary,
                       const char *contents, size_t length)
{
    (void)unlinkat(directory, temporary, 0);
    int fd = openat(directory, temporary,
                    O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return 0;
    ssize_t count = write(fd, contents, length);
    int closed = close(fd);
    if (count >= 0 && (size_t)count == length && closed == 0 &&
        renameat(directory, temporary, directory, name) == 0)
        return 1;
    (void)unlinkat(directory, temporary, 0);
    return 0;
}

int a90_sidebar_status_write(int directory, uint64_t wall_ms)
{
    char line[32];
    int length = snprintf(line, sizeof line, "%" PRIu64 "\n", wall_ms);
    return wall_ms && length > 0 && (size_t)length < sizeof line &&
        a90_status_replace(directory, "wide", ".wide.next", line, (size_t)length);
}
