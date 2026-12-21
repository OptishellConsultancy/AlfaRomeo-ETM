"""Signing step for the MM-SIGNED-FFC pipeline — TEST KEYS ONLY.

This fills the container-signature slot that `ffc_repack.py` leaves as a
placeholder: it writes a real enveloped RSA-SHA256 XML-DSig into the manifest's
`<ds:SignatureValue>`, using an RSA private key you supply on disk.

IMPORTANT — what this is and is not:
  * It is an offline *pipeline-validation* tool. Supply a SELF-GENERATED TEST
    key (see `--gen-test-key`). AGENTS.md permits test keys for this purpose.
  * It does NOT make a build the vehicle will accept. The ETM trusts only the
    OEM public key, which is in the device; a test-key signature self-verifies
    here but is rejected on-device. There is no owner route to the OEM key, so
    this tool never produces an installable release.
  * The enveloped-digest canonicalization here is OEM-faithful: enveloped removal
    with tail preservation + inclusive C14N + SHA-256 reproduces the stock
    manifest's reference digest byte-for-byte (verified; see validate_ffc.py). So
    the only thing separating this from a production signature is the private key.
  * The per-SWE RSA-1024 partition-trailer signature (the SECOND layer) is NOT
    written here; see docs/A90_Deployment_Integrity_Analysis.md (D4).

Requires: lxml, and the `openssl` CLI on PATH (no `cryptography` dependency).
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from lxml import etree

DS = "{http://www.w3.org/2000/09/xmldsig#}"


def _c14n(el) -> bytes:
    return etree.tostring(el, method="c14n")


def gen_test_key(path: Path, bits: int = 2048) -> None:
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA",
                    "-pkeyopt", f"rsa_keygen_bits:{bits}", "-out", str(path)],
                   check=True, stderr=subprocess.DEVNULL)


def sign_container(manifest_in: Path, key_pem: Path, manifest_out: Path,
                   verify: bool = True) -> dict:
    tree = etree.parse(str(manifest_in),
                       etree.XMLParser(resolve_entities=False, no_network=True))
    root = tree.getroot()
    sig = root.find(DS + "Signature")
    if sig is None:
        raise ValueError("manifest has no <ds:Signature> to fill")

    # 1) Reference digest: enveloped transform (remove the Signature *element*)
    #    + inclusive C14N + SHA-256, base64. The enveloped transform drops the
    #    element but KEEPS the surrounding text nodes, so we must reattach the
    #    Signature's tail (the whitespace after </ds:Signature>) to its previous
    #    sibling before removing it — lxml's remove() would otherwise discard it
    #    and change the canonical bytes. This reproduces the OEM reference digest
    #    exactly (verified against the stock manifest; see validate_ffc.py).
    doc = copy.deepcopy(root)
    doc_sig = doc.find(DS + "Signature")
    prev = doc_sig.getprevious()
    if prev is not None:
        prev.tail = (prev.tail or "") + (doc_sig.tail or "")
    else:
        parent = doc_sig.getparent()
        parent.text = (parent.text or "") + (doc_sig.tail or "")
    doc_sig.getparent().remove(doc_sig)
    ref_digest = base64.b64encode(hashlib.sha256(_c14n(doc)).digest()).decode()
    sig.find(".//" + DS + "DigestValue").text = ref_digest

    # 2) Sign the canonicalized SignedInfo with RSA-SHA256 via openssl.
    signed_info = sig.find(DS + "SignedInfo")
    si_c14n = _c14n(signed_info)
    with tempfile.TemporaryDirectory() as td:
        si_path = Path(td) / "signedinfo.c14n"
        sig_path = Path(td) / "sig.bin"
        si_path.write_bytes(si_c14n)
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key_pem),
                        "-out", str(sig_path), str(si_path)], check=True)
        sig_bytes = sig_path.read_bytes()
        sv = base64.b64encode(sig_bytes).decode()
        sig.find(DS + "SignatureValue").text = sv

        verified = None
        if verify:
            pub_path = Path(td) / "pub.pem"
            subprocess.run(["openssl", "rsa", "-in", str(key_pem), "-pubout",
                            "-out", str(pub_path)], check=True,
                           stderr=subprocess.DEVNULL)
            r = subprocess.run(["openssl", "dgst", "-sha256", "-verify",
                                str(pub_path), "-signature", str(sig_path),
                                str(si_path)], capture_output=True, text=True)
            verified = (r.returncode == 0 and "Verified OK" in r.stdout)

    # Mark provenance so nobody mistakes this for an OEM-signed release.
    sig.addprevious(etree.Comment(
        " TEST-KEY SIGNATURE (offline validation). Self-verifies with the "
        "matching public key; REJECTED on-device, which trusts only the OEM "
        "key. Not an installable release. "))
    tree.write(str(manifest_out), xml_declaration=True, encoding="UTF-8")

    return {"manifest_out": str(manifest_out),
            "reference_digest_sha256_b64": ref_digest,
            "signature_bytes": len(sig_bytes),
            "self_verify": verified}


def _main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("manifest_in", type=Path, help="repacked manifest (placeholder sig)")
    p.add_argument("manifest_out", type=Path, help="where to write the signed manifest")
    p.add_argument("--key", type=Path, help="RSA private key PEM (TEST key)")
    p.add_argument("--gen-test-key", type=Path, metavar="PATH",
                   help="generate a 2048-bit test key at PATH and use it")
    p.add_argument("--bits", type=int, default=2048)
    args = p.parse_args()

    if args.gen_test_key:
        gen_test_key(args.gen_test_key, args.bits)
        key = args.gen_test_key
        print(f"[+] generated test key: {key}", file=sys.stderr)
    elif args.key:
        key = args.key
    else:
        p.error("supply --key PATH or --gen-test-key PATH")

    import json
    res = sign_container(args.manifest_in, key, args.manifest_out)
    print(json.dumps(res, indent=2))
    if res["self_verify"] is False:
        sys.exit(2)


if __name__ == "__main__":
    _main()
