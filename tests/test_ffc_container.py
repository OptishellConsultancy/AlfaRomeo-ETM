"""Tests for the reusable MM-SIGNED-FFC container library.

Uses a synthetic fixture (no proprietary firmware) to exercise parse, verify,
extract and lossless reassembly. A CRC-16/ARC known-answer vector anchors the
checksum implementation independently of the round-trip.
"""
import base64
import hashlib
import tempfile
import unittest
from pathlib import Path

from lxml import etree

from tools.extraction.ffc_container import (
    crc16_arc, parse_manifest, verify, extract_segments, reassemble,
)
from tools.extraction.ffc_repack import Replacement, repack

_SIG_RAW = base64.b64encode(b"\xA5" * 256).decode()  # 256 bytes -> RSA-2048 size
# Line-wrap like real manifests do, to exercise whitespace handling.
SIG_B64 = "\n" + "\n".join(_SIG_RAW[i:i + 64] for i in range(0, len(_SIG_RAW), 64)) + "\n"


def _segment_xml(name, s_start, s_end, t_start, t_end, checksum):
    return (
        "<BINARY-SEGMENT>"
        f"<SHORT-NAME>{name}</SHORT-NAME>"
        f"<SOURCE-START-ADDRESS>{s_start:#x}</SOURCE-START-ADDRESS>"
        f"<SOURCE-END-ADDRESS>{s_end:#x}</SOURCE-END-ADDRESS>"
        f"<TARGET-START-ADDRESS>{t_start:#x}</TARGET-START-ADDRESS>"
        f"<TARGET-END-ADDRESS>{t_end:#x}</TARGET-END-ADDRESS>"
        "<COMPRESSION-METHOD>none</COMPRESSION-METHOD>"
        f"<CHECKSUM>{checksum:04x}</CHECKSUM>"
        "</BINARY-SEGMENT>"
    )


def _build_fixture(tmp: Path):
    """Two blocks, three segments, tiling [0,24). Returns (manifest, binary)."""
    data = bytes((i * 37 + 11) & 0xFF for i in range(24))

    # block0 base 0: seg0 [0,10), seg1 [10,16); block1 base 16: seg2 [16,24)
    def seg_cksum(a, b):
        return crc16_arc(data[a:b])

    blocks_xml = []
    # block 0
    b0 = data[0:16]
    seg0 = _segment_xml("seg0", 0x0, 0x9, 0x0, 0x9, seg_cksum(0, 10))
    seg1 = _segment_xml("seg1", 0xA, 0xF, 0xA, 0xF, seg_cksum(10, 16))
    blocks_xml.append(
        '<DATABLOCK ID="blk0">'
        '<SD SI="SOURCE-ABS-START-ADDRESS">0x0</SD>'
        "<SECURITY><SECURITY-METHOD>SHA256</SECURITY-METHOD>"
        f"<FW-CHECKSUM>{hashlib.sha256(b0).hexdigest()}</FW-CHECKSUM></SECURITY>"
        f"<BINARY-SEGMENTS>{seg0}{seg1}</BINARY-SEGMENTS></DATABLOCK>"
    )
    # block 1 (base 16)
    b1 = data[16:24]
    seg2 = _segment_xml("seg2", 0x0, 0x7, 0x0, 0x7, seg_cksum(16, 24))
    blocks_xml.append(
        '<DATABLOCK ID="blk1">'
        '<SD SI="SOURCE-ABS-START-ADDRESS">0x10</SD>'
        "<SECURITY><SECURITY-METHOD>SHA256</SECURITY-METHOD>"
        f"<FW-CHECKSUM>{hashlib.sha256(b1).hexdigest()}</FW-CHECKSUM></SECURITY>"
        f"<BINARY-SEGMENTS>{seg2}</BINARY-SEGMENTS></DATABLOCK>"
    )

    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<MM-SIGNED-FFC MODELVERSION="2.0.0">'
        '<MM-FFC><FLASH ID="TEST">'
        + "".join(blocks_xml) +
        "</FLASH></MM-FFC>"
        f"<ContainerDigest><CDValue>{hashlib.sha256(data).hexdigest()}</CDValue>"
        '<CDMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/></ContainerDigest>'
        '<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#">'
        f"<ds:SignatureValue>{SIG_B64}</ds:SignatureValue></ds:Signature>"
        "</MM-SIGNED-FFC>"
    )
    mpath = tmp / "fixture_ffc.xml"
    bpath = tmp / "fixture.bin"
    mpath.write_text(manifest, encoding="utf-8")
    bpath.write_bytes(data)
    return mpath, bpath, data


