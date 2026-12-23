"""Build and stage the offline A90 projection worker in both app partitions."""

import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

from tools.extraction.ffc_container import parse_manifest
from tools.patching.build_a90_aap_gate import build as build_aap
from tools.patching.build_a90_factory_bridge import build as build_stream


APP_PARTITIONS = {
    "swfl_0000225d": "70d8b53e180879be24d13ba550e08a4028443c92d67ff30cf27613bb77b8bf34",
    "swfl_0000225e": "855d0d2f19b1ab1b8ca748a2a07edcae14d1a7bf00f4ad1864894e224e09023a",
}
AAP = "/aap/bin/bcm_aap"
STREAM = "/media/lib/libh264streaming.so.0.1"
BRIDGE = "/media/lib/liba90_factory_bridge.so"


def dump(image, target, output):
    subprocess.run(["debugfs", "-R", f'dump {target} "{output}"', str(image)],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if not output.is_file():
        raise ValueError(f"{image}: cannot read {target}")


def extract(stock, segment, work, expected_sha):
    payload = work / "original.gz"
    with stock.open("rb") as source, payload.open("wb") as destination:
        source.seek(segment.source_start)
        remaining = segment.length
        while remaining:
            chunk = source.read(min(remaining, 4 << 20))
            if not chunk:
                raise ValueError(f"short read for {segment.short_name} in {stock}")
            destination.write(chunk)
            remaining -= len(chunk)
    image = work / "app.ext4"
    with gzip.open(payload, "rb") as source, image.open("wb") as destination:
        shutil.copyfileobj(source, destination)
    with image.open("rb") as source:
        actual_sha = hashlib.file_digest(source, "sha256").hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"{segment.short_name}: expected A90 ext4 SHA-256 {expected_sha}, got {actual_sha}")
    payload.unlink()
    return image


def stage(stock, manifest, runtime_root, work):
    blocks = {b.block_id: b for b in parse_manifest(manifest).blocks}
    bridge = work / "liba90_factory_bridge.so"
    for block_id, expected_sha in APP_PARTITIONS.items():
        block = blocks.get(block_id)
        segment_name = block_id + "_1EA00000"
        segment = next((s for s in block.segments if s.short_name == segment_name), None) if block else None
        if segment is None:
            raise ValueError(f"{manifest}: missing {segment_name}")

        partition = work / block_id
        partition.mkdir()
        image = extract(stock, segment, partition, expected_sha)
        original_aap = partition / "stock_aap"
        original_stream = partition / "stock_stream"
        dump(image, AAP, original_aap)
        dump(image, STREAM, original_stream)
        aap = partition / "bcm_aap"
        aap.write_bytes(build_aap(original_aap.read_bytes(), dual_profile=True))
        stream = partition / "libh264streaming.so.0.1"
        stream.write_bytes(build_stream(original_stream.read_bytes()))
        if not bridge.exists():
            subprocess.run([sys.executable, "-m", "tools.native.build_a90_factory_bridge",
                            str(original_stream), str(runtime_root / "usr/lib"), str(bridge),
                            "--ipc-libc", str(runtime_root / "lib/libc.so.6")], check=True)

        files = ((aap, AAP, "0100755"), (stream, STREAM, "0100755"), (bridge, BRIDGE, "0100644"))
        script = partition / "install.txt"
        script.write_text(f"rm {AAP}\nrm {STREAM}\n" + "".join(
            f'write "{source}" {target}\nsif {target} mode {mode}\n'
            for source, target, mode in files))
        subprocess.run(["debugfs", "-w", "-f", str(script), str(image)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for source, target, _ in files:
            readback = partition / ("readback-" + source.name)
            dump(image, target, readback)
            if source.read_bytes() != readback.read_bytes():
                raise ValueError(f"{segment_name}: installed file differs at {target}")

        subprocess.run(["e2fsck", "-fn", str(image)], check=True, stdout=subprocess.DEVNULL)
        payload = work / (segment_name + ".gz")
        with payload.open("wb") as destination:
            subprocess.run(["gzip", "-9", "-n", "-c", str(image)], check=True, stdout=destination)
        with payload.open("r+b") as destination:
            destination.seek(9)
            destination.write(b"\xff")
        print(f"    {segment_name}: verified projection files in ext4 ({payload.stat().st_size} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("runtime_root", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    stage(args.stock.resolve(), args.manifest.resolve(), args.runtime_root.resolve(), args.work.resolve())


if __name__ == "__main__":
    main()
