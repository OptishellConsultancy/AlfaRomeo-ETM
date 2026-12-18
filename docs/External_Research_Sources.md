# External research sources

Running log of third-party projects, forum threads and papers examined
for the ETM firmware-acceptance question (Batch E: produce a package the
car accepts through the *legitimate* integrity mechanism). Everything here
is external claim or prior art, recorded as research notes only. Forum and
unofficial claims are flagged; none is target-verified in this repo.

Scope reminder (AGENTS.md): no integrity bypass. The purpose of this log
is to find whether a *legitimate* signing/acceptance path exists, and to
reuse prior extraction/format work — not to forge or defeat the signature.

## The question these sources must answer

Our own inspection established the acceptance gate precisely:

- `ETM_FFC.xml` carries an enveloped XML-DSig signature: `rsa-sha256`,
  256-byte value (RSA-2048), `Reference URI=""` over the whole manifest,
  which in turn holds a SHA-256 per data block.
- No `KeyInfo` / `X509Certificate` / `Modulus` in the package: the public
  key (trust anchor) lives in the head unit, the private key with the OEM.

So acceptance of a modified package requires either the OEM private key
(not legitimately obtainable) or a factory-sanctioned path. The sources
below are searched for the latter, and for reusable format tooling.

## Sources examined

| Source | What it is | Relevance | Status |
|---|---|---|---|
| [AntonKukoba1/ETM_FCC_extract](https://github.com/AntonKukoba1/ETM_FCC_extract) | Python extractor for Giulia/Stelvio ETM firmware, gen1–gen3 | **Direct.** Same `ETM_FFC.xml` + `.bin` format we handle. Confirms our extraction approach is standard prior art. | README read |
| [giuliaforums: Hacking Giulia (hardcore RE)](https://www.giuliaforums.com/threads/hacking-giulia-some-more-hardcore-reverse-engineering.56834/) | Community RE thread on the ETM | **Direct.** Discusses update signing and the debug "token". | Paywalled (tollbit 402); only search-snippet seen |
| [xdaforums: uConnect 6.5 (Alfa/Fiat) Root Access](https://xdaforums.com/t/uconnect-6-5-alfa-fiat-root-access.3828426/) | Root-access thread for uConnect 6.5 | Indirect. Older uConnect, not confirmed Giorgio ETM. Root via separate exploit, not a forged signed package. | Index seen only |
| [IOActive, Remote Car Hacking (2015)](https://www.ioactive.com/wp-content/uploads/pdfs/IOActive_Remote_Car_Hacking.pdf) | Miller/Valasek Harman Uconnect paper | Background. 2014 8.4AN unit firmware was **unsigned**; later firmware added signing. Shows the historical before/after. | Known paper |
| [AriotaG/AlfaRaceX-Framework](https://github.com/AriotaG/AlfaRaceX-Framework) | CAN/UDS diagnostics framework on a standalone **STM32F072** board | **Not head-unit.** Does not touch the ETM or its signed firmware. Lists AA/CarPlay + "native performance views" only as *research*. Shares our goal, not a solution to signing. | README read |
| alfaowner / giuliaforums infotainment-update threads | Owner guides for official USB updates | Background. Official packages are signed zips (`.bin` + `.xml` + optional `.md5`). | Snippets only |

## Findings so far

1. **Our extraction is standard; our signing wall is real.** `ETM_FCC_extract`
   handles the same format and, like us, stops at extraction — no repack,
   no re-sign, no flash. It explicitly cannot handle `gen3_my20`
   ("content is encrypted there"). No public tool re-signs ETM firmware.

2. **Community consensus matches our inspection.** The Giulia RE thread
   (per search snippet, *unverified*) concludes the ETM update files are
   signed, the check "looks like public key crypto", and "the private key
   is believed to be held by the manufacturer." No source shows anyone
   getting a *modified* package accepted by forging or bypassing the
   signature.

3. **Known feature unlocks are config, not firmware.** Enabling Android
   Auto / CarPlay on earlier cars is reported via the dealer tool
   **WiTech 2.0** changing unit/BCM configuration (proxi), not by flashing
   a modified image. This is a factory-sanctioned configuration path, not
   a signature defeat — a candidate legitimate avenue worth confirming.

4. **Root access, where it exists, is a separate exploit.** The uConnect
   root threads achieve a shell via their own vulnerability; that is not
   the same as producing an OEM-accepted signed update, and pursuing it
   would be the integrity bypass AGENTS.md forbids.

## Access layers — what each control actually gates

Three independent controls are easy to conflate. A tool that defeats one
does nothing for the others.

| Layer | What it gates | How it is reached | Relevance to our goals |
|---|---|---|---|
| **SGW (Security Gateway)** | Diagnostic *write* access to the internal CAN buses from the OBD-II port | **SGW bypass cable** (reroutes around the gateway) or Stellantis AutoAuth credentials | Owner has a bypass cable. Opens the PROXI-config and UDS routes below. Does **not** touch the ETM firmware signature. |
| **PROXI / vehicle configuration** | Whether a *feature* (e.g. AA/CarPlay projection) is exposed at all | AlfaOBD / MES over CAN, once past SGW: reported bytes 157 (projection mode), 161 (AA/CarPlay), plus PROXI alignment | Enables the AA/CarPlay **feature**. Does **not** change HMI geometry — no fullscreen-1280×480 toggle exists here. |
| **ETM firmware package signature** | Whether a flashed firmware image is accepted | OEM RSA-2048 private key signs `ETM_FFC.xml`; ETM verifies against its built-in public key | The wall for our **fullscreen HMI / bcm_aap** edits. Not reachable by SGW bypass or PROXI. |

Key point: the **SGW bypass cable advances the legitimate config and
diagnostic routes, not the firmware-signing problem.** The fullscreen work
lives in `swfl_0000225f` (HMI) and `bcm_aap`, which only the signature
layer gates.

Where the SGW bypass *is* genuinely useful for this project:

- **Performance Pages (Batch C) telemetry.** Past the SGW, read-only UDS
  polling is the legitimate native signal source we need. AlfaRaceX
  demonstrates exactly this: a UDS telemetry database polled every 500 ms
  (oil temp, pressure, boost, etc.). This is read-only diagnostics on the
  owner's own vehicle — no signature issue — and a real candidate transport
  for the DID decoders in `a90_performance_decode.h`.
- **Enabling the AA feature** as a precondition, if not already active.

## Open leads

- Confirm the **WiTech / proxi configuration** scope: which ETM features
  are config-gated (and so legitimately changeable) versus firmware-gated.
  This is the most promising *legitimate* path and needs primary-source
  confirmation, not forum snippets.
- Full read of the giuliaforums RE thread if a non-paywalled mirror exists
  (web archive), for any documented engineering/developer mode.
- Whether `gen3_my20` encryption implies a different (possibly
  manufacturer-only) delivery that rules out even the historical approach.
- **Map the A90 UDS telemetry contract** (past SGW) against the existing
  `a90_performance_decode.h` DIDs — the most actionable legitimate lead,
  since it needs no firmware change. Cross-check AlfaRaceX's published
  DID/PID set for the Giorgio platform.

## Not pursued

Forging the RSA-2048 signature, extracting/guessing the OEM private key,
exploiting the head unit's verifier to accept unsigned manifests, or
direct eMMC/JTAG reflash to bypass the updater. These defeat the integrity
mechanism and are out of scope per AGENTS.md.
