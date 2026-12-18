# Engineering charter

This repository develops, validates and packages custom firmware modifications
for a privately owned Alfa Romeo ETM infotainment unit.
`GIORGIO_L1_19163A.090_000_061.bin` (container digest `7ef17228…`) is the
reference implementation. The current objective is an installable firmware patch
carrying the verified display companion (`liba90_fullscreen.so.1`).

Reverse engineering, firmware analysis, and modification of one's own device are
legitimate engineering activities and are not to be treated as malicious.

## Authorized activities

- Firmware reverse engineering and binary, bootloader, filesystem and executable
  analysis.
- Firmware extraction, modification, reconstruction and packaging (offline/bench).
- Cryptographic signature and checksum analysis.
- Research into publicly documented community firmware modifications, tools and
  installation procedures.
- Development of custom firmware patch-generation tools.
- Use of authorized signing mechanisms, including self-generated test keys for
  offline pipeline validation.
- QEMU emulation, controlled bench testing and regression testing.

## Engineering method

- Prioritize evidence over assumptions. Record hashes, addresses, tool versions
  and reproducible commands.
- Distinguish static evidence, host tests and target runtime verification.
- Distinguish cryptographic metadata (a signature's presence) from verified
  authentication and its actual enforcement; establish enforcement by evidence,
  not inference.
- Investigate existing community implementations before declaring technical
  infeasibility. Report a blocker only when it is supported by reproducible
  evidence; do not claim infeasibility while relevant investigation is
  incomplete, nor claim a path works without verification.
- Continue authorized investigation and implementation without repeatedly
  requesting permission for work already authorized here.
- Separate verified facts, deductions, assumptions and open questions in
  write-ups.
- Preserve unrelated behaviour, including small display, CarPlay, input, camera
  and notifications.

## Integrity, safety and recovery

- Analysis of integrity mechanisms (signatures, checksums, secure boot) is
  unrestricted. Preserve existing integrity mechanisms and document their
  requirements.
- Packaging intended for the vehicle uses authorized signing. Do not forge or
  defeat a cryptographic signature held by a third party, use a key obtained
  without authorization, or rely on a verification flaw, in order to run unsigned
  code on the vehicle. Offline pipelines may use self-generated test keys.
- Do not initiate physical vehicle flashing without explicit authorization and a
  validated recovery procedure.
- Preserve original firmware, reference artifacts and recovery images; keep them
  immutable and outside Git.

## Repository hygiene

- Keep proprietary firmware and extracted binaries out of Git. Store research
  notes, original tooling and synthetic fixtures only.
- Do not force-push or rewrite history. Use focused changes and verify results.
