# OEM RSA-2048 verification key — independent provenance check (2026-12-21)

Objective: identify and independently verify the OEM RSA-2048 public key that
authenticates `GIORGIO_L1_19163A.090_000_061.bin` (container SHA-256
`7ef17228…`, MD5 `effa07eb…`), so the stock `ETM_FFC.xml` XML-DSig signature
could be positively verified against it.

This supersedes nothing in `A90_FFC_Patch_Feasibility.md` (fact A8) or
`A90_Deployment_Integrity_Analysis.md` (D4); it re-derives the same
conclusion from a fresh, exhaustive, reproducible scan of the actual
container — not just the previously-extracted HMI rootfs — and records the
method so the negative result is auditable rather than assumed.

All analysis is offline, read-only, against the hash-verified reference. No
signing, forging, or on-device action was performed or attempted (AGENTS.md).

## A. Method (reproducible)

1. Split the full container into its 82 `<BINARY-SEGMENT>`s with the
   existing, already-verified tool:
   `python -I tools/extraction/ffc_container.py extract ETM_FFC.xml
   GIORGIO_L1_19163A.090_000_061.bin <outdir>`. This covers **every** block —
   flash loader (`flsl_0000246e`), bootloader (`btld_00001aba`), and all 9
   filesystem images (`swfl_*`) — not only the HMI rootfs used in earlier
   write-ups.
2. gzip-decompress each segment that carries the gzip magic (`COMPRESSION-METHOD`
   per the manifest); scan both the stored and decompressed bytes.
3. Byte-scan every segment for:
   - the DER `rsaEncryption` OID (`06 09 2A 86 48 86 F7 0D 01 01 01`), which
     appears inside any raw ASN.1-encoded RSA `SubjectPublicKeyInfo` or
     certificate, encoded or not;
   - the literal `-----BEGIN` PEM marker.
