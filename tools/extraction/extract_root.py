"""Extract the known ETM 090.000.061 root UBI without modifying firmware."""
import argparse
import hashlib
from pathlib import Path
import zlib

OFFSET = 0x1028A411
LENGTH = 0x4CBECA9 - 9 + 1
EXPECTED = "cef530336d25e82a22e7ba1af7f7e2285fa0e90a53fb93bf350dd437c5b8a80e"

def extract(source, destination):
    if source.resolve() == destination.resolve():
        raise ValueError("Input and output must differ")
    with source.open("rb") as f:
        f.seek(OFFSET)
        compressed = f.read(LENGTH)
    if len(compressed) != LENGTH:
        raise ValueError("Truncated segment")
    decoder = zlib.decompressobj(31)
    data = decoder.decompress(compressed)
    if not decoder.eof or len(data) != 104857600 or data[:4] != b"UBI#" or hashlib.sha256(data).hexdigest() != EXPECTED:
        raise ValueError("Root image verification failed")
    with destination.open("xb") as f:
        f.write(data)
    print(EXPECTED, destination)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    extract(args.source, args.destination)
