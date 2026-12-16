"""Offline checker for ordered, normalized Android Auto session observations.

This does not collect traces or run ETM code. See docs/B66_Backport.md for the
observation contract. Do not infer one observation from another.
"""
import argparse
import json
from pathlib import Path

SMALL = (1, 800, 480, 0, 0)
WIDE = (2, 1280, 720, 0, 240)
PANEL_WIDE = (1280, 480)
PANEL_SMALL = (800, 480)


def expected_geometry(profile, owner):
    _, width, height, margin_x, margin_y = profile
    active = (width - margin_x, height - margin_y)
    if profile == SMALL:
        if owner != "none":
            raise ValueError("fallback must not crop")
        return active, (0, 0, *active), (0, 0, *active)
    if owner == "stream":
        return active, (0, 0, *active), (0, 0, *active)
    if owner == "compositor":
        return (width, height), (margin_x // 2, margin_y // 2, *active), (0, 0, *active)
    raise ValueError("wide profile needs exactly one crop owner")


def check(events):
    """Raise ValueError on incomplete, inconsistent or out-of-order evidence."""
    if not isinstance(events, list):
        raise ValueError("expected a list of observations")
    panel = offered = accepted = decoded = geometry = None

    phase = "idle"
    session_count = 0

    def require(condition, reason):
        if not condition:
            raise ValueError(f"observation {index} ({kind}): {reason}")

    for index, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise ValueError(f"observation {index}: expected object")
        kind = event.get("event")
        if kind == "start":
            require(phase == "idle", "previous session not ended")
            # Unknown detection must retain factory profile.
            raw = event.get("panel")
            panel = tuple(raw) if isinstance(raw, list) else None
            offered = accepted = decoded = geometry = None
            phase = "started"
        elif kind == "offer":
            require(phase == "started", "offer must follow start")
            expected = [WIDE, SMALL] if panel == PANEL_WIDE else [SMALL]
            require(event.get("profiles") == [list(p) for p in expected],
                    "incorrect advertised profiles or margins")
            offered = expected
            phase = "offered"
        elif kind == "accept":
            require(phase in ("offered", "visible"), "unexpected selection")
            idx = event.get("index")
            require(type(idx) is int and 0 <= idx < len(offered), "unadvertised profile index")
            accepted = offered[idx]
            decoded = geometry = None
            phase = "accepted"
        elif kind == "decoder":
            require(phase == "accepted", "decoder must follow acceptance")
            _, w, h, mx, my = accepted
            require(event.get("coded") == [w, h] and event.get("active") == [w-mx, h-my],
                    "decoder reconfiguration disagrees with selection")
            decoded = accepted
            phase = "decoded"
        elif kind == "frame":
            require(phase == "decoded", "frame before decoder confirmation")
            require(event.get("sps") == list(decoded[1:3]), "encoded frame disagrees with selected profile")
            phase = "framed"
        elif kind == "geometry":
            require(phase == "framed", "geometry before accepted stream evidence")
            # Both flags are observations from distinct layers, not an inferred owner.
            stream = event.get("stream_crop")
            compositor = event.get("compositor_crop")
            require(type(stream) is bool and type(compositor) is bool, "missing crop observations")
            require(not (stream and compositor), "double crop")
            owner = "stream" if stream else "compositor" if compositor else "none"
            try:
                buffer, source, destination = expected_geometry(accepted, owner)
            except ValueError as exc:
                require(False, str(exc))
            require(event.get("buffer") == list(buffer), "wrong presented buffer")
            require(event.get("source") == list(source), "wrong source rectangle")
            require(event.get("destination") == list(destination), "wrong destination rectangle")
            geometry = accepted
            phase = "ready"
        elif kind == "hmi":
            require(phase == "ready", "HMI before confirmed geometry")
            require(type(event.get("sidebar_hidden")) is bool, "missing HMI observation")
            require(event["sidebar_hidden"] == (geometry == WIDE), "sidebar does not match accepted mode")
            phase = "visible"
        elif kind == "end":
            require(phase == "visible", "session ended without complete qualification")
            require(event.get("sidebar_restored") is True, "factory HMI not restored")
            session_count += 1
            phase = "idle"
        else:
            require(False, "unknown event")
    if phase != "idle" or session_count == 0:
        raise ValueError("no complete session or missing end observation")
    return session_count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        count = check(json.loads(args.trace.read_text()))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    print(f"PASS: {count} complete observed session(s); limited to projection geometry")


if __name__ == "__main__":
    main()
