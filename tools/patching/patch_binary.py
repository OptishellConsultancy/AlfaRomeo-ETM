"""Apply or reverse explicit, equal-length binary edits with SHA256 guards."""
import argparse
import hashlib
import json
from pathlib import Path

def digest(data):
    return hashlib.sha256(data).hexdigest()

def transform(data, spec, reverse=False):
    source = "patched_sha256" if reverse else "original_sha256"
    target = "original_sha256" if reverse else "patched_sha256"
    if digest(data) != spec[source]:
        raise ValueError("Input SHA256 mismatch")
    result = bytearray(data)
    ranges = []
    for edit in spec["edits"]:
        offset = edit["offset"]
        before = bytes.fromhex(edit["after" if reverse else "before"])
        after = bytes.fromhex(edit["before" if reverse else "after"])
        end = offset + len(before)
        if not before or len(before) != len(after) or offset < 0 or end > len(data):
            raise ValueError("Invalid edit range")
        if any(offset < b and a < end for a,b in ranges):
            raise ValueError("Overlapping edits")
        if data[offset:end] != before:
            raise ValueError("Original bytes mismatch")
        ranges.append((offset,end))
        result[offset:end] = after
    if not ranges or digest(result) != spec[target]:
        raise ValueError("Output verification failed")
    return bytes(result)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("manifest", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--reverse", action="store_true")
    a = p.parse_args()
    result = transform(a.source.read_bytes(), json.loads(a.manifest.read_text()), a.reverse)
    with a.destination.open("xb") as f:
        f.write(result)
    print(digest(result))

if __name__ == "__main__":
    main()
