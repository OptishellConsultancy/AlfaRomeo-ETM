# Docs index

Research evidence and write-ups. Static/host/ARM-emulation findings are **not**
vehicle-runtime evidence — each doc states its level. Start with the
**Deployment & signing** group; that is the current critical path.

## Deployment & signing (start here)

| Doc | What it covers |
|---|---|
| [A90_Deployment_Integrity_Analysis.md](A90_Deployment_Integrity_Analysis.md) | The integrity model end to end: flash-time FFC signature (enforced), soft runtime `fisd`, flash-time-only boot chain (D3), and the **second** per-SWE RSA-1024 trailer signature (D4). The authoritative blocker analysis. |
| [A90_OEM_Key_Provenance.md](A90_OEM_Key_Provenance.md) | Exhaustive, reproducible byte-level search of all 82 container segments + the verification call-path binaries for the OEM RSA-2048 key. Negative result: the key is not present in this image, consistent with D4 (it lives on the secured FADO/VMOST node). |
| [A90_FFC_Repack_Pipeline.md](A90_FFC_Repack_Pipeline.md) | The offline pipeline that rebuilds a custom FFC with every recomputable integrity layer correct, stopping at the key(s). "Viable but for the key." |
| [A90_FFC_Patch_Feasibility.md](A90_FFC_Patch_Feasibility.md) | Earlier feasibility study of patching the signed FFC container. |
| [A90_Physical_Deployment_Runbook.md](A90_Physical_Deployment_Runbook.md) | Specialist-ready direct-eMMC edit procedure (the signature-free route) with mandatory backup/recovery. |
| [A90_Shop_Handoff_OnePage.md](A90_Shop_Handoff_OnePage.md) | Non-engineering one-page summary for a workshop. |
| [Offline_Build_And_Verification_Workflow.md](Offline_Build_And_Verification_Workflow.md) | Consolidated offline build & verification steps. |
| [Custom_Release.md](Custom_Release.md) | Notes toward a custom release package. |

## The companion (`liba90_fullscreen.so.1`)

| Doc | What it covers |
|---|---|
| [A90_ARM_Emulation_Verification.md](A90_ARM_Emulation_Verification.md) | QEMU-ARM verification: load, relocation, interposition wiring, geometry path. |
| [A90_Desktop_Companion_Guard.md](A90_Desktop_Companion_Guard.md) | The companion's identity guard (module-layout + `/proc/self/exe` hash pinning). |
| [A90_Fullscreen_Plan.md](A90_Fullscreen_Plan.md) | Design of the fullscreen companion approach. |
| [A90_Runtime_Closure.md](A90_Runtime_Closure.md) | Dependency-closure audit and isolated target-loader listing. |
| [A90_Factory_Worker_Bridge.md](A90_Factory_Worker_Bridge.md) | Hash-guarded streaming ELF candidate + audited ARM companion using the factory queue. |

## Android Auto geometry & projection

| Doc | What it covers |
|---|---|
| [ROADMAP.md](ROADMAP.md) | Qualification roadmap (CL14–CL16) and Android Auto implementation gates. |
| [Adaptive_AAP_090.000.061.md](Adaptive_AAP_090.000.061.md) | Adaptive `bcm_aap` executable generated from the exact original. |
| [Adaptive_IVI_Geometry_090.000.061.md](Adaptive_IVI_Geometry_090.000.061.md) | Adaptive IVI geometry mechanism. |
| [A90_Pixel_Exact_Geometry.md](A90_Pixel_Exact_Geometry.md) | Pixel-exact usable-rectangle geometry. |
| [A90_Accepted_Profile_Probe.md](A90_Accepted_Profile_Probe.md) | Read-only accepted-profile lookup / diagnostic generator. |
| [A90_AAP_Producer_Gate.md](A90_AAP_Producer_Gate.md) | Gates the `bcm_aap` producer to the worker; playback/frame-data gating. |
| [A90_Stream_Reconfiguration.md](A90_Stream_Reconfiguration.md) | Native capsfilter reconfiguration (stopped-pipeline) component. |
| [A90_Dual_Registration_Experiment.md](A90_Dual_Registration_Experiment.md) | Dual-registration experiment. |
| [A90_Gyro_Native_Contract.md](A90_Gyro_Native_Contract.md) | Native contract / gyro-related interface notes. |
| [B66_Backport.md](B66_Backport.md) | Gen3 B66 donor comparison: accepted-profile reconfiguration + observation contract. |

## Carlinkit dongle research (historical)

Background investigation of the adapter route the owner rejected (knob/audio
regressions). Kept as evidence, not an active path.

- [ETM_Carlinkit_CL02_CL04_Findings.md](ETM_Carlinkit_CL02_CL04_Findings.md),
  [CL05_CL07](ETM_Carlinkit_CL05_CL07_Findings.md),
  [CL08_CL10](ETM_Carlinkit_CL08_CL10_Findings.md),
  [CL11_CL13](ETM_Carlinkit_CL11_CL13_Findings.md)
- [CL14_CL15_Status.md](CL14_CL15_Status.md),
  [CL14_Sink_Initialization.md](CL14_Sink_Initialization.md)

## Research & meta

| Doc | What it covers |
|---|---|
| [A90_Third_Party_Firmware_Research.md](A90_Third_Party_Firmware_Research.md) | Survey of community firmware mods, tools and install procedures. |
| [External_Research_Sources.md](External_Research_Sources.md) | External source list. |
| [SOVEREIGNAI_HANDOVER.md](SOVEREIGNAI_HANDOVER.md) | Session/handover notes. |
