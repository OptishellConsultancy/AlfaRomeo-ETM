# Adaptive IVI geometry candidate — 090.000.061

Offline component of the single ETM patch. Not a deployable firmware. Original files remain outside Git.

## Native evidence
- Original LayerManagerControl SHA256 `59e6fa60d1e9b44099295143e4b0a7d638b6f69502705c9d35b226654e934f78`.
- Original ilmG25.conf SHA256 `b7d4e303c5e3f2b4f3825a76ae1acbd9fa67206da35e7f5ec582a047bff7878e`.
- Native fullscreen surface destination call at 0x204a8, followed by error check and commit at 0x204b4. Original source-size command at 0x1fe6c–0x1fe84 reads properties +24/+28. Native getPropertiesOfSurface PLT 0x1a33c, source rectangle 0x1a0a8, destination rectangle 0x19f70.
- Native waitNotNullSurface at 0x4ed80 reads the same dimensions.
- The desktop manager's rectangle setters at 0x2c550 and 0x2c798 are called from SetMapLayer (0x2c848), not evidence of an AA resize path. Its layer request handler still needs lifecycle qualification.

## Candidate
The configuration builder supersedes the earlier fullscreen-only configuration candidate, selects dynamic layer 300, waits for nonzero surface 30 dimensions, and calls the existing fullscreen command. The binary builder changes only that call site plus ELF headers; its appended RX hook guards by surface ID 30 and 1280x480 destination. No changes to other surfaces. Original 800x480 physical display routes through the factory fullscreen command. On wide display:
- 1280x720 original surface: source (0,120,1280,480), destination (0,0,1280,480).
- 1280x480 surface: source/destination (0,0,1280,480).
- 800x480 surface: source/destination (0,0,800,480) without stretch.
- Unknown geometry or API error: return error to factory command; do not silently stretch.
The original caller retains commit/error handling. This is a conditional candidate, not proof that IVI surface dimensions describe the actual active pixels. A 1280x480 surface could contain scaled/letterboxed content. Confirm the encoded frame, margins, EGL window and surface geometry before deployment; verify that the wait does not delay surface creation and that geometry persists/reapplies across reconnects. HMI sidebar remains unpatched until a trustworthy mode indication is established.

Candidate LMC SHA256 `b1ea04280737492ea71bbddd149796db21cbf6e13dc1b649acdfc527f8ecf281`; config SHA256 `e28090726262d3629fb813e2410512f8ba490112d3375f5f8f5a853fb4c4e7d6`.

## Verification
```sh
ETM_ORIGINAL_AAP=/path/to/bcm_aap ETM_ORIGINAL_LMC=/path/to/LayerManagerControl ETM_ORIGINAL_ILM=/path/to/ilmG25.conf python -m unittest discover -s tests -q
python -m tools.patching.build_aap_geometry /path/to/LayerManagerControl LayerManagerControl.geometry
python -m tools.patching.build_aap_geometry /path/to/ilmG25.conf ilmG25.geometry.conf --config
```
24/24 host tests passed, no skips, with original files. Nine new tests include an instruction-subset execution model with mocked native API calls; not native ARM runtime. LLVM ARM disassembly confirms emitted instructions. readelf confirms appended RX segment and retained original mappings. No flashable image or vehicle changes.

## Single release scope
Android Auto negotiation, compositor and HMI, optional native Performance Pages backport subject to donor compatibility. At the time of this candidate, the Gen3 donor was absent. B66 was subsequently extracted; see [donor evidence](B66_Backport.md). Direct binary compatibility is not established; do not invent telemetry, import external-screen projects, or replace the OS.