4. Independently re-extracted and `strings`-scanned (Python, not the Windows
   `strings` binary, which isn't on PATH here) the specific binaries the prior
   disassembly (A10, D4) names as the signature-verification call path:
   `libdsec.so.2.0.3`, `/usr/sbin/sig-verify`, `/usr/bin/FlashingHmi`,
   `libvmostpluginimc.so.1`, `vmostd` — for `key|cert|fca|marelli|modulus|pem|rsa`.
5. One public-source check (AGENTS.md "investigate community implementations
   before declaring infeasibility"): web search for the container format name
   (`MM-SIGNED-FFC`) together with Magneti Marelli / Alfa Romeo / RSA
   certificate. No result names this format, this ECU, or its key; Magneti
   Marelli appears in NIST's CAVP database only as the vendor of an unrelated
   AUTOSAR crypto-library validation, with no link to this ETM or firmware
   family.

## B. Verified facts

1. **82/82 segments scanned, including blocks outside the previously-covered
   HMI rootfs** (flash loader, bootloader, all 9 filesystem images). Every
   `rsaEncryption`-OID / PEM-marker hit was individually inspected, not just
   counted.
2. **Every hit resolves to something already known and unrelated to OEM
   firmware authentication:**
   - `flsl_0000246e` (flash loader): the OID/PEM bytes are OpenSSL's own
     *format-string* literals (`-----BEGIN %s-----\n`, `enc->iv_len <= ...`)
     from a statically-linked libcrypto/libssl inside that image — code, not
     key data.
   - `swfl_0000225e`, `swfl_0000225f` (filesystem blocks incl. the HMI
     partition): all OID hits decode to the **standard Mozilla/OS root CA
     bundle** (e.g. "...Services CA - G2", "...Signer - G4", "...Authority -
     G5" — GlobalSign/Verisign/Symantec public roots), matching the
     `/usr/share/ca-certificates/mozilla/*.crt` files already catalogued in
     the HMI rootfs (170 stock TLS root certs). These are generic Linux
     distro trust-store certificates, not an FCA/Magneti Marelli signing key.
   - `btld_00001aba` (bootloader): **no** OID/PEM hit at all — consistent with
     D3's finding that the FIT there is unsigned and unhashed.
3. **The only other RSA-2048 key-shaped artifact in the rootfs is
   `/etc/ssh/ssh_host_rsa_key`** — the device's own SSH host key, generated
   per-unit for SSH, structurally unrelated to firmware-signing (it
   authenticates the *host* to an SSH client, not firmware to the updater).
4. **No `key|cert|fca|marelli|modulus|pem|rsa` string, and no raw ASN.1
   RSA-public-key structure, exists in any of `libdsec.so.2.0.3`,
   `/usr/sbin/sig-verify`, `/usr/bin/FlashingHmi`, `libvmostpluginimc.so.1`,
   or `vmostd`.** These binaries are thin CommonAPI/VMOST proxies (confirmed
   by their string tables: VMOST registration strings, D-Bus signal names,
   GLib key-file API names — no cryptographic material at all). This is the
   same conclusion D4 already drew from disassembly; this pass confirms it
   held under an independent, exhaustive byte-level scan of the binaries
   rather than a reading of their call graph alone.
5. **No public source documents this container format's key, cert, or a
   community signing tool for it** (search in §A.5).

## C. Deductions

- The absence is not a scan artifact: the method would have caught a raw DER
  key, a PEM-wrapped key, or fragments referenced by name in any of the 82
  segments, and it did catch (and correctly attribute) every CA-bundle and
  OpenSSL-template false positive it produced. A true positive — an
  FCA/Marelli verification key — would have shown the same way.
- This is consistent with, and strengthens, D4's conclusion: `CVerifyPKCS1Signature`
  and `CVerifySweSignature` are forwarded over VMOST/MOST to the **secured
  FADO companion node**, whose firmware is **not part of this `.bin`/FFC
  container** and was not available to scan. The verification key lives
  there, not in any artifact this investigation has access to.

## D. What the acceptance criteria require, and why they are not met here

- **Export the matching public verification key as PEM** — not done. No
  candidate key was found anywhere in the scanned artifacts; there is nothing
  to export.
- **SHA-256 SubjectPublicKeyInfo fingerprint and provenance** — not
  applicable, for the same reason.
- **Demonstrate verification of the unchanged OEM manifest** — not performed.
  `openssl dgst -sha256 -verify <candidate_pub.pem> -signature
  <ds:SignatureValue decoded> <SignedInfo c14n>` needs a candidate key; none
  exists to test. (The *digest*-layer reproduction — i.e. that
  `<ds:DigestValue>` matches a from-scratch recomputation — was already
  verified independently in fact A5/A6 of `A90_FFC_Patch_Feasibility.md`; that
  is not the RSA signature and was never claimed to be.)

**This is a negative result, reached by exhaustive search, not a declaration
of infeasibility reached by assumption** (AGENTS.md's standard): every byte of
every block of the reference container, plus the specific binaries the
disassembly names as the verification call path, were checked, and the
method's own false positives were individually run to ground.

## E. Missing evidence / remaining legitimate investigation

- **The FADO/VMOST secured companion node's own firmware** is the one
  artifact that could carry this key and has not been examined, because it is
  a separate ECU/image not included in `GIORGIO_L1_19163A.090_000_061.bin`.
  Obtaining and analyzing that image (if it can be extracted similarly,
  offline, from owned hardware) is the direct next step and is itself
  authorized under AGENTS.md (firmware/binary analysis of one's own vehicle's
  components).
- **An OEM/dealer-channel provenance record** (e.g. a type-approval filing,
  supplier PKI disclosure, or FCA/Stellantis signing-CA publication) might
  independently publish the public certificate without requiring extraction
  from any ECU. None was located in this session's search; this remains open,
  not foreclosed.
- No further candidate search inside the currently-available firmware is
  likely to be productive: §B.1–B.4 already cover every block and every
  binary on the verification call path exhaustively.

## F. Relation to the pasted investigation brief's premises

The brief that prompted this check cites "112 distinct RSA-2048 public-key
candidates tested without a match" from prior work not present in this
repository. This session could not locate or audit that specific candidate
list or its methodology, so its soundness is not itself verified here;
however, the exhaustive, independently-reproducible scan in §A–§B (full
container, not a candidate list) reaches the same negative result by a
different and more complete method, so the two findings are consistent
rather than in tension.
