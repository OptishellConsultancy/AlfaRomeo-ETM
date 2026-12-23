"""Repack an MM-SIGNED-FFC container after replacing one or more segment payloads.

This recomputes every integrity layer that can be reproduced *without any secret*:

  * per-segment 16-bit <CHECKSUM>      -> CRC-16/ARC over the segment's new bytes
  * per-block  <FW-CHECKSUM>           -> SHA-256 over the block's new source bytes
  * <ContainerDigest>/<CDValue>        -> SHA-256 over the whole rebuilt .bin
  * every shifted <SOURCE-ABS-START-ADDRESS> / <SOURCE-START/END-ADDRESS>

It does NOT (and cannot) produce the two authenticating signatures, which require
private keys held off-device by the OEM:

  1. the container-wide enveloped RSA-2048 XML-DSig (manifest <ds:Signature>), and
  2. the per-SWE RSA-1024 signature carried in each partition's 396-byte binary
     trailer (verified by the AandS service's CVerifySweSignature on the secured
     FADO/VMOST node; see docs/A90_Deployment_Integrity_Analysis.md).

The output is therefore an UNAUTHENTICATED CANDIDATE: internally consistent for
integrity layers 1-5, with the signature step left as a labelled placeholder. It
is NOT an installable release and must never be presented as one.

Target start addresses stay fixed. A resized uncompressed payload updates
its target end address and must fit before the next segment in that block.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

if __package__:
    from . import ffc_container as ffc
else:
    import ffc_container as ffc

DS = "{http://www.w3.org/2000/09/xmldsig#}"

# A labelled, non-cryptographic stand-in for the enveloped RSA-2048 SignatureValue.
# It is valid base64 and exactly 256 bytes (the size of a real 2048-bit signature)
# so the document stays structurally well-formed, but it decodes to a plain-text
# warning and carries no authentication. A production build overwrites it with the
# real OEM signature.
_PLACEHOLDER_MSG = (b"UNAUTHENTICATED CANDIDATE - requires FCA/Marelli RSA-2048 "
                    b"private key - NOT an installable release - ")
PLACEHOLDER = base64.b64encode(
    (_PLACEHOLDER_MSG * 4)[:256]).decode()


def _hx(n: int) -> str:
    """Uppercase hex, no 0x, no leading zeros (matches the OEM manifest)."""
    return format(n, "X")


@dataclass
class Replacement:
    block_id: str
    segment_short_name: str
    new_bytes: bytes


def repack(manifest_path: Path, bin_path: Path, replacements: list[Replacement],
           out_bin: Path, out_manifest: Path) -> dict:
    container = ffc.parse_manifest(manifest_path)
    original_size = bin_path.stat().st_size
    if bin_path.resolve() == out_bin.resolve() or manifest_path.resolve() == out_manifest.resolve():
        raise ValueError("repack outputs must be separate from the stock inputs")

    repl = {(r.block_id, r.segment_short_name): r.new_bytes for r in replacements}
    owners = {s.short_name: b.block_id for b in container.blocks for s in b.segments}
    if repl.keys() - {(block, segment) for segment, block in owners.items()}:
        raise ValueError("replacement segment is absent from the manifest")
    if any(not data for data in repl.values()):
        raise ValueError("replacement segments cannot be empty")
    target_ends = {}
    for block in container.blocks:
        address_order = sorted(block.segments, key=lambda segment: segment.target_start)
        for index, segment in enumerate(address_order):
            key = (block.block_id, segment.short_name)
            if key not in repl or len(repl[key]) == segment.length:
                continue
            if ((segment.compression or "").upper() != "NONE" or
                    segment.target_end - segment.target_start + 1 != segment.length):
                raise ValueError(f"cannot resize target range for {segment.short_name}")
            target_end = segment.target_start + len(repl[key]) - 1
            if target_end < segment.target_start or (index + 1 < len(address_order) and
                    target_end >= address_order[index + 1].target_start):
                raise ValueError(f"replacement exceeds target range for {segment.short_name}")
            target_ends[key] = target_end

    # Stream the stock image with bounded reads. Hash new bytes as they are
    # written and record the offsets for the new manifest.
    new_off: dict[str, tuple[int, int]] = {}   # short_name -> (abs_start, abs_end)
    seg_crc: dict[str, int] = {}
    whole_hash = hashlib.sha256()
    block_hashes = {b.block_id: hashlib.sha256() for b in container.blocks}
    with bin_path.open("rb") as original, out_bin.open("wb") as rebuilt:
        for segment in container.segments_in_order():
            block_id = owners[segment.short_name]
            replacement = repl.get((block_id, segment.short_name))
            length = len(replacement) if replacement is not None else segment.length
            start = rebuilt.tell()
            original.seek(segment.source_start)
            crc = 0
            for offset in range(0, length, 4 << 20):
                size = min(length - offset, 4 << 20)
                chunk = (replacement[offset:offset + size] if replacement is not None
                         else original.read(size))
                if len(chunk) != size:
                    raise ValueError(f"short read in stock segment {segment.short_name}")
                rebuilt.write(chunk)
                crc = ffc.crc16_arc(chunk, crc)
                block_hashes[block_id].update(chunk)
                whole_hash.update(chunk)
            seg_crc[segment.short_name] = crc
            new_off[segment.short_name] = (start, rebuilt.tell() - 1)
        new_size = rebuilt.tell()
    # Block checksums follow manifest order, which may differ from file order.
    for block in container.blocks:
        if block.segments == sorted(block.segments, key=lambda segment: segment.source_start):
            continue
        digest = hashlib.sha256()
        with out_bin.open("rb") as rebuilt:
            for segment in block.segments:
                start, end = new_off[segment.short_name]
                rebuilt.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = rebuilt.read(min(remaining, 4 << 20))
                    if not chunk:
                        raise ValueError(f"short read in rebuilt segment {segment.short_name}")
                    digest.update(chunk)
                    remaining -= len(chunk)
        block_hashes[block.block_id] = digest
    block_fw = {block: digest.hexdigest() for block, digest in block_hashes.items()}
    whole = whole_hash.hexdigest()

    # ---- rewrite the manifest XML in place on a parsed tree ----
    tree = etree.parse(str(manifest_path),
                       etree.XMLParser(resolve_entities=False, no_network=True))
    root = tree.getroot()

    for b_el in root.findall("./MM-FFC/FLASH/DATABLOCK"):
        bid = b_el.get("ID")
        block = next(bb for bb in container.blocks if bb.block_id == bid)
        # new block abs start = new abs start of its first (lowest-source) segment
        first = min(block.segments, key=lambda s: s.source_start)
        new_block_abs = new_off[first.short_name][0]
        abs_el = b_el.find('.//SD[@SI="SOURCE-ABS-START-ADDRESS"]')
        abs_el.text = _hx(new_block_abs)
        # segments: relative source addresses + checksum
        for s_el in b_el.findall("./BINARY-SEGMENTS/BINARY-SEGMENT"):
            sn = s_el.findtext("SHORT-NAME")
            a, z = new_off[sn]
            s_el.find("SOURCE-START-ADDRESS").text = _hx(a - new_block_abs)
            s_el.find("SOURCE-END-ADDRESS").text = _hx(z - new_block_abs)
            if (bid, sn) in target_ends:
                s_el.find("TARGET-END-ADDRESS").text = _hx(target_ends[bid, sn])
            s_el.find("CHECKSUM").text = format(seg_crc[sn], "04X")
        # block FW-CHECKSUM
        fw_el = b_el.find(".//FW-CHECKSUM")
        if fw_el is not None:
            fw_el.text = block_fw[bid]

    # container digest
    cd = root.findtext("ContainerDigest/CDValue")
    if cd is not None:
        root.find("ContainerDigest/CDValue").text = whole

    # signature -> labelled placeholder (we cannot and do not forge it)
    sig = root.find(DS + "Signature")
    if sig is not None:
        sv = sig.find(DS + "SignatureValue")
        if sv is not None:
            sv.text = PLACEHOLDER
        sig.addprevious(etree.Comment(
            " UNAUTHENTICATED CANDIDATE: integrity layers recomputed; the "
            "enveloped RSA-2048 container signature below is a PLACEHOLDER. A "
            "production build is signed by the FCA/Marelli signer with the OEM "
            "private key. The per-SWE RSA-1024 partition-trailer signatures are "
            "ALSO not reproduced here. "))

    tree.write(str(out_manifest), xml_declaration=True, encoding="UTF-8")

    return {
        "out_bin": str(out_bin),
        "out_manifest": str(out_manifest),
        "orig_size": original_size,
        "new_size": new_size,
        "delta": new_size - original_size,
        "container_digest": whole,
        "blocks": len(container.blocks),
        "segments_changed": [r.segment_short_name for r in replacements],
    }


def _main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("manifest", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("out_bin", type=Path)
    p.add_argument("out_manifest", type=Path)
    p.add_argument("--replace", action="append", default=[], metavar="BLOCK:SEG:FILE",
                   help="replace segment SEG of block BLOCK with the bytes in FILE")
    args = p.parse_args()

    repls = []
    for spec in args.replace:
        block_id, seg, fpath = spec.split(":", 2)
        repls.append(Replacement(block_id, seg, Path(fpath).read_bytes()))

    import json
    print(json.dumps(repack(args.manifest, args.binary, repls,
                            args.out_bin, args.out_manifest), indent=2))


if __name__ == "__main__":
    _main()