class Crc16ArcKnownAnswer(unittest.TestCase):
    def test_check_vector(self):
        # Standard CRC-16/ARC check value for b"123456789" is 0xBB3D.
        self.assertEqual(crc16_arc(b"123456789"), 0xBB3D)

    def test_chunked_equals_whole(self):
        blob = bytes(range(256)) * 3
        whole = crc16_arc(blob)
        running = 0
        for i in range(0, len(blob), 7):
            running = crc16_arc(blob[i:i + 7], running)
        self.assertEqual(running, whole)


class FfcContainer(unittest.TestCase):
    def test_parse_fields(self):
        with tempfile.TemporaryDirectory() as d:
            m, b, _ = _build_fixture(Path(d))
            c = parse_manifest(m)
            self.assertEqual(c.version, "2.0.0")
            self.assertEqual(len(c.blocks), 2)
            self.assertEqual(sum(len(bl.segments) for bl in c.blocks), 3)
            self.assertEqual(c.sig_value_len, 256)
            self.assertFalse(c.has_keyinfo)
            self.assertEqual(c.expected_size, 24)

    def test_verify_all_layers_match(self):
        with tempfile.TemporaryDirectory() as d:
            m, b, _ = _build_fixture(Path(d))
            c = parse_manifest(m)
            r = verify(c, b)
            self.assertTrue(r["tiling_contiguous"])
            self.assertTrue(r["size_matches_manifest"])
            self.assertEqual(r["segment_crc16_arc"], "3/3 match")
            self.assertEqual(r["segment_failures"], [])
            self.assertEqual(r["block_sha256"], "2/2 match")
            self.assertEqual(r["block_failures"], [])
            self.assertTrue(r["container_digest_match"])
            self.assertEqual(r["signature_value_bytes"], 256)

    def test_corrupted_segment_detected(self):
        with tempfile.TemporaryDirectory() as d:
            m, b, data = _build_fixture(Path(d))
            tampered = bytearray(data)
            tampered[3] ^= 0xFF  # flip a byte in seg0
            b.write_bytes(bytes(tampered))
            c = parse_manifest(m)
            r = verify(c, b)
            self.assertNotEqual(r["segment_crc16_arc"], "3/3 match")
            self.assertTrue(r["segment_failures"])
            self.assertFalse(r["container_digest_match"])

    def test_extract_reassemble_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            m, b, data = _build_fixture(d)
            c = parse_manifest(m)
            segdir = d / "segs"
            files = extract_segments(c, b, segdir)
            self.assertEqual(len(files), 3)
            out = d / "rebuilt.bin"
            digest = reassemble(c, segdir, out)
            self.assertEqual(out.read_bytes(), data)
            self.assertEqual(digest, c.container_digest)

    def test_repack_updates_uncompressed_target_range(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            manifest, binary, _ = _build_fixture(d)
            output = d / "repacked.xml"
            payload = d / "repacked.bin"
            repack(manifest, binary, [Replacement("blk0", "seg0", b"short")], payload, output)
            block = parse_manifest(output).blocks[0]
            self.assertEqual(block.segments[0].target_end, 4)
            self.assertEqual(block.segments[1].target_start, 10)
            self.assertEqual(block.segments[1].source_start, 5)
            self.assertTrue(verify(parse_manifest(output), payload)["container_digest_match"])

    def test_repack_rejects_overlapping_target_segments(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            manifest, binary, _ = _build_fixture(d)
            with self.assertRaisesRegex(ValueError, "replacement exceeds target range for seg0"):
                repack(manifest, binary, [Replacement("blk0", "seg0", b"x" * 11)],
                       d / "repacked.bin", d / "repacked.xml")

    def test_repack_hashes_segments_in_manifest_order(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            manifest, binary, _ = _build_fixture(d)
            xml = etree.parse(str(manifest))
            segments = xml.find(".//BINARY-SEGMENTS")
            segments.append(segments[0])
            xml.write(str(manifest))

            output = d / "repacked.xml"
            payload = d / "repacked.bin"
            repack(manifest, binary, [Replacement("blk0", "seg0", b"short")], payload, output)
            self.assertEqual(verify(parse_manifest(output), payload)["block_sha256"], "2/2 match")


if __name__ == "__main__":
    unittest.main()
