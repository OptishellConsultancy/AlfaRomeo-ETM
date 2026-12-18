# SovereignAI ETM continuation

Target: Giorgio ETM Fullscreen & Performance Edition 090.128.001.
Repository: OptishellConsultancy/AlfaRomeo-ETM
Branch: a90-stage2-ilm
Local WSL checkout: /mnt/d/REPOS/AlfaRomeo-ETM
Firmware inputs: /mnt/d/Firmware/ETM

## Baseline
Source baseline e946da9f8997bed779ca37043569a620a770ef12.
User reported clean working tree, Python 3.12.3, Zig 0.15.2, full regression pass (exact count/skips not supplied).
User verified ARM desktop companion build and direct notification wait test (1/1).
Companion SHA-256: 78734dad4f692662792f61e41ba0a3d5a6494697dba8fcc93311017500b5e39f.
No factory desktop hook or hardware qualification established.

## Execution mandate
Read AGENTS.md and relevant specifications. Verify current HEAD, preserve local changes and use only authorized development branch. Implement actual source, compile, test and commit meaningful increments. Continue to next unblocked task. Do not replace implementation with planning. Do not deploy, bypass integrity checks, commit proprietary firmware, or weaken admission checks.

## Remaining backlog
1. Verify original desktop dispatcher and receive timeout semantics. Reopen original disassembly; historical addresses are leads, not verified patch instructions. In particular verify semaphore ABI, null-message handling and whether Body returns or is reinvoked. Do not assume bounded wait is safe.
2. Integrate existing desktop owner dispatch on factory owner thread; create hash-guarded executable patch and verify ARM ABI/control flow. Existing wait wrapper is optional and not yet hooked.
3. Integrate authenticated IPC startup, producer registration, surface lifecycle and reconnect/rollback. Preserve factory service identities.
4. Verify decoded-content geometry independently; connect existing ILM controller, input mapping and sidebar policy. Wide coded 1280x720 to 1280x480 only with proven 120px top/bottom margins; preserve standard profile.
5. Complete Performance Pages: verify A90 signal sources, units, validity and freshness; connect existing decoders; implement native HMI pages. Do not transplant incompatible B66 executables or invent telemetry.
6. Run factory regression, construct deterministic firmware, verify legitimate update integrity and recovery compatibility. Stop installation if required signatures cannot legitimately be produced. Hardware qualification requires user authorization and recovery-capable equipment.

## Existing implementation to reuse
tools/native/a90_factory_bridge.c
tools/native/a90_projection_registration.c
tools/native/a90_projection_desktop_owner.c
tools/native/a90_desktop_receive_wait.c
tools/native/a90_projection_endpoint.h
tools/native/a90_ilm_session.c
tools/native/a90_fullscreen_input.h
tools/native/a90_sidebar_policy.h
tools/native/a90_performance_decode.h
tools/native/a90_performance_sample.h

## Verification
Run targeted tests before full suite: python -m unittest discover -s tests -v.
Record actual counts, skips, failures, commands, SHA and remaining blockers. Distinguish source implementation, host tests, ARM compilation and hardware qualification.
For local synchronization use git fetch origin then git merge --ff-only refs/remotes/origin/a90-stage2-ilm after verifying branch and working tree.
SovereignAI must demonstrate actual local command execution, file edits, compilation, tests and commits before autonomous takeover. Manual user execution is not evidence of agent capability.
