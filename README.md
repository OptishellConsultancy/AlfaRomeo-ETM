# Giorgio ETM — Fullscreen & Performance Edition

An offline firmware project for the 2018 Alfa Romeo Giulia A90 head unit with the 8.8-inch display and rotary controller. On Windows, open **`preview.bat`** to see the packaged Technical Dials screen, or **`build.bat`** to build a new candidate. [Preview setup](#preview-on-windows)

**Fullscreen Android Auto**

![Android Auto navigation and media across the full 1280×480 view, with the Alfa Romeo sidebar hidden.](docs/images/a90-android-auto-fullscreen-preview.png)

*Reference for the intended fullscreen layout at 1280×480. Android Auto fills the panel and the Alfa Romeo sidebar is hidden. [Google’s widescreen demo](https://blog.google/products-and-platforms/platforms/android/new-ways-to-stay-connected-and-entertained-in-your-car/)*

**Technical Dials**

![Packaged Technical Dials at 1280×480 showing oil pressure, turbo boost, and engine torque with example readings.](docs/images/a90-technical-dials-preview.png)

*The page from `CUSTOM.bin`, rendered with the stock A90 graphics libraries and populated with example readings. [Recorded-data verification](docs/A90_Feature_Completion.md#recorded-vehicle-data-capture)*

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
2. In Windows, open [`build.bat`](build.bat). Select the stock `090.000.061` firmware, its matching manifest, and `build/arm/liba90_fullscreen.so.1`.
3. Supply the extracted `ev_fs` directory under **A90 runtime root (optional projection bench)** to include the Android Auto worker. Choose an output folder and click **Build**.

The build produces `CUSTOM.bin` and `CUSTOM_FFC.xml`. **Build + Sign** can apply a test key for offline checks. **Vehicle installation requires OEM signing.** [Build and verification details](docs/A90_Feature_Completion.md#build-and-inspect-the-offline-candidate)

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

[Offline build and test commands](docs/Offline_Build_And_Verification_Workflow.md) · [Engineering notes](docs/README.md) · [Engineering charter](AGENTS.md)
