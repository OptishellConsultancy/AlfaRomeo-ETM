import json
import pathlib
import subprocess
import tempfile
import time
import unittest

NATIVE = pathlib.Path(__file__).resolve().parents[1] / "tools/native"

# All-centered CGyro_Data object-field bytes (offset +0x7c..+0x88, 13 bytes):
# lateral/longitudinal/yaw raw = 2048 (0x0800, little-endian), slope raw = 128
# (0x80), no failure flags set. See docs/A90_Gyro_Native_Contract.md.
CENTERED_HEX = "00000008000000080000000880"


class A90GyroNativeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = pathlib.Path(temporary.name)
        self.exe = self.directory / "replay"
        subprocess.run([
            "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(NATIVE),
            str(NATIVE.parent / "verification/a90_gyro_replay.c"),
            str(NATIVE / "a90_gyro_native.c"),
            str(NATIVE / "a90_sidebar_status.c"), "-o", str(self.exe)
        ], check=True)

    def test_replay_outputs_the_gyro_view_contract(self):
        # lateral_raw = 2048 + 1024 = 3072 (0x0c00); the rest stay centered.
        trace = "1000 0000000c000000080000000880\n"
        active = subprocess.run([str(self.exe), "1199", "200"], input=trace,
                                capture_output=True, text=True, check=True)
        snapshot = json.loads(active.stdout)
        self.assertAlmostEqual(snapshot["lateralG"]["value"], 0.75, places=4)
        self.assertEqual(snapshot["lateralG"]["remainingMs"], 1)
        self.assertEqual(snapshot["longitudinalG"], {"value": 0.0, "remainingMs": 1})
        self.assertEqual(snapshot["yawRate"], {"value": 0.0, "remainingMs": 1})
        self.assertEqual(snapshot["slope"], {"value": 0.0, "remainingMs": 1})
        expired = subprocess.run([str(self.exe), "1400", "200"], input=trace,
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(expired.stdout), dict.fromkeys(snapshot))

    def test_publish_clears_snapshot_on_source_disconnect(self):
        status = self.directory / "status"
        marker = status / "performance"
        command = [str(self.exe), "--publish", str(status), "5000"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, text=True) as publisher:
            try:
                captured = time.monotonic_ns() // 1_000_000
                publisher.stdin.write(f"{captured} {CENTERED_HEX}\n")
                publisher.stdin.flush()
                deadline = time.monotonic() + 2
                snapshot = {}
                while time.monotonic() < deadline:
                    if marker.exists():
                        snapshot = json.loads(marker.read_text())
                        if snapshot["readings"]["lateralG"] is not None:
                            break
                    time.sleep(0.01)
                readings = snapshot["readings"]
                self.assertEqual(readings["lateralG"]["value"], 0.0)
                self.assertEqual(readings["slope"]["value"], 0.0)
                self.assertLessEqual(snapshot["publishedAtMs"], time.time_ns() // 1_000_000)
                duplicate = subprocess.run(command, input="", capture_output=True, text=True)
                self.assertNotEqual(duplicate.returncode, 0)
                self.assertTrue(marker.exists())
            finally:
                publisher.stdin.close()
                self.assertEqual(publisher.wait(timeout=3), 0)
        self.assertFalse(marker.exists())

    def test_decode_scale_and_failure_flags(self):
        source = r'''
#include <assert.h>
#include <math.h>
#include <string.h>
#include "a90_gyro_native.h"

int main(void)
{
    A90GyroNative state = {0};
    /* centered: all raw = 2048/128, no failures */
    uint8_t centered[A90_GYRO_NATIVE_FIELD_BYTES] = {
        0x00, 0x00, 0x00, 0x08,
        0x00, 0x00, 0x00, 0x08,
        0x00, 0x00, 0x00, 0x08,
        0x80
    };
    /* lateral_raw += 1024 counts -> exactly +0.75 g at full scale 1.5 g */
    uint8_t lateral_offset[A90_GYRO_NATIVE_FIELD_BYTES];
    memcpy(lateral_offset, centered, sizeof centered);
    lateral_offset[2] = 0x00; lateral_offset[3] = 0x0c; /* 3072 */

    /* per-field failure flag nulls only that field */
    uint8_t lateral_failed[A90_GYRO_NATIVE_FIELD_BYTES];
    memcpy(lateral_failed, centered, sizeof centered);
    lateral_failed[0] = 1;

    A90GyroNativeRaw raw;
    assert(a90_gyro_native_decode(centered, sizeof centered, &raw));
    assert(raw.lateral_raw == 2048 && raw.longitudinal_raw == 2048 &&
           raw.yaw_raw == 2048 && raw.slope_raw == 128);
    assert(!raw.lateral_failure && !raw.longitudinal_failure && !raw.yaw_failure);
    assert(!a90_gyro_native_decode(centered, A90_GYRO_NATIVE_FIELD_BYTES - 1, &raw));

    assert(a90_gyro_native_begin(&state, 1));
    assert(!a90_gyro_native_begin(&state, 1));

    assert(a90_gyro_native_receive(&state, 1, centered, sizeof centered, 1000));
    A90GyroSnapshot snapshot = a90_gyro_native_snapshot(&state, 1000, 200);
    assert(snapshot.lateral_g.value == 0.0 && snapshot.lateral_g.remaining_ms == 200);
    assert(snapshot.slope_percent.value == 0.0 && snapshot.slope_percent.remaining_ms == 200);

    assert(a90_gyro_native_receive(&state, 1, lateral_offset, sizeof lateral_offset, 1050));
    snapshot = a90_gyro_native_snapshot(&state, 1050, 200);
    assert(fabs(snapshot.lateral_g.value - 0.75) < 0.0001);
    assert(snapshot.lateral_g.remaining_ms == 200);

    assert(a90_gyro_native_receive(&state, 1, lateral_failed, sizeof lateral_failed, 1100));
    snapshot = a90_gyro_native_snapshot(&state, 1100, 200);
    assert(snapshot.lateral_g.remaining_ms == 0);       /* only the failed field nulls */
    assert(snapshot.longitudinal_g.remaining_ms == 200);
    assert(snapshot.yaw_deg_s.remaining_ms == 200);
    assert(snapshot.slope_percent.remaining_ms == 200);

    /* age past maximum_age_ms nulls everything */
    snapshot = a90_gyro_native_snapshot(&state, 1301, 200);
    assert(!snapshot.lateral_g.remaining_ms && !snapshot.longitudinal_g.remaining_ms &&
           !snapshot.yaw_deg_s.remaining_ms && !snapshot.slope_percent.remaining_ms);

    a90_gyro_native_disconnect(&state, 1);
    assert(!a90_gyro_native_receive(&state, 1, centered, sizeof centered, 1400));
    assert(a90_gyro_native_begin(&state, 2));
    assert(!a90_gyro_native_snapshot(&state, 1400, 200).lateral_g.remaining_ms);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as temporary:
            src = pathlib.Path(temporary) / "fixture.c"
            exe = src.with_suffix("")
            src.write_text(source)
            subprocess.run([
                "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(NATIVE),
                str(src), str(NATIVE / "a90_gyro_native.c"), "-o", str(exe)
            ], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
