import hashlib
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NATIVE = ROOT / "tools/native"

SOURCE = r"""
#include <stdio.h>
#include <stdlib.h>
#include "a90_sha256.h"
int main(int argc, char **argv) {
    if (argc == 3) return a90_sha256_file_matches(argv[1], argv[2]) ? 0 : 1;
    unsigned char buffer[1000], digest[32];
    size_t total = 0, n;
    A90Sha256 s;
    a90_sha256_init(&s);
    /* Odd chunk sizes exercise block boundaries. */
    while ((n = fread(buffer, 1, 1 + total % 997, stdin)) > 0) {
        a90_sha256_update(&s, buffer, n);
        total += n;
    }
    a90_sha256_final(&s, digest);
    for (int i = 0; i < 32; ++i) printf("%02x", digest[i]);
    return 0;
}
"""


class Sha256Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        (cls.dir / "test.c").write_text(SOURCE)
        cls.exe = cls.dir / "sha"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(NATIVE),
                        str(cls.dir / "test.c"), str(NATIVE / "a90_sha256.c"), "-o", str(cls.exe)],
                       check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_digest_matches_hashlib_across_block_boundaries(self):
        samples = [b"", b"abc", b"a" * 55, b"a" * 56, b"a" * 64, b"a" * 119,
                   os.urandom(4099), os.urandom(100000)]
        for data in samples:
            out = subprocess.run([str(self.exe)], input=data, capture_output=True, check=True)
            self.assertEqual(out.stdout.decode(), hashlib.sha256(data).hexdigest(), len(data))

    def test_file_match_is_exact(self):
        path = self.dir / "file.bin"
        data = os.urandom(10000)
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        run = lambda *a: subprocess.run([str(self.exe), *a]).returncode
        self.assertEqual(run(str(path), digest), 0)
        self.assertEqual(run(str(path), digest.upper()), 1)
        self.assertEqual(run(str(path), digest[:-1] + ("0" if digest[-1] != "0" else "1")), 1)
        self.assertEqual(run(str(path), digest[:63]), 1)
        self.assertEqual(run(str(self.dir / "missing"), digest), 1)


if __name__ == "__main__":
    unittest.main()
