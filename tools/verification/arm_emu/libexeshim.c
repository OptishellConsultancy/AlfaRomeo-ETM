/* Test shim: make the guard's read of /proc/self/exe return a chosen file,
   so we can emulate "running inside hmi_desktop_manager" without its full
   dependency tree. Redirects open/open64/readlink for that one path only.
   Deliberately avoids <fcntl.h> so its open->open64 __asm__ redirect does
   not rename our definitions. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <sys/types.h>

ssize_t readlink(const char *, char *, size_t);

/* Trace who calls abort() so we can map it to a companion function. */
void abort(void)
{
    void *ra = __builtin_return_address(0);
    fprintf(stderr, "[shim] abort() called, return address = %p\n", ra);
    _Exit(42);
}

static const char *redir(const char *path)
{
    if (path && strcmp(path, "/proc/self/exe") == 0) {
        const char *f = getenv("FAKE_EXE");
        if (f && *f) {
            fprintf(stderr, "[shim] /proc/self/exe -> %s\n", f);
            return f;
        }
    }
    return path;
}

int open(const char *path, int flags, int mode)
{
    static int (*real)(const char *, int, int);
    if (!real) real = dlsym(RTLD_NEXT, "open");
    return real(redir(path), flags, mode);
}

int open64(const char *path, int flags, int mode)
{
    static int (*real)(const char *, int, int);
    if (!real) real = dlsym(RTLD_NEXT, "open64");
    return real(redir(path), flags, mode);
}

ssize_t readlink(const char *path, char *buf, size_t bufsiz)
{
    static ssize_t (*real)(const char *, char *, size_t);
    if (!real) real = dlsym(RTLD_NEXT, "readlink");
    if (path && strcmp(path, "/proc/self/exe") == 0) {
        const char *f = getenv("FAKE_EXE");
        if (f && *f) {
            size_t n = strlen(f);
            if (n > bufsiz) n = bufsiz;
            memcpy(buf, f, n);
            return (ssize_t)n;
        }
    }
    return real(path, buf, bufsiz);
}
