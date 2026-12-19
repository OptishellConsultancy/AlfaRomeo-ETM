# A90 FFC patch feasibility — evidence-based analysis

Objective: determine whether the `liba90_fullscreen.so.1` display companion can
be delivered as an **installable** ETM patch, using
`GIORGIO_L1_19163A.090_000_061.bin` (MD5 `effa07eb…`, container digest
`7ef17228…`) and its manifest `ETM_FFC.xml` as the reference artifact.

All analysis is offline against the hash-verified reference on `D:\Firmware\ETM`
(backup) and `E:\` (USB). Original firmware and manifest were not modified
(AGENTS.md). No vehicle flash was performed.

This write-up separates **verified facts** (reproduced here, with the command),
**deductions** (sound inferences from those facts), **assumptions** (working
beliefs not yet proven), and **open questions** (unresolved), per the
engineering method in AGENTS.md.

---

## A. Verified facts (reproduced offline)

Reproduced with the read-only tools in `tools/extraction/` against the
hash-verified reference. All checks pass today:

1. **Container identity.** `GIORGIO_L1_19163A.090_000_061.bin` is
   SHA-256 `7ef17228…`, size 1,479,547,218 bytes; MD5 `effa07eb…`.
2. **Manifest class.** Root `<MM-SIGNED-FFC MODELVERSION="2.0.0">` — Magneti
   Marelli Signed Firmware Flash Container. 31 `<SESSION>` variants, 21
   `<DATABLOCK>`s, 82 `<BINARY-SEGMENT>`s. Blocks span `flsl_*` (flash loader),
   `btld_00001aba` (bootloader), `swfl_*` (filesystems incl. HMI `swfl_0000225f`
   = `/mnt/hmi`, and the `ev_fs` root). Segments carry explicit
   `SOURCE-START/END-ADDRESS` (offset in `.bin`), `TARGET-START/END-ADDRESS`
   (eMMC), `COMPRESSION-METHOD` (gzip), and a 16-bit `<CHECKSUM>`.
   *Repro:* `python -I tools/extraction/validate_ffc.py ETM_FFC.xml <bin>`.
3. **Per-block integrity reproduced.** All **21/21** `<FW-CHECKSUM>` block
   digests (`SECURITY-METHOD SHA256`) recompute exactly from the raw segment
   bytes. No secret is required to regenerate them.
   *Repro:* `inspect_ffc_payload.py` → `raw_block_matches: 21`.
4. **Container digest reproduced.** `<ContainerDigest><CDValue>` = SHA-256 over
   the full `.bin` = `7ef17228…`, recomputed byte-for-byte.
5. **XML-DSig *digest layer* reproduced.** The enveloped signature's
   `<ds:Reference URI=""><Transform …#enveloped-signature>` `<ds:DigestValue>`
   is reproduced exactly by removing the `<ds:Signature>` element (preserving its
   tail whitespace), inclusive-canonicalizing (`xml-c14n`) the remainder, and
   taking SHA-256. This confirms the signed-info reference computation; it does
   **not** verify the RSA signature itself (see Open questions).
6. **Lossless round-trip.** The container can be fully disassembled to its
   manifest + payload and **reassembled byte-identically**: the rebuilt
   `.bin` is SHA-256 `7ef17228…` and the rebuilt `ETM_FFC.xml` is SHA-256
   `bf0aa9b6…`, both equal to the originals. A *content* modification followed
   by a faithful rebuild is therefore mechanically possible.
   *Repro:* `build/firmware/ffc-roundtrip/` artifacts vs. the reference.
7. **SignatureValue size.** `<ds:SignatureValue>` base64-decodes to exactly
   **256 bytes → RSA-2048**. `<ds:SignatureMethod Algorithm="…#rsa-sha256">`.
8. **No embedded verification key.** The manifest contains **no** `<ds:KeyInfo>`,
   certificate, or public key. The verification key is therefore out-of-band —
   held on the device, not in the container.
9. **Companion is build-verified and host-tested (not physically bench-tested).**
   `liba90_fullscreen.so.1` (ARMv7-a Thumb-2 hard-float, GLIBC ≤ 2.17)
   cross-builds, and the **host (x86-64) native interposition** suite passes
   (**122 passed, 28 skipped, 38 subtests**; 0 failures). The guard returns 0
   off-target (correct fail-safe). No physical bench, ARM-runtime, or in-vehicle
   test of the companion has been performed — those remain future work requiring
   hardware.
