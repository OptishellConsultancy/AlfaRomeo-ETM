"""Synthetic observations: test qualification logic, not actual firmware."""
import copy
import unittest

from tools.qualification.check_aap_session import SMALL, WIDE, check


def mode(profile, index, owner):
    wide = profile == WIDE
    w, h = profile[1:3]
    active = [w, 480]
    buffer = [w, h] if owner == "compositor" else active
    return [
        {"event": "accept", "index": index},
        {"event": "decoder", "coded": [w, h], "active": active},
        {"event": "frame", "sps": [w, h]},
        {"event": "geometry", "stream_crop": owner == "stream",
         "compositor_crop": owner == "compositor", "buffer": buffer,
         "source": [0, 120 if owner == "compositor" else 0, w, 480],
         "destination": [0, 0, w, 480]},
        {"event": "hmi", "sidebar_hidden": wide},
    ]


def session(panel=(1280, 480), wide=True, owner="compositor"):
    offers = [WIDE, SMALL] if panel == (1280, 480) else [SMALL]
    profile = WIDE if wide else SMALL
    return [
        {"event": "start", "panel": list(panel) if panel else None},
        {"event": "offer", "profiles": [list(p) for p in offers]},
        *mode(profile, offers.index(profile), owner if wide else "none"),
        {"event": "end", "sidebar_restored": True},
    ]


class SessionTests(unittest.TestCase):
    def test_wide_both_crop_alternatives(self):
        for owner in ("compositor", "stream"):
            self.assertEqual(check(session(owner=owner)), 1)

    def test_small_unknown_and_wide_fallback(self):
        for panel in ((800, 480), None, (1024, 600), (1280, 480)):
            self.assertEqual(check(session(panel, False)), 1)

    def test_reselect_and_reconnect(self):
        trace = session()[:-1] + mode(SMALL, 1, "none") + session()[-1:]
        self.assertEqual(check(trace + session(wide=False)), 2)

    def test_incomplete(self):
        for trace in ([], session()[:-1], session()[:3]):
            with self.assertRaises(ValueError):
                check(trace)

    def test_wrong_observations(self):
        cases = [
            (1, "profiles", [list(WIDE)]),
            (2, "index", 2),
            (2, "index", True),
            (3, "coded", [1280, 480]),
            (3, "active", [1280, 720]),
            (4, "sps", [800, 480]),
            (5, "stream_crop", True),
            (5, "compositor_crop", False),
            (5, "buffer", [1280, 480]),
            (5, "source", [0, 0, 1280, 480]),
            (5, "destination", [0, 0, 800, 480]),
            (6, "sidebar_hidden", False),
            (7, "sidebar_restored", False),
        ]
        for index, key, value in cases:
            with self.subTest(key=key):
                trace = copy.deepcopy(session())
                trace[index][key] = value
                with self.assertRaises(ValueError):
                    check(trace)

    def test_early_hmi_and_missing_decoder(self):
        trace = session()
        trace[3], trace[6] = trace[6], trace[3]
        with self.assertRaises(ValueError):
            check(trace)
        trace = session()
        del trace[3]
        with self.assertRaises(ValueError):
            check(trace)

    def test_fallback_cannot_stretch_or_hide_sidebar(self):
        for key, value, index in (("destination", [0, 0, 1280, 480], 5),
                                  ("sidebar_hidden", True, 6)):
            trace = session(wide=False)
            trace[index][key] = value
            with self.assertRaises(ValueError):
                check(trace)
