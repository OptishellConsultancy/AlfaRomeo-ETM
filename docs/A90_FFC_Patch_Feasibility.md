# A90 FFC patch feasibility — evidence-based analysis

Objective: determine whether the `liba90_fullscreen.so.1` display companion can
be delivered as an **installable** ETM patch, using
`GIORGIO_L1_19163A.090_000_061.bin` (MD5 `effa07eb…`, container digest
`7ef17228…`) and its manifest `ETM_FFC.xml` as the reference artifact.

All analysis is offline against the hash-verified reference on `D:\Firmware\ETM`
(backup) and `E:\` (USB). Original firmware and manifest were not modified
(AGENTS.md). No vehicle flash was performed.

## 1–3. Container format, structure, and artifact class

**Evidence (primary source — `ETM_FFC.xml`):**

- Root element: `<MM-SIGNED-FFC MODELVERSION="2.0.0">` — Magneti Marelli
  **Signed** Firmware Flash Container, XML-DSig namespace declared.
- `<FLASH ID="GIORGIO_L1_19163A.090_000_061">` with multiple `<SESSION>`
  variants (LOW / MID / DAB / SDARS / VIN …), each listing `<DATABLOCK-REF>`s.
- Block classes referenced across sessions:
  - `flsl_0000246e` — flash loader
  - `btld_00001aba` — bootloader (characterized in [A90_Deployment_Integrity_Analysis.md](A90_Deployment_Integrity_Analysis.md), D1)
  - `swfl_*` — software/filesystem blocks (incl. HMI image `swfl_0000225f`
    = `/mnt/hmi`, and the `ev_fs` root)
- Each `<DATABLOCK>` carries `<BINARY-SEGMENT>`s with explicit
  `SOURCE-START/END-ADDRESS` (offset in the `.bin`) and
  `TARGET-START/END-ADDRESS` (eMMC address), `COMPRESSION-METHOD` (gzip; the
  repo's `extract_root.py` uses zlib wbits=31), and a 16-bit `<CHECKSUM>`.

**Conclusion:** this is a **complete firmware flash image** — flash loader +
bootloader + full filesystem set spanning the entire eMMC target map. It is
**not** an incremental/delta update and **not** a dedicated lightweight patch
container. There is a single artifact; no separate weaker-auth "patch" format
is present in the reference material.

## 4. Installation process and signing tools

- Install path: USB stick → HMI *Settings ▸ System ▸ Software Update* (consistent
  with FCA/MM TSB and owner-forum procedure; see [A90_Fullscreen_Plan.md](A90_Fullscreen_Plan.md)).
- Patch-generation / signing tool: the `MM-SIGNED-FFC` container is produced by
  Magneti Marelli's FFC toolchain and signed with the OEM RSA private key. **No
  public or end-user signing tool for this format was found**, and none is
  distributed with the firmware.

## 5–6. Can the format hold the companion, and authentication requirements

**Structurally: yes.** The companion `.so` is expressible in the format: add
`liba90_fullscreen.so.1` to the HMI block (`swfl_0000225f`, `/mnt/hmi/lib`) and
edit the `HMI_BL_DesktopManager.service` `LD_PRELOAD=` line in the `ev_fs` root
block. Both are ordinary file edits inside existing DATABLOCK payloads.

**Authentication — established by evidence, not assumed (two layers):**

1. **Per-block integrity:** each `<DATABLOCK>` ends with
   `<SECURITY><SECURITY-METHOD>SHA256</SECURITY-METHOD>
   <FW-CHECKSUM>…</FW-CHECKSUM></SECURITY>`. Example: `flsl_0000246e` =
   `98ae6b94…`. Recomputable without secrets.
2. **Container authenticity:** the manifest is sealed by a W3C XML-DSig
   **enveloped** signature:
   - `<ContainerDigest><CDValue>7ef17228…</CDValue>` (SHA-256 over `<MM-FFC>`)
   - `<ds:SignatureMethod Algorithm="…#rsa-sha256"/>`
   - `<ds:DigestValue>` = SHA-256 of the canonicalized (`xml-c14n`) manifest
   - `<ds:SignatureValue>` decodes to **exactly 256 bytes → RSA-2048**

To make a modified container install-valid, all four must be regenerated:
block SHA-256 (trivial), ContainerDigest (trivial), canonicalized DigestValue
(trivial), and the **RSA-2048 SignatureValue (requires the OEM private key)**.

## 7. Evidence-backed blocker

A structurally-valid modified container can be produced with correct SHA-256
block checksums and ContainerDigest. It **cannot be made install-valid**: the
container is sealed by an RSA-2048 XML-DSig signature, and the signing key is
held by the OEM. The only ways past that seal are:

- **OEM private key** — not available; not derivable.
- **Forging the RSA-2048 signature** — cryptographically infeasible.
- **Exploiting an installer that fails to verify the signature** — this would
  be defeating an integrity control, excluded by AGENTS.md ("Do not … bypass
  integrity checks").

**Not yet confirmed (requires more work, does not change the blocker):**
whether the on-device installer *enforces* the `<ds:Signature>` or only the
per-block checksums. The installer lives inside a gzip-compressed filesystem
block (raw-image string scan for `MM-SIGNED-FFC` / `SignatureValue` /
`EVP_Verify` / `RSA_verify` / embedded cert returned nothing — all plaintext is
inside compressed blocks). Confirming it would require full root-UBI extraction
and disassembly of the update service. Even a "not enforced" finding would only
offer an **integrity-bypass** route, which is out of scope — so it does not open
a legitimate path.

**Bottom line:** the companion is build- and bench-verified, and the FFC format
can carry it, but **no legitimate install-valid patch can be produced without
OEM FFC signing.** Delivery stays bench/offline unless a legitimate signing path
becomes available.

## What would change this (evidence that would unlock a legitimate path)

- A legitimate OEM/dealer/service signing route for `MM-SIGNED-FFC`.
- Evidence of a documented, OEM-sanctioned unsigned/developer patch container
  for this ETM (none found in the reference material).

## Reproduction

- Manifest: `ETM_FFC.xml` (2517 lines). Signature block at tail
  (`<ds:Signature>`); `<ContainerDigest>` immediately precedes it.
- RSA size check: base64-decode `<ds:SignatureValue>` → 256 bytes.
- Block map: each `<DATABLOCK>`’s `<BINARY-SEGMENT>` SOURCE addresses locate
  payload in the `.bin`; `COMPRESSION-METHOD` = gzip.
