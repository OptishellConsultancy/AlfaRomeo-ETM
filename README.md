# Giorgio ETM — Fullscreen & Performance Edition

> **Alternative route:** this project pursues fullscreen Android Auto and a live-telemetry HUD via signed ETM firmware, which is currently blocked on OEM signing (see [Signing status](#signing-status--this-is-the-real-blocker)). [**cp2a-giorgio-hud**](https://github.com/OptishellConsultancy/cp2a-giorgio-hud) pursues the same goals by a different method — custom firmware/app work on the Carlinkit CP2A (4.0) wireless dongle instead.

An offline firmware project for the 2018 Alfa Romeo Giulia A90 head unit with the 8.8-inch display and rotary controller. On Windows, open **`preview.bat`** to see the packaged Technical Dials screen, or **`build.bat`** to build a new candidate. [Preview setup](#preview-on-windows)

**Fullscreen Android Auto**

![Android Auto navigation and media across the full 1280×480 view, with the Alfa Romeo sidebar hidden.](docs/images/a90-android-auto-fullscreen-preview.png)

*Reference for the intended fullscreen layout at 1280×480. Android Auto fills the panel and the Alfa Romeo sidebar is hidden. [Google’s widescreen demo](https://blog.google/products-and-platforms/platforms/android/new-ways-to-stay-connected-and-entertained-in-your-car/)*

**Technical Dials**

![Packaged Technical Dials at 1280×480 showing oil pressure, turbo boost, and engine torque with example readings.](docs/images/a90-technical-dials-preview.png)

*The page from `CUSTOM.bin`, rendered with the stock A90 graphics libraries and populated with example readings. [Recorded-data verification](docs/A90_Feature_Completion.md#recorded-vehicle-data-capture)*

**Performance HUD — VELOCE//OVERDRIVE**

![Cyberpunk yellow performance HUD at 1280×480: large speed and gear, a live G-force meter, fuel and oil-level bars, ambient temperature, odometer, and a gyro-driven core-temperature gauge.](docs/images/a90-performance-hud-preview.png)

*Cyberpunk-2077 styling over the Tier-1 signals the ETM already receives through `CPxyVehicle`/VMOST — speed, gear, lateral/longitudinal G, yaw, slope, fuel, oil level, ambient temperature and odometer. [Available-data tiers](docs/A90_Feature_Completion.md)*

![The same HUD in its OVERHEAT state: red alarm banner, red G-meter, and a core temperature of 141 °C after sustained high G-load.](docs/images/a90-performance-hud-overheat.png)

*OVERHEAT alarm. Sustained lateral/longitudinal G heats the core past threshold and flips the HUD red — heat builds only while the gyro feed is live and registering real G, so the red state also confirms the accelerometer signal is working. The page self-demos when opened without a publisher; live wiring of the Tier-1 feed to the on-device publisher is still pending.*

## Preview on Windows

1. Build `CUSTOM.bin` and `CUSTOM_FFC.xml` with `build.bat`, or keep an existing pair together in one folder.
2. Double-click [`preview.bat`](preview.bat). It uses the newest complete build in `out` or `build/a90-telemetry-bench`. To choose a different build, drag its folder onto `preview.bat` or run `preview.bat "D:\path\to\build"` from the repository in Command Prompt.
3. Wait for the launcher to check and extract the packaged screen, then look for **A90 Technical Dials – ARM QtWebKit (QEMU)**. The launcher opens one window at a time. Close it to end the preview.

The preview opens the packaged Technical Dials at 1280×480 using the stock A90 QtWebKit engine under ARM emulation. All three readings show **Unavailable** without a telemetry source. This desktop run covers the rendering process. A full head-unit boot and live Android Auto projection require separate tests.

### First-time setup

Use Ubuntu as your default WSL 2 distribution and enable Linux GUI support. On a fresh Ubuntu setup, install the preview tools in WSL. [Microsoft’s WSL GUI setup](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps)

```bash
sudo apt install qemu-user gcc-arm-linux-gnueabihf e2fsprogs qtbase5-dev libqt5webkit5-dev python3-venv
python3 -m venv ~/.venvs/etm
~/.venvs/etm/bin/python3 -m pip install ziglang
```

The preview also needs two directories extracted from your stock `090.000.061` firmware. Create links from WSL at the repository root, using your own paths. The `ev_fs` directory contains `lib` and `usr/lib`. The `system` directory contains `qt5` and comes from application partition `swfl_0000225e`. [Stock runtime notes](docs/A90_Runtime_Closure.md#reproduce-from-verified-inputs)

```bash
mkdir -p build/a90-preview
ln -s /path/to/ev_fs build/a90-preview/ev_fs
ln -s /path/to/extracted/system build/a90-preview/system
```

The launcher uses the installed Qt 5 headers or a local header directory linked at `build/a90-preview/qt5-headers`. Keep the stock files and build outputs local.

## Build a candidate

1. In WSL, run `make -C tools/native` to build the companion library.
2. In Windows, open [`build.bat`](build.bat). The GUI looks for the stock `090.000.061` firmware and matching `ETM_FFC.xml` together in `build/firmware/ffc-roundtrip` or `D:\Firmware\ETM`. It also looks for `build/arm/liba90_fullscreen.so.1`. Use the browse buttons if any required field is empty.
3. The GUI fills **A90 runtime root (optional projection bench)** from the preview's `build/a90-preview/ev_fs` link when available. Choose an extracted `ev_fs` directory manually if needed. This field enables the Android Auto worker and performance-telemetry publisher. Clear it for a build without those features, then click **Build**.

The build runs on the native WSL filesystem: the **Output folder** defaults to `~/a90-etm-build/out`, and any firmware you pick from a Windows drive is staged to native ext4 first. This keeps the large repack reads and writes off the Windows drive (`/mnt/…`), which otherwise fail with an out-of-memory error under Windows host-memory pressure — so the build completes regardless of free memory, and re-runs reuse the staged stock image. The result, `CUSTOM.bin` and `CUSTOM_FFC.xml`, appears there — reachable from Windows Explorer at `\\wsl.localhost\Ubuntu\home\<you>\a90-etm-build\out\` — and `preview.bat` finds it automatically. **Build + Sign** can apply a test key for offline checks. **Vehicle installation requires OEM signing.** [Build and verification details](docs/A90_Feature_Completion.md#build-and-inspect-the-offline-candidate)

## Signing status — this is the real blocker

A built `CUSTOM.bin` is a complete, integrity-verified candidate, but the ETM
will not install it as-is: the container's RSA-2048 signature is checked
against an **OEM public key baked into the device**, not against anything
this repo controls. **Build + Sign** in the GUI only applies a self-generated
test key for offline pipeline checks — it does not produce a vehicle-accepted
build, and a real signature from the OEM is the one thing still required to
go from a verified candidate to an installed one.

This isn't a soft limitation worked around elsewhere in the repo — every
build/sign/pack tool here says so explicitly, and `docs/A90_OEM_Key_Provenance.md`
documents an exhaustive, reproducible, negative search for that key across
all 82 segments of the stock firmware container: it isn't present anywhere in
this `.bin`. The verification key lives on a separate, secured companion node
(the FADO/VMOST module) whose firmware is not part of this container and
hasn't been examined.

Known and explicitly out-of-scope non-routes: forging the RSA-2048 signature,
deriving or guessing the OEM private key, or relying on a flaw in the
verifier to accept an unsigned/mis-signed build. These defeat the integrity
mechanism itself rather than obtain a legitimate signature, and this project
does not pursue them.

**Routes that remain open, for a future owner or contributor to pursue:**

- **Dealer/OEM channel signing.** The ordinary path for any aftermarket ECU
  change — submit through an authorized Stellantis/Alfa Romeo/Magneti
  Marelli channel and have them sign a build, or get the update accepted
  through their own official process. Not attempted in this repo; status
  with any manufacturer channel is unknown and would need to be pursued
  directly.
- **Extract and analyze the FADO/VMOST companion node's own firmware**, from
  owned hardware, the same way the ETM's `.bin` was extracted here — it is
  the one unexamined artifact that could carry or reference the key, or at
  least clarify how/where it's provisioned. Ordinary offline firmware
  analysis, same method as the rest of this repo.
- **A public OEM/supplier PKI disclosure.** Type-approval filings or a
  Stellantis/Magneti Marelli signing-CA publication might publish the
  certificate independently of any ECU extraction. Searched once here
  (`docs/A90_OEM_Key_Provenance.md`, §A.5/§E) with no result found; this
  remains open, not ruled out.
- **A legitimate software-update mechanism added by the OEM later** (e.g. an
  official fullscreen/HUD feature, or a signed update channel opened to
  owners) would obsolete the need for any of this.

Until one of these produces an OEM-accepted signature, every candidate built
here stays a verified-but-uninstalled artifact. [OEM key provenance check](docs/A90_OEM_Key_Provenance.md) · [Deployment integrity analysis](docs/A90_Deployment_Integrity_Analysis.md)

## What’s verified

- **Android Auto.** Offline tests cover the fullscreen crop, 800×480 fallback, reconnect, and sidebar behavior. A session with a real phone on the A90 remains to be tested. [Fullscreen plan](docs/A90_Fullscreen_Plan.md)
- **Technical Dials.** The packaged screen renders in the stock graphics engine and can display recorded values. Live oil pressure, boost, and torque still need a verified A90 telemetry source. [Feature status and test results](docs/A90_Feature_Completion.md)

## Developer tools

To open the preview directly from WSL or Linux with Wayland, give the launcher the firmware, the stock library directories, and the Qt headers. You can pass a saved `snapshot.json` as the sixth argument. [Recorded-data capture procedure](docs/A90_Feature_Completion.md#recorded-vehicle-data-capture)

```bash
bash tools/verification/run_a90_hmi_qemu.sh out/CUSTOM.bin out/CUSTOM_FFC.xml \
  /path/to/ev_fs /path/to/extracted/system /path/to/qt5-headers
```

To generate a standalone browser preview with sample readings and an Android Auto test pattern, run the following command and open `build/a90-desktop-preview.html`.

```bash
python3 tools/verification/preview_a90_hmi.py out/CUSTOM.bin out/CUSTOM_FFC.xml
```

[Offline build and test commands](docs/Offline_Build_And_Verification_Workflow.md) · [Engineering notes](docs/README.md)
