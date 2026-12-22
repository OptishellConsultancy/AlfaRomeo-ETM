"""Extract a built A90 HMI and create a standalone desktop preview in WSL/Linux."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree
import zlib


HMI = "/data/HTML5"
FILES = {
    "performance.html": "html/apps/performance/performance.html",
    "performance.css": "html/apps/performance/performance.css",
    "performance.js": "html/apps/performance/performance.js",
    "projection.html": "html/projection/androidauto.html",
    "projection.css": "css/projection/projection.css",
    "sidebar.css": "css/projection/a90-sidebar.css",
    "sidebar.js": "js/hlf/projection/a90-sidebar.js",
    "jquery.js": "js/lib/jquery.js",
    "placeholder.png": "img/88/d/common/spotlight/spotlight-androidauto.png",
}


def extract_hmi(firmware, manifest, image):
    tree = ElementTree.parse(manifest)
    block = tree.find(".//DATABLOCK[@ID='swfl_0000225f']")
    if block is None:
        raise ValueError("manifest has no A90 HMI block swfl_0000225f")
    segments = block.findall("./BINARY-SEGMENTS/BINARY-SEGMENT")
    segment = next((item for item in segments
                    if item.findtext("SHORT-NAME") == "swfl_0000225f_41800000"), None)
    if segment is None:
        raise ValueError("manifest has no swfl_0000225f_41800000 HMI payload")
    base = int(block.findtext(".//SD[@SI='SOURCE-ABS-START-ADDRESS']"), 16)
    firmware_size = firmware.stat().st_size
    decoder = zlib.decompressobj(31)
    digest = hashlib.sha256()
    block_digest = hashlib.sha256()
    with firmware.open("rb") as source, image.open("wb") as sink:
        for item in segments:
            start = base + int(item.findtext("SOURCE-START-ADDRESS"), 16)
            end = base + int(item.findtext("SOURCE-END-ADDRESS"), 16)
            if not 0 <= start <= end < firmware_size:
                raise ValueError("HMI payload offsets fall outside the candidate")
            remaining = end - start + 1
            source.seek(start)
            while remaining:
                chunk = source.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ValueError("truncated HMI payload")
                block_digest.update(chunk)
                if item is segment:
                    sink.write(decoder.decompress(chunk))
                    digest.update(chunk)
                remaining -= len(chunk)
    expected = block.findtext(".//FW-CHECKSUM")
    if not decoder.eof or not expected or block_digest.hexdigest() != expected.strip().lower():
        raise ValueError("HMI payload does not match the supplied manifest")
    return digest.hexdigest()


def read_assets(image, directory):
    commands = directory / "extract.txt"
    commands.write_text("".join(f'dump {HMI}/{path} "{directory / name}"\n'
                                for name, path in FILES.items()), encoding="utf-8")
    subprocess.run(["debugfs", "-f", str(commands), str(image)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    assets = {}
    for name, path in FILES.items():
        source = directory / name
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f"candidate has no {HMI}/{path}")
        assets[name] = source.read_bytes()
    return assets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, default=Path("build/a90-desktop-preview.html"))
    args = parser.parse_args()

    try:
        with tempfile.TemporaryDirectory(prefix="a90-preview-") as temporary:
            directory = Path(temporary)
            image = directory / "hmi.ext4"
            digest = extract_hmi(args.firmware, args.manifest, image)
            files = read_assets(image, directory)
        data = {name: contents.decode("utf-8") for name, contents in files.items()
                if name != "placeholder.png"}
        data["placeholder.png"] = base64.b64encode(files["placeholder.png"]).decode("ascii")
        data["candidate"] = args.firmware.name
        data["hmiSha256"] = digest
        template = Path(__file__).with_name("a90_hmi_preview.html").read_text(encoding="utf-8")
        encoded = json.dumps(data).replace("<", "\\u003c")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(template.replace("__A90_BUILD_ASSETS__", encoded), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError,
            zlib.error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Preview failed: {error}\n")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
