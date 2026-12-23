from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SidebarStatusTests(unittest.TestCase):
    def test_atomic_status_file(self):
        source = r"""
#include <assert.h>
#include <fcntl.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "a90_sidebar_status.h"

static void check_timestamp(int directory, const char *expected)
{
    char text[32] = {0};
    int fd = openat(directory, "wide", O_RDONLY | O_NOFOLLOW);
    assert(fd >= 0);
    struct stat file;
    assert(fstat(fd, &file) == 0 && (file.st_mode & 0777) == 0600);
    assert(read(fd, text, sizeof text) == (ssize_t)strlen(expected));
    assert(strcmp(text, expected) == 0);
    close(fd);
}

int main(void)
{
    int directory = a90_sidebar_status_open("status");
    assert(directory >= 0);
    assert(a90_sidebar_status_write(directory, 1750000000000ULL));
    check_timestamp(directory, "1750000000000\n");
    assert(a90_sidebar_status_write(directory, 1750000000200ULL));
    check_timestamp(directory, "1750000000200\n");
    a90_sidebar_status_clear(directory);
    assert(faccessat(directory, "wide", F_OK, 0) != 0);
    close(directory);
    assert(chmod("status", 0755) == 0);
    assert(a90_sidebar_status_open("status") < 0);
    assert(symlink("status", "alias") == 0);
    assert(a90_sidebar_status_open("alias") < 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            fixture = directory / "test.c"
            fixture.write_text(source)
            native = ROOT / "tools/native"
            exe = directory / "test"
            subprocess.run(["gcc", "-D_GNU_SOURCE", "-std=c11", "-Wall", "-Wextra",
                            "-Werror", "-I", str(native), str(fixture),
                            str(native / "a90_sidebar_status.c"), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], cwd=directory, check=True, timeout=10)
