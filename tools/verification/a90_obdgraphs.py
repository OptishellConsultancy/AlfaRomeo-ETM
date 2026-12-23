"""Read a validated display snapshot from a 2.0 GME ObdGraphs trip export."""

from bisect import bisect_right
import argparse
import gzip
import json
import math
from pathlib import Path


# ObdMetrics 6fced6dc giulia_2.0_gme.json. The export contains decoded units.
SIGNALS = {
    "7001": "Measured Boost Pressure",
    "7018": "Engine Oil Pressure",
    "7021": "Atmospheric pressure",
    "7028": "Measured Engine Torque",
}
MBAR_PER_PSI = 68.9475729


def reading(series, dictionary, signal, now_ms, max_age_ms):
    record = series.get(signal)
    if record is None:
        return None
    label = dictionary.get(signal)
    if not isinstance(label, str) or label.casefold().split() != SIGNALS[signal].casefold().split():
        raise ValueError(f"unexpected label for signal {signal}: {label!r}")
    stamps, samples = record["t"], record["v"]
    if (len(stamps) != len(samples) or any(type(stamp) is not int for stamp in stamps)
            or any(left > right for left, right in zip(stamps, stamps[1:]))):
        raise ValueError(f"invalid timestamps for signal {signal}")
    index = bisect_right(stamps, now_ms) - 1
    if index < 0:
        return None
    remaining = max_age_ms - (now_ms - stamps[index])
    value = samples[index]
    if remaining <= 0 or value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"invalid reading for signal {signal} at {stamps[index]}")
    return {"value": value, "remainingMs": remaining}


def snapshot(source, elapsed_ms, max_age_ms):
    if elapsed_ms < 0 or not 0 < max_age_ms <= 2147483647:
        raise ValueError("expected elapsed milliseconds >= 0 and maximum age in [1, 2147483647]")
    with gzip.open(source, "rt", encoding="utf-8") as trip_file:
        trip = json.load(trip_file)
    profile = trip["metadata"]["trip.profileLabel"]
    if not isinstance(profile, str) or "2.0 GME" not in profile.upper():
        raise ValueError("expected a 2.0 GME ObdGraphs profile")
    series, dictionary = trip["series"], trip["signal_dictionary"]
    starts = [row["t"][0] for row in series.values() if row["t"]]
    if not starts or any(type(start) is not int for start in starts):
        raise ValueError("the trip contains no valid sample timestamps")
    now_ms = min(starts) + elapsed_ms
    pressure, oil, atmosphere, torque = (
        reading(series, dictionary, signal, now_ms, max_age_ms) for signal in SIGNALS
    )
    if oil is not None:
        oil["value"] *= 1000 / MBAR_PER_PSI
    boost = None
    if pressure is not None and atmosphere is not None and atmosphere["value"] > 0:
        boost = {
            "value": (pressure["value"] - atmosphere["value"]) / MBAR_PER_PSI,
            "remainingMs": min(pressure["remainingMs"], atmosphere["remainingMs"]),
        }
    return {"oilPressurePsi": oil, "boostPressurePsi": boost, "engineTorqueNm": torque}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("elapsed_ms", type=int, help="time since the first record in the trip")
    parser.add_argument("max_age_ms", type=int, help="maximum age of each reading")
    args = parser.parse_args()
    try:
        print(json.dumps(snapshot(args.export, args.elapsed_ms, args.max_age_ms)))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Cannot read trip snapshot: {error}\n")
