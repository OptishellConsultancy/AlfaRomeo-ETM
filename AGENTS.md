# Engineering rules

- Work offline against hash-verified firmware inputs. Keep original firmware immutable and outside Git.
- Distinguish static evidence, host tests and target runtime verification. Record hashes, addresses, tool versions and reproducible commands.
- Preserve unrelated behaviour, including small display, CarPlay, input, camera and notifications.
- Do not deploy firmware, bypass integrity checks or modify vehicle hardware without explicit authorization and validated recovery procedures.
- Do not force-push or rewrite history. Use focused changes and verify results.
- Keep proprietary firmware and extracted binaries out of Git. Store research notes, original tooling and synthetic fixtures only.
