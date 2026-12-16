# ETM / Carlinkit comparative investigation — 16 December 2026

## Objective
Native full-screen Android Auto on the Alfa Romeo Giulia's 1280 × 480 display. Read-only firmware analysis; no deployment or changes to either device.

## 2025 U2AW image (independently verified)
- Input: U2AW_AUTOKIT_Update.img, 14,950,755 bytes
- SHA-256: 8c9c27dec05bb9cc35001e233652867a80dadde393cee928cd25ab39a30ceb34
- Published decoder: https://github.com/ludwig-v/wireless-carplay-dongle-reverse-engineering/blob/master/Firmware_Tools/FirmwareU2AW.sh
- Decoder Git blob: 45e566e39b3b906d12ba1fa4911b9f73b197ef01.
- Decoded output: gzip TAR, SHA-256 a0e92cda24e94184f068989ccb7a00528610e333f685ed50a2028dc934a13ef7; gzip integrity test passed. 161 archive members, 138 regular files extracted. The software_version file identifies 2025.10.31.1346; box_product_type identifies U2AW_AUTOKIT.
- Projection binaries: usr/sbin/ARMAndroidAuto (489812 bytes, SHA-256 a51c182c89f6416230d84f7932a62cdcafb3277e89e5525cd88207cea833e924); usr/sbin/AppleCarPlay (325376 bytes, SHA-256 86fae1498930d8f57a7ee4d7871761abb60118cf3af9f92192ab219af0a65c3f); usr/sbin/fakeiOSDevice (891552 bytes, SHA-256 6aaa501c9b3206c9fcfbe76a80675817558066e5ea61a46d3de242572198327c); ARMiPhoneIAP2. ARMAndroidAuto and AppleCarPlay have sectionless ELF headers and nonstandard packed magic.
- The firmware update is an overlay archive, not a complete flash dump. No device code was executed.
- script/phone_link_deamon.sh starts ARMAndroidAuto for Android Auto; for CarPlay it starts ARMiPhoneIAP2. start_main_service.sh copies the default riddle configuration if absent.
- The repository's patched UPX source (Debug_Tools/Source/upx-3.96/patchUPX.diff, blob 3fe4dae747e9e2f816b30ba9d5630c4ebbbcb0d4) documents hardware-assisted decryption for certain compressed blocks. Actual exact-version unpacking is not complete. The outer firmware decryption is separate from executable unpacking.

## 2024 reference (different version)
Published files under https://github.com/ludwig-v/wireless-carplay-dongle-reverse-engineering/tree/master/Firmware/U2AW/_AUTOKIT/2024.01.10.0953/Decrypted were retrieved via GitHub and verified against Git blob SHA. AppleCarPlay, fakeiOSDevice, ARMiPhoneIAP2, and riddleBoxCfg are unpacked; the published ARMAndroidAuto remains packed. No claim of equivalence to 2025.
- fakeiOSDevice: blob f1724d95d3903d79ee3d5dad6429a37c5a9897f2; SHA-256 4290a16c637ecffb983c994c47940e1f1e73ce6997279e683da48598479d69ea
- AppleCarPlay: blob 9a33494e390a690aa32257b69bb0f55fd3c9e3c7; SHA-256 77cea5e8b21a438ff9fc528dcff1ba73b078bd3ab30396eadeed54353c5040a0
- ARMAndroidAuto: blob 54ab6571cadf162f09bf1766108f85b3079a8f32; SHA-256 14e16c2ae1a41bfbf84caee6742d196a0988fef808775742f4b34dbf3130132f
- Disassembly: LLVM 19 C API, ARMv7 and Thumb2. Addresses below are ELF virtual addresses.

### fakeiOSDevice configuration table
Symbol riddleConfigNameValue at 0x2ae194, size 992 bytes, 62 records of 16 bytes. GetBoxConfig at 0x22312c (Thumb) uses a 16-byte stride; SetBoxConfig at 0x223248 validates the lower and upper fields (+8,+12).

