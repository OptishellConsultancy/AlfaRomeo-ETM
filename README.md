# Alfa Romeo ETM

Objective: native full-screen Android Auto on the original 8.8-inch 1280×480 display of a 2018 Giulia, without a Carlinkit adapter.

Target firmware: 090.000.061. Preserve 800×480 display compatibility, CarPlay, rotary controls, camera and notification behaviour.

Status: offline investigation. No vehicle deployment or runtime qualification completed.

See AGENTS.md for engineering rules and docs/ for research evidence.

## Offline tests

From the repository root, with Python 3:

```powershell
python -m unittest discover -s tests -v
```

The binary patch engine requires exact input/output SHA-256 and original bytes, rejects overlapping or unequal-length edits, supports reversal, and creates a new output file only. Synthetic tests do not qualify the actual ETM patch. Do not install modified firmware before target-specific offline qualification and supported recovery are established.

## Production patch direction

The two fixed-wide manifests under patches/090.000.061 are historical experiments, not installation candidates. Supersede them with a coordinated adaptive patch against the original binary. Reuse existing VideoSink configuration, display detection and IVI geometry mechanisms. Preserve 800×480 behaviour. Original ARM inspection confirms resolution member initialization at 0x161240/0x161254, configuration registration at 0x160d58, and independent decoder constants at 0x14cf94/0x14cfac. bcm_aap has no direct ioctl import; cross-process display detection integration must be established before binary changes. No adaptive patch is yet qualified.

## Coordinated full-screen implementation plan

Baseline: original 090.000.061, not either historical fixed-wide manifest. The existing ILM candidate is [ilmG25-fullscreen.diff](patches/090.000.061/ilmG25-fullscreen.diff).

1. Recover and hash-check the original executable, streaming library, ILM configuration and HMI projection files. Establish the authoritative native screen-size source accessible to bcm_aap before changing instructions. Reuse factory display detection semantics; on unsupported or failed detection retain the factory profile.
2. Extend the existing VideoSink selection: 800x480 retains enum 1, 30 fps, zero margins and factory decoder dimensions. Candidate 1280x480 display uses enum 2 (1280x720), 30 fps, horizontal margin zero and total vertical margin 240. Preserve other configuration arguments. Confirm phone negotiation and selection semantics; do not assume a requested profile is accepted.
3. Drive H264 initialization from the selected/accepted coded profile, not a separate fixed size. Establish callback and initialization ordering and retain session lifecycle. Keep coded dimensions and visible dimensions distinct.
4. Use existing screen-sized ILM layer and destination commands. Qualify one crop owner: source (0,120,1280,480) only if the presented buffer is 1280x720 and the negotiated margins are symmetric. Otherwise qualify the existing video pipeline's output geometry and do not crop twice. Validate sink overlay rectangle and layer dimensions.
5. Suppress only androidautoRightPlaceholder during confirmed wide full-screen AA projection. Preserve original HMI visibility, popup, camera, notification and input/focus ownership; retain all small-panel and CarPlay paths. If the existing placeholder state needs a native indication, propagate the selected/accepted projection mode rather than relying solely on cached DOM width.
6. Generate reversible, hash-guarded edits against the originals once branch and register lifetimes, profile selection and crop ownership are established. Verify modified instructions by disassembly and original restoration by SHA256.

Acceptance: both physical screen modes, actual phone configuration and H264 SPS, pixel-exact usable rectangle (no sidebar, stretching, lost active content or duplicate crop), correct startup/reconnect/exit and focus, rotary/back controls, audio, CarPlay, camera priority and notifications. Distinguish host model, ARM execution and target runtime evidence. Installation and recovery gates remain unchanged.

Fresh host test result (2026-12-16): existing binary patch engine unit tests 7/7 passed against main at 8d6902ba1a7c57190038c0e7224f86c6dfc75ae2. These tests cover patch mechanics, not Android Auto behavior. At that commit the adaptive executable, crop and HMI edits were unimplemented.

## Adaptive Android Auto candidate (offline)

The version-specific [builder](tools/patching/build_adaptive_aap.py) now generates an adaptive bcm_aap executable from the exact original. It selects the existing 720p profile only for the 1280x480 framebuffer and reuses the selected resolution member for decoder dimensions. 15/15 host tests passed including actual binary checks, ARM disassembly and exact original rollback. See [implementation evidence](docs/Adaptive_AAP_090.000.061.md). Crop, HMI sidebar, target loader/runtime, phone negotiation and supported package/recovery qualification remain outstanding. No flashable firmware is produced.

## B66 donor-backed qualification

The Gen3 B66 comparison establishes dual-profile negotiation, accepted-profile stream
reconfiguration and a dynamic video-size event. The existing A90 generators remain
historical offline candidates, not a complete implementation of this mechanism.
See [donor evidence and observation contract](docs/B66_Backport.md).
Run the offline checker with
`python -m tools.qualification.check_aap_session observations.json`.
It checks independently observed negotiation, stream geometry, crop ownership and HMI
mode transitions; it does not capture observations or qualify vehicle runtime.

The [A90 accepted-profile probe](docs/A90_Accepted_Profile_Probe.md)
resolves the configuration index in the native factory vector and logs
the classified profile without changing advertisement or decoder behavior.
It is a separate offline candidate; native reconfiguration remains pending.

The [native A90 stream reconfiguration component](docs/A90_Stream_Reconfiguration.md)
implements the stopped-pipeline capsfilter update with an immutable worker
ticket. Host GStreamer tests and ARM linking against original target
libraries are complete. Factory queue integration, completion ordering,
dual advertisement and HMI propagation remain pending.

The [factory worker bridge](docs/A90_Factory_Worker_Bridge.md) adds a
hash-guarded offline streaming ELF candidate and audited ARM companion.
It uses the existing factory queue. The [accepted-profile acknowledgement gate](docs/A90_AAP_Producer_Gate.md)
connects the bcm_aap producer to the worker and gates playback and frame data.
Offline regression is 89/89, including actual ARM protocol-to-companion
integration with synthetic external runtime shims. Same-profile restart
is acknowledged without reconfiguration; actual changes require NULL state.
Target runtime is not qualified and dual-profile advertisement remains disabled.
The [runtime closure audit](docs/A90_Runtime_Closure.md) verifies recovered
dependency candidates and prepares an isolated target-loader listing test.
