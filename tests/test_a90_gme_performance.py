import json
import pathlib
import subprocess
import tempfile
import time
import unittest


NATIVE = pathlib.Path(__file__).resolve().parents[1] / "tools/native"


class A90GmePerformanceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = pathlib.Path(temporary.name)
        self.exe = self.directory / "replay"
        subprocess.run([
            "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(NATIVE),
            str(NATIVE.parent / "verification/a90_gme_replay.c"),
            str(NATIVE / "a90_gme_performance.c"),
            str(NATIVE / "a90_sidebar_status.c"), "-o", str(self.exe)
        ], check=True)

    def test_replay_outputs_the_performance_view_contract(self):
        trace = ("1000 PCM 130A 62130A55\n"
                 "1100 PCM 195A 62195A07AA\n"
                 "1120 PCM 1956 62195603F1\n"
                 "1150 TCM 1018 6210180290\n")
        active = subprocess.run([str(self.exe), "1199", "200"], input=trace,
                                capture_output=True, text=True, check=True)
        snapshot = json.loads(active.stdout)
        self.assertAlmostEqual(snapshot["oilPressurePsi"]["value"], 49.3, places=1)
        self.assertAlmostEqual(snapshot["boostPressurePsi"]["value"], 13.8, places=1)
        self.assertEqual(snapshot["engineTorqueNm"], {"value": 156, "remainingMs": 151})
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
                publisher.stdin.write(f"{captured - 6000} TCM 1018 6210180290\n"
                                      f"{captured} PCM 130A 62130A55\n")
                publisher.stdin.flush()
                deadline = time.monotonic() + 2
                snapshot = {}
                while time.monotonic() < deadline:
                    if marker.exists():
                        snapshot = json.loads(marker.read_text())
                        if snapshot["readings"]["oilPressurePsi"] is not None:
                            break
                    time.sleep(0.01)
                readings = snapshot["readings"]
                self.assertAlmostEqual(readings["oilPressurePsi"]["value"], 49.3, places=1)
                self.assertIsNone(readings["engineTorqueNm"])
                self.assertLessEqual(snapshot["publishedAtMs"], time.time_ns() // 1_000_000)
                duplicate = subprocess.run(command, input="", capture_output=True, text=True)
                self.assertNotEqual(duplicate.returncode, 0)
                self.assertTrue(marker.exists())
            finally:
                publisher.stdin.close()
                self.assertEqual(publisher.wait(timeout=3), 0)
        self.assertFalse(marker.exists())

    def test_response_units_freshness_and_disconnect(self):
        source = r'''
#include <assert.h>
#include <math.h>
#include "a90_gme_performance.h"

int main(void)
{
    A90GmePerformance state = {0};
    const uint8_t oil[] = {0x62, 0x13, 0x0a, 0x55};   /* 3.40 bar */
    const uint8_t boost[] = {0x62, 0x19, 0x5a, 0x07, 0xaa}; /* 1962 mbar absolute */
    const uint8_t atmosphere[] = {0x62, 0x19, 0x56, 0x03, 0xf1}; /* 1009 mbar */
    const uint8_t torque[] = {0x62, 0x10, 0x18, 0x02, 0x90}; /* 156 Nm */
    assert(a90_gme_performance_begin(&state, 1));
    assert(!a90_gme_performance_begin(&state, 1));
    assert(a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_OIL_PRESSURE, oil, sizeof oil, 1000));
    assert(a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_BOOST_PRESSURE, boost, sizeof boost, 1100));
    assert(!a90_gme_performance_snapshot(&state, 1100, 200).boost_pressure_psi.remaining_ms);
    assert(a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_ATMOSPHERIC_PRESSURE, atmosphere, sizeof atmosphere, 1120));
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_ENGINE_TORQUE, torque, sizeof torque, 1150));
    assert(a90_gme_performance_receive(&state, 1, A90_GME_TRANSMISSION,
        A90_GME_DID_ENGINE_TORQUE, torque, sizeof torque, 1150));
    A90GmeSnapshot snapshot = a90_gme_performance_snapshot(&state, 1199, 200);
    assert(snapshot.oil_pressure_psi.remaining_ms == 1);
    assert(fabs(snapshot.oil_pressure_psi.value - 49.3128) < 0.001);
    assert(fabs(snapshot.boost_pressure_psi.value - 13.8221) < 0.001);
    assert(snapshot.boost_pressure_psi.remaining_ms == 101);
    assert(snapshot.engine_torque_nm.value == 156);
    assert(snapshot.engine_torque_nm.remaining_ms == 151);

    snapshot = a90_gme_performance_snapshot(&state, 1200, 200);
    assert(!snapshot.oil_pressure_psi.remaining_ms);
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_BOOST_PRESSURE, NULL, 0, 1099));
    assert(a90_gme_performance_snapshot(&state, 1200, 200).boost_pressure_psi.remaining_ms);
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_ATMOSPHERIC_PRESSURE, boost, sizeof boost, 1200));
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_ATMOSPHERIC_PRESSURE, atmosphere, sizeof atmosphere, 1199));
    assert(!a90_gme_performance_snapshot(&state, 1200, 200).boost_pressure_psi.remaining_ms);

    a90_gme_performance_disconnect(&state, 1);
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_OIL_PRESSURE, oil, sizeof oil, 1200));
    assert(!a90_gme_performance_snapshot(&state, 1200, 200).engine_torque_nm.remaining_ms);
    assert(a90_gme_performance_begin(&state, 2));
    assert(!a90_gme_performance_snapshot(&state, 1200, 200).boost_pressure_psi.remaining_ms);
    assert(!a90_gme_performance_receive(&state, 1, A90_GME_PCM,
        A90_GME_DID_OIL_PRESSURE, oil, sizeof oil, 1210));
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as temporary:
            src = pathlib.Path(temporary) / "fixture.c"
            exe = src.with_suffix("")
            src.write_text(source)
            subprocess.run([
                "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(NATIVE),
                str(src), str(NATIVE / "a90_gme_performance.c"), "-o", str(exe)
            ], check=True)
            subprocess.run([str(exe)], check=True)
