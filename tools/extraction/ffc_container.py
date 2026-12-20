"""Reusable MM-SIGNED-FFC container library: parse, verify, extract, reassemble.

Read-only with respect to the reference firmware. Works on any Magneti Marelli
Signed FFC manifest (A90 MODELVERSION 2.0.0 and M90 1.0.0 both verified). No
cryptographic signing or verification is performed here; the container-wide
RSA-2048 XML-DSig signature is out of scope for this tool (see
docs/A90_FFC_Patch_Feasibility.md).

Integrity layers this tool reproduces without secrets:
  * per-segment 16-bit <CHECKSUM>  -> CRC-16/ARC of the segment's source bytes
  * per-block  <FW-CHECKSUM>       -> SHA-256 of the block's concatenated source
  * <ContainerDigest>              -> SHA-256 of the whole .bin

"Source bytes" are the bytes as they sit in the .bin (gzip-compressed where
COMPRESSION-METHOD says so); the checksums are over those stored bytes, not the
decompressed target image.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

DS = "{http://www.w3.org/2000/09/xmldsig#}"
SHA256_ALG = "http://www.w3.org/2001/04/xmlenc#sha256"

# CRC-16/ARC: poly 0x8005, init 0x0000, refin/refout true, xorout 0x0000.
# Identified empirically against the A90 reference segment <CHECKSUM> fields
# (reflected poly 0xA001). This is the segment checksum the vendor tool writes.
_ARC_POLY = 0xA001
_ARC_TABLE = []
for _n in range(256):
    _c = _n
    for _ in range(8):
        _c = (_c >> 1) ^ _ARC_POLY if (_c & 1) else (_c >> 1)
    _ARC_TABLE.append(_c & 0xFFFF)


def crc16_arc(data: bytes, crc: int = 0) -> int:
    """CRC-16/ARC over data; pass a running crc to continue across chunks."""
    for b in data:
        crc = (crc >> 8) ^ _ARC_TABLE[(crc ^ b) & 0xFF]
    return crc & 0xFFFF


@dataclass
class Segment:
    short_name: str
    source_start: int   # absolute offset in the .bin
    source_end: int     # absolute, inclusive
    target_start: int
    target_end: int
    compression: str | None
    checksum: int       # declared 16-bit <CHECKSUM>

    @property
    def length(self) -> int:
        return self.source_end - self.source_start + 1


@dataclass
class Block:
    block_id: str
    abs_start: int
    fw_checksum: str | None   # declared <FW-CHECKSUM> (SHA-256 hex) or None
    security_method: str | None
    segments: list[Segment] = field(default_factory=list)


@dataclass
class Container:
    version: str
    blocks: list[Block]
    container_digest: str | None   # declared <ContainerDigest><CDValue>
    sig_value_len: int | None      # decoded <ds:SignatureValue> length in bytes
    has_keyinfo: bool

    def segments_in_order(self) -> list[Segment]:
        segs = [s for b in self.blocks for s in b.segments]
        segs.sort(key=lambda s: s.source_start)
        return segs

    @property
    def expected_size(self) -> int:
        segs = self.segments_in_order()
        return segs[-1].source_end + 1 if segs else 0


def parse_manifest(xml_path: str | Path) -> Container:
    import base64

    root = etree.parse(str(xml_path),
                        etree.XMLParser(resolve_entities=False, no_network=True))
    if root.docinfo.doctype:
        raise ValueError("DOCTYPE not supported")
    node = root.getroot()
    if node.tag != "MM-SIGNED-FFC":
        raise ValueError("Not an MM-SIGNED-FFC manifest")
    version = node.get("MODELVERSION")

    blocks = []
    for b in node.findall("./MM-FFC/FLASH/DATABLOCK"):
        abs_start = int(b.findtext('.//SD[@SI="SOURCE-ABS-START-ADDRESS"]'), 16)
        fw = b.findtext(".//FW-CHECKSUM")
        method = b.findtext(".//SECURITY-METHOD")
        segs = []
        for s in b.findall("./BINARY-SEGMENTS/BINARY-SEGMENT"):
            segs.append(Segment(
                short_name=s.findtext("SHORT-NAME"),
                source_start=abs_start + int(s.findtext("SOURCE-START-ADDRESS"), 16),
                source_end=abs_start + int(s.findtext("SOURCE-END-ADDRESS"), 16),
                target_start=int(s.findtext("TARGET-START-ADDRESS"), 16),
                target_end=int(s.findtext("TARGET-END-ADDRESS"), 16),
                compression=s.findtext("COMPRESSION-METHOD"),
                checksum=int(s.findtext("CHECKSUM"), 16),
            ))
        blocks.append(Block(block_id=b.get("ID"), abs_start=abs_start,
                            fw_checksum=(fw.lower() if fw else None),
                            security_method=method, segments=segs))

    container_digest = node.findtext("ContainerDigest/CDValue")
    sig = node.find(DS + "Signature")
    sig_len = None
    has_keyinfo = False
    if sig is not None:
        sv = sig.findtext(DS + "SignatureValue")
        if sv:
            # SignatureValue is commonly line-wrapped; drop whitespace first.
            # A repacked candidate may carry a non-cryptographic placeholder here
            # (see ffc_repack.py); treat an undecodable value as "length unknown"
            # rather than failing the whole parse.
            try:
                sig_len = len(base64.b64decode("".join(sv.split()), validate=True))
            except Exception:
                sig_len = None
        has_keyinfo = sig.find(DS + "KeyInfo") is not None
    return Container(version=version, blocks=blocks,
                     container_digest=(container_digest.lower() if container_digest else None),
                     sig_value_len=sig_len, has_keyinfo=has_keyinfo)


def verify(container: Container, bin_path: str | Path) -> dict:
    """Recompute every non-cryptographic integrity field and compare."""
    bin_path = Path(bin_path)
    size = bin_path.stat().st_size

    # tiling: segments must cover [0, size) with no gaps/overlaps
    cursor = 0
    tiling_ok = True
    for s in container.segments_in_order():
        if s.source_start != cursor:
            tiling_ok = False
            break
        cursor = s.source_end + 1
    tiling_ok = tiling_ok and cursor == size

    seg_ok = 0
    seg_fail = []
    block_ok = 0
    block_fail = []
    whole = hashlib.sha256()
    with bin_path.open("rb") as f:
        for b in container.blocks:
            block_h = hashlib.sha256()
            for s in b.segments:
                f.seek(s.source_start)
                crc = 0
                remaining = s.length
                while remaining:
                    chunk = f.read(min(remaining, 8 << 20))
                    if not chunk:
                        raise ValueError(f"short read in {s.short_name}")
                    remaining -= len(chunk)
                    crc = crc16_arc(chunk, crc)
                    block_h.update(chunk)
                if crc == s.checksum:
                    seg_ok += 1
                else:
                    seg_fail.append({"segment": s.short_name,
                                     "declared": "%04x" % s.checksum,
                                     "computed": "%04x" % crc})
            if b.fw_checksum is not None:
                if block_h.hexdigest() == b.fw_checksum:
                    block_ok += 1
                else:
                    block_fail.append(b.block_id)
        f.seek(0)
        for chunk in iter(lambda: f.read(8 << 20), b""):
            whole.update(chunk)

    total_segs = sum(len(b.segments) for b in container.blocks)
    return {
        "version": container.version,
        "blocks": len(container.blocks),
        "segments": total_segs,
        "size_bytes": size,
        "size_matches_manifest": size == container.expected_size,
        "tiling_contiguous": tiling_ok,
        "segment_crc16_arc": f"{seg_ok}/{total_segs} match",
        "segment_failures": seg_fail,
        "block_sha256": f"{block_ok}/{sum(1 for b in container.blocks if b.fw_checksum)} match",
        "block_failures": block_fail,
        "container_digest_match": (container.container_digest is not None
                                   and whole.hexdigest() == container.container_digest),
        "signature_value_bytes": container.sig_value_len,
        "signature_keyinfo_present": container.has_keyinfo,
        "rsa_signature": "not verified (out of scope)",
    }


def extract_segments(container: Container, bin_path: str | Path, outdir: str | Path) -> list[Path]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    with Path(bin_path).open("rb") as f:
        for i, s in enumerate(container.segments_in_order()):
            dst = outdir / f"{i:03d}_{s.short_name}.seg"
            f.seek(s.source_start)
            remaining = s.length
            with dst.open("wb") as o:
                while remaining:
                    chunk = f.read(min(remaining, 8 << 20))
                    if not chunk:
                        raise ValueError("short read")
                    remaining -= len(chunk)
                    o.write(chunk)
            written.append(dst)
    return written


def reassemble(container: Container, segdir: str | Path, out_bin: str | Path) -> str:
    """Concatenate segment files (in source-address order) into out_bin.

    Lossless by construction: segments tile the image contiguously. Returns the
    SHA-256 of the result so the caller can compare it to the container digest.
    """
    segdir = Path(segdir)
    out_bin = Path(out_bin)
    h = hashlib.sha256()
    with out_bin.open("wb") as o:
        for i, s in enumerate(container.segments_in_order()):
            src = segdir / f"{i:03d}_{s.short_name}.seg"
            with src.open("rb") as f:
                for chunk in iter(lambda: f.read(8 << 20), b""):
                    o.write(chunk)
                    h.update(chunk)
    return h.hexdigest()


def _main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="recompute all non-crypto integrity fields")
    v.add_argument("manifest", type=Path)
    v.add_argument("binary", type=Path)
    e = sub.add_parser("extract", help="split .bin into per-segment files")
    e.add_argument("manifest", type=Path)
    e.add_argument("binary", type=Path)
    e.add_argument("outdir", type=Path)
    r = sub.add_parser("reassemble", help="rebuild .bin from per-segment files")
    r.add_argument("manifest", type=Path)
    r.add_argument("segdir", type=Path)
    r.add_argument("out_bin", type=Path)
    args = p.parse_args()

    container = parse_manifest(args.manifest)
    if args.cmd == "verify":
        print(json.dumps(verify(container, args.binary), indent=2))
    elif args.cmd == "extract":
        files = extract_segments(container, args.binary, args.outdir)
        print(f"wrote {len(files)} segment files to {args.outdir}")
    elif args.cmd == "reassemble":
        digest = reassemble(container, args.segdir, args.out_bin)
        match = (digest == container.container_digest)
        print(json.dumps({"out": str(args.out_bin), "sha256": digest,
                          "container_digest_match": match}, indent=2))


if __name__ == "__main__":
    _main()
