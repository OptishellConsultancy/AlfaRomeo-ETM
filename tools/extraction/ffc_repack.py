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

Target (flash) addresses are never changed; only source (file) layout moves.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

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
    orig = bin_path.read_bytes()

    # Index replacements by (block_id, segment short name).
    repl = {(r.block_id, r.segment_short_name): r.new_bytes for r in replacements}

    # Walk segments in source order, build the new image, and record new source
    # offsets for every segment so we can rewrite the manifest.
    segs = container.segments_in_order()
    new_image = bytearray()
    new_off: dict[str, tuple[int, int]] = {}   # short_name -> (abs_start, abs_end)
    for s in segs:
        # which block owns this segment?
        owner = next(b for b in container.blocks if s in b.segments)
        key = (owner.block_id, s.short_name)
        if key in repl:
            data = repl[key]
        else:
            data = orig[s.source_start:s.source_end + 1]
        start = len(new_image)
        new_image += data
        new_off[s.short_name] = (start, start + len(data) - 1)

    out_bin.write_bytes(new_image)

    # Recompute per-segment CRC-16/ARC and per-block SHA-256 over the NEW bytes.
    seg_crc: dict[str, int] = {}
    block_fw: dict[str, str] = {}
    for b in container.blocks:
        h = hashlib.sha256()
        for s in b.segments:
            a, z = new_off[s.short_name]
            chunk = bytes(new_image[a:z + 1])
            seg_crc[s.short_name] = ffc.crc16_arc(chunk, 0)
            h.update(chunk)
        block_fw[b.block_id] = h.hexdigest()

    whole = hashlib.sha256(new_image).hexdigest()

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
        "orig_size": len(orig),
        "new_size": len(new_image),
        "delta": len(new_image) - len(orig),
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
