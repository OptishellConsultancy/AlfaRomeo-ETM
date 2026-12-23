import gzip
import json
import tempfile
import unittest
from pathlib import Path

from tools.verification.a90_obdgraphs import snapshot


class ObdGraphsSnapshotTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "trip.log"

    def write_trip(self, records):
        dictionary = {signal: item[0] for signal, item in records.items()}
        series = {signal: {"t": item[1], "v": item[2]} for signal, item in records.items()}
        with gzip.open(self.source, "wt", encoding="utf-8") as output:
            json.dump({"metadata": {"trip.profileLabel": "Alfa 2.0 GME"},
                       "signal_dictionary": dictionary, "series": series}, output)

    def test_measured_intake_does_not_substitute_for_boost(self):
        self.write_trip({"7005": ("Measured Intake Pressure", [1000], [2490]),
                         "7028": ("Measured Engine Torque", [1050, 1200], [156, 200])})
        self.assertEqual(snapshot(self.source, 100, 200), {
            "oilPressurePsi": None, "boostPressurePsi": None,
            "engineTorqueNm": {"value": 156, "remainingMs": 150},
        })
        self.assertEqual(snapshot(self.source, 400, 200), {
            "oilPressurePsi": None, "boostPressurePsi": None, "engineTorqueNm": None,
        })

    def test_gauge_boost_uses_the_shorter_pressure_lifetime(self):
        self.write_trip({"7001": ("Measured Boost Pressure", [1050], [1962]),
                         "7018": ("Engine Oil Pressure", [1100], [3.40]),
                         "7021": ("Atmospheric Pressure", [1000], [1009])})
        readings = snapshot(self.source, 120, 200)
        self.assertAlmostEqual(readings["boostPressurePsi"]["value"], 13.82, places=2)
        self.assertEqual(readings["boostPressurePsi"]["remainingMs"], 80)
        self.assertAlmostEqual(readings["oilPressurePsi"]["value"], 49.31, places=2)
        self.assertIsNone(snapshot(self.source, 200, 200)["boostPressurePsi"])

    def test_wrong_logger_mapping_is_rejected(self):
        self.write_trip({"7028": ("Target Engine Torque", [1000], [200])})
        with self.assertRaisesRegex(ValueError, "unexpected label for signal 7028"):
            snapshot(self.source, 0, 200)
