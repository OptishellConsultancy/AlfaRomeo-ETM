# Giorgio ETM — Fullscreen & Performance Edition

Approved custom release identifier: `090.128.001`.

Factory baseline: `GIORGIO_L1_19163A.090_000_061.bin` (A90 090.000.061). Installed version is user-confirmed; exact package identity requires hash verification.

The custom identifier denotes the 1280-pixel fullscreen objective and first custom release. Development artifacts may use `090.128.001-alpha.N`, beta or release-candidate suffixes. Proposed final filename: `GIORGIO_L1_19163A.090_128_001_Fullscreen_Performance.bin`.

This is project metadata only. Do not alter factory compatibility identifiers, updater headers, integrity checks or signed content on the basis of this naming decision. Do not represent an offline candidate as an installable release. Production advertisement, hardware qualification and installation/recovery gates in ROADMAP.md remain in force.

## Release objectives

- Fullscreen: native 1280x480 Android Auto, dynamic resolution negotiation, 800x480 fallback and session-aware sidebar management.
- Performance: backported Performance Pages with verified vehicle telemetry.

Fullscreen should preserve the existing A90 projection behavior with a wider
active display area. Compare with the adaptive A90 patch and stock fallback,
including controls, audio and factory HMI interruptions. Track completion in
[A90 fullscreen parity work](ROADMAP.md#a90-fullscreen-parity-work).
Performance Pages are a separate release objective with their own signal and
HMI qualification.

The release name describes the intended completed release, not current implementation or qualification status. The distribution filename is provisional pending updater compatibility verification.