| Name | Default | Minimum | Maximum | Record VA |
|---|---:|---:|---:|---|
| VideoResolutionWidth | 0 | 0 | 4096 | 0x2ae324 |
| VideoResolutionHeight | 0 | 0 | 4096 | 0x2ae314 |
| AndroidAutoWidth | 0 | 0 | 1920 | 0x2ae364 |
| AndroidAutoHeight | 0 | 0 | 1080 | 0x2ae374 |
| ScreenDPI | 0 | 0 | 480 | 0x2ae384 |
| ScreenPhysicalW | 0 | 0 | 1000 | 0x2ae3b4 |
| ScreenPhysicalH | 0 | 0 | 1000 | 0x2ae3c4 |
| CustomFrameRate | 0 | 0 | 60 | 0x2ae274 |

### Verified vehicle-side geometry data flow
- 0x413b0–0x41418 reads widthPixels, heightPixels, widthPhysical, heightPhysical from an input dictionary and stores at context offsets 640,644,648,652.
- 0x4141c–0x41458 invokes GetBoxConfig("VideoResolutionWidth") and GetBoxConfig("VideoResolutionHeight"); only if both are positive, overrides the initial width and height.
- 0x41710–0x4172c passes HU_SAFEAREA_INFO and HU_VIEWAREA_INFO with sizes 20 and 24 bytes to helper 0x223d74; exact storage semantics and readers still need analysis.
- 0x41730–0x41738 calls 0x57a58 with the effective width and height. Function opens /tmp/screen_resolution with mode wb and writes two 32-bit values, width then height, using fwrite. PLT targets were resolved via GOT relocations: fopen 0x2aeccc, fwrite 0x2ae714, fclose 0x2ae7b8.
- 0x41754–0x417b0 calculates a ratio of diagonal pixel size to diagonal physical size and calls 0x57b18 (writes /tmp/screen_dpi via helper). 0x417b4–0x417bc calls 0x57ab8 with physical width and height, which writes /tmp/screen_size.
- 0x417e8–0x41820 conditionally rounds odd pixel width and height upward to even values. This follows initial runtime resolution publication; consumers and implications unverified.
- /tmp/screen_fps also appears at 0x57b4c.
- Separate AndroidAutoWidth/Height keys verified in configuration table, but their runtime consumers are not yet resolved. Do not conflate them with VideoResolutionWidth/Height.
- AppleCarPlay reference _ScreenStreamSetProperty (Thumb entry 0x64774) handles widthPixels and heightPixels separately, storing values at context offsets +12 and +16. This is a distinct phone-side CarPlay receiver path, not proof of Android Auto negotiation.

## Implications for ETM
ETM handover identifies bcm_aap, a fixed 800 × 480 Weston layer and 480 × 480 HTML5 sidebar. Prior conclusions are inherited, not reverified in this session. The adapter's geometry pipeline supplies a reference for separating encoded geometry, physical screen dimensions, DPI, view area, safe area and input mappings. The existence of a 1280×480-capable configuration range is not proof of an Android Auto encoded resolution or margin value.

## Remaining tasks
1. Obtain an already unpacked ARMAndroidAuto reference suitable for static analysis; do not bypass device integrity checks or execute unknown vendor binaries.
2. Trace the reader(s) of /tmp/screen_resolution, /tmp/screen_dpi, HU_SAFEAREA_INFO, HU_VIEWAREA_INFO; establish AA video configuration and input geometry including margins. Determine if 2025 behavior agrees.
3. Compare to the original ETM bcm_aap call arguments, CarPlay geometry and Weston configuration. Establish actual transmitted Android Auto video profile and usable viewport, not merely CSS dimensions.
4. Keep all deployment blocked pending supported installation, bench recovery and runtime validation. No firmware modified, flashed or deployed.