10. **Signature enforcement confirmed by disassembly.** The on-device updater
    `usr/bin/FlashingHmi` (SHA-256 `f8705a84…`, ARM EABI5, stripped) runs as an
    unprivileged `User=flashing` daemon and gates flashing on a signature
    verdict. Its FFC XML is parsed by `libdsec.so.2.0.3`
    (`CXmlParser::parseXML`, `setAandSSecurityData`, `getFFCbinaryDigest`,
    `CFFUSha`), which extracts the digest and the Authentication-and-Security
    (AandS) security data. Verification is delegated to a separate AandS service
    via client proxies `CPxyAandS::CVerifyPKCS1Signature` and
    `::CVerifySweSignature` over VMOST; the verdict returns through
    `C_VMOST_CLIENT_IMP::OnPerformResultCheck` (strings *"signature check OK!"* /
    *"ERROR!"*, and *"VerifyPKCS1Signature handle not match. Callback
    discarded."* — callbacks are handle-matched) into
    `C_CONTROLLER_IMP::OnSignatureResult(bool)`. Disassembly of that function
    (`@0x2fcc0`): it acts only in state 7 (`WAIT_FOR_SIGNATURE_CHECK`), then
    branches on the verdict — **valid → `RunStateMachine(3)`** (advance to the
    next flashing stage, logs *"SIGNATURE VALID"*); **invalid →
    `RunStateMachine(0)`** (logs *"SIGNATURE NOT VALID"*, routes to
    `INVALID_FLSH_PRECOND_DLG` and fires the `InvalidFlashingPrecondition`
    signal — flashing does not proceed). *Repro:* extract the root UBI's
    `ev_fs`, then `arm-linux-gnueabihf-objdump -d` the function at `0x2fcc0`.
11. **Segment `<CHECKSUM>` algorithm identified: CRC-16/ARC.** The 16-bit
    `<CHECKSUM>` on each `<BINARY-SEGMENT>` is **CRC-16/ARC** (poly 0x8005, init
    0x0000, reflected in/out, xorout 0x0000) computed over the segment's
    **source (stored) bytes** — the bytes as they sit in the `.bin`, gzip-
    compressed where applicable, not the decompressed target image. Confirmed
    on **82/82** A90 segments. (The earlier negative result came from testing
    only the non-reflected CRC-16 variants.) Recomputable without secrets; see
    `tools/extraction/ffc_container.py` (`crc16_arc`, `verify`). The same
    algorithm holds for the **M90** reference container (`U2_19425A.002_010_041`,
    MODELVERSION 1.0.0): 88/88 segment CRC-16/ARC and 22/22 block SHA-256 match,
    container digest matches, and it carries the same 256-byte RSA-2048 XML-DSig
    with no embedded KeyInfo — so the format and its integrity/authentication
    design generalize across A90 and M90.

## B. Deductions (sound inferences from the facts)

- **This is a complete firmware image, not a delta/patch container.** Blocks
  cover flash loader + bootloader + the full filesystem set across the whole
  eMMC map (fact A2). The reference material contains no separate lightweight or
  weaker-auth "patch" format.
- **A content change is reconstructable without OEM secrets *up to* the RSA
  seal.** Given facts A3–A6 and A11, a modified container with correct per-block
  SHA-256, correct ContainerDigest, correct per-segment CRC-16/ARC, and a
  correctly recomputed `<ds:DigestValue>` can be produced offline. The one
  element that cannot be regenerated without the OEM private key is the
  `<ds:SignatureValue>` (fact A7,
  RSA-2048; fact A8, key not in container).
- **The signature is a designed authenticity control, not incidental metadata.**
  A 256-byte RSA-SHA256 enveloped signature with an out-of-band key, sitting over
  a `ContainerDigest` that already covers the whole image, is structurally an
  authenticity mechanism.
- **(B4) The updater enforces the signature.** From fact A10, the flashing
  controller has a dedicated `WAIT_FOR_SIGNATURE_CHECK` state and only proceeds
  to flash on a valid verdict; an invalid verdict diverts to an
  invalid-precondition path. This is no longer inference — it is read directly
  from the `OnSignatureResult` disassembly. A modified container that fails AandS
  signature verification is therefore rejected by the on-device updater.

## C. Assumptions (working beliefs, not yet proven)

- **USB install flow.** USB stick → HMI *Settings ▸ System ▸ Software Update*,
  consistent with FCA/MM TSB and owner-forum procedure. Not independently
  confirmed on this unit.
- **No public signing tool.** No end-user or public signing tool for
  `MM-SIGNED-FFC` was found, and none ships with the firmware. (Absence of
  evidence; searching continues.)
- **Whether the updater validates the segment `<CHECKSUM>` at flash time.** The
  algorithm is now known (fact A11, CRC-16/ARC), so a modified segment's
  checksum is recomputable; whether `FlashingHmi`/the flash loader actually
  checks it during flashing (vs. only the block SHA-256 and the signature) is
  not established. Either way it is recomputable without secrets.

## D. Open questions (unresolved — honestly outstanding)

*(Both former open questions are now resolved. D1 — segment checksum — see fact
A11. D2 — updater signature enforcement — see fact A10 and deduction B4. No
integrity-relevant open question remains for the A90 container; the only
outstanding item for an installable release is OEM signing access, pursued
through legitimate channels only.)*

## E. Bottom line — the honest blocker

The companion is build-verified and host-tested (not physically bench-tested),
and the FFC format can structurally carry it (add `liba90_fullscreen.so.1` to
the HMI block and edit the
`LD_PRELOAD=` line in the `ev_fs` root block — both ordinary edits inside
existing DATABLOCK payloads, and the round-trip proves a faithful rebuild).

**What blocks an *installable release* is release authentication, not the
mechanics of building the container.** A modified container can be produced with
correct block SHA-256, ContainerDigest, and reference DigestValue, but its
`<ds:SignatureValue>` cannot be regenerated without the OEM RSA-2048 private
key, which is not held and not derivable.

The updater enforces this seal (fact A10 / deduction B4: a failed verdict
diverts off the flash path), so a modified container is rejected on-device. And
even setting enforcement aside, the blocker would still hold **by policy**: the
only routes past the seal are:

- **The OEM private key** — not available, not derivable.
- **Forging the RSA-2048 signature** — cryptographically infeasible, and
  excluded by AGENTS.md.
- **Relying on a verification flaw** (an updater that skips/mis-handles the
  signature) — *even if* D2 turned up such a gap, AGENTS.md excludes relying on
  it to run unsigned code on the vehicle.

So the project does **not** depend on an inference about enforcement — it is now
confirmed — but neither does it rely on finding a gap in it. It declines the two
routes that unenforced verification would open, because both are out of bounds.
Delivery therefore stays offline/bench-only unless a **legitimate signing path**
becomes available. An unauthenticated engineering candidate must **not** be
classified as an installable release.

## F. What would change this (a legitimate path)

- A legitimate OEM/dealer/service signing route for `MM-SIGNED-FFC`, or
  self-generated **test** keys for an offline pipeline whose output is labelled
  bench-only (never represented as an installable release).
- Evidence of a documented, OEM-sanctioned unsigned/developer patch container
  for this ETM (none found in the reference material).

## G. Next legitimate steps (do not require bypassing anything)

- Keep the offline container-generation pipeline test-key-signed and clearly
  bench-only.
- Characterize the AandS service side (which processor/component holds the
  verification key) for completeness — informational only; it does not open a
  legitimate path.
- Pursue OEM/dealer engineering signing access through supported channels.

## Reproduction

- Full non-crypto integrity (segment CRC-16/ARC + block SHA-256 + container
  digest, A90 and M90): `python -I tools/extraction/ffc_container.py verify
  ETM_FFC.xml <bin>`.
- Structure + digest layer: `python -I tools/extraction/validate_ffc.py
  ETM_FFC.xml GIORGIO_L1_19163A.090_000_061.bin`.
- Payload/integrity diagnostics: `python -I
  tools/extraction/inspect_ffc_payload.py ETM_FFC.xml
  GIORGIO_L1_19163A.090_000_061.bin`.
- Round-trip identity: compare `build/firmware/ffc-roundtrip/` outputs' SHA-256
  to the reference (`7ef17228…` for the `.bin`, `bf0aa9b6…` for the XML).
- RSA size: base64-decode `<ds:SignatureValue>` → 256 bytes.
- Enforcement: extract the root UBI's `ev_fs`
  (`ubireader_extract_files` on the root `.ubi`), confirm `usr/bin/FlashingHmi`
  SHA-256 `f8705a84…`, then `arm-linux-gnueabihf-objdump -d` the function at
  `0x2fcc0` (`OnSignatureResult`) — valid → `RunStateMachine(3)`, invalid →
  `RunStateMachine(0)`. Extracted rootfs is kept **outside Git** (proprietary).
