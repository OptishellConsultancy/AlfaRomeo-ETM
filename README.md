# Giorgio ETM — Fullscreen & Performance Edition

Firmware development for the A90 infotainment unit in a 2018 Alfa Romeo Giulia with an 8.8-inch, 1280×480 display and rotary controller. The project targets native fullscreen Android Auto through the ETM’s own HMI and native Performance Pages backed by vehicle telemetry.

The factory baseline is `090.000.061`. [`090.128.001`](docs/Custom_Release.md) is the planned release identifier. Development is currently offline. Vehicle deployment and qualification are pending.

## Fullscreen Android Auto

<img src="docs/images/android-auto-widescreen-reference.png" width="760" alt="Google's widescreen Android Auto interface showing the app launcher and navigation">

*Visual reference from Google’s widescreen Android Auto announcement.* [Original image and announcement](https://blog.google/products-and-platforms/platforms/android/upgrade-your-drive-android-auto/)

The implementation references Gen 3 B66 firmware `119.001.009`. B66 advertises a wide profile to the phone, reconfigures the decoder after the phone selects a profile, and updates the Android Auto video layer. In the A90 software test, the companion crops a 1280×720 frame to 1280×480 and restores factory geometry on disconnect. The integrated A90 display, phone negotiation and rotary controls still require target testing. [B66 donor analysis](docs/B66_Backport.md#static-donor-evidence) · [A90 fullscreen plan](docs/A90_Fullscreen_Plan.md) · [Software projection test](tests/a90_software_image/a90_software_projection.c)

## Performance Pages

<img src="docs/images/a90-performance-preview.png" width="760" alt="A90 Performance development view at 1280 by 480, with oil pressure, turbo boost and engine torque all unavailable">

*1280×480 browser capture of the A90 Performance view from this repository.* All three readings display **Unavailable** with no live telemetry source connected.

The current FFC builder packages the display companion. Inspection of the HMI partition in `out/CUSTOM.bin` confirmed that the Performance view is absent. Packaging the page, registering it in the A90 HMI menu, and connecting verified live signals are still pending. [A90 Performance view](tools/hmi/performance.html) · [Performance Pages roadmap](docs/ROADMAP.md#performance-pages-work)

The three readouts follow B66’s factory Technical Dials. [B66 Performance Pages findings](docs/B66_Backport.md#performance-pages) · [Alfa Romeo’s factory reference, page 29](https://www.alfaromeobr.com.br/assets/catalogos/Alfa-Romeo-Giulia-Stelvio-Quadrifoglio-2021-UK.pdf#page=29)

## Offline build

The FFC repack pipeline produces a development candidate and verifies its segment checksums and hashes. Vehicle installation via USB requires OEM-signed firmware. Use generated test keys for offline validation and keep stock firmware, build outputs and keys out of Git. [Offline workflow](docs/Offline_Build_And_Verification_Workflow.md) · [Deployment integrity](docs/A90_Deployment_Integrity_Analysis.md)

On Windows, open `build.bat` to launch the WSL build GUI. Select the stock firmware, its manifest and the companion library. Choose **Build** or **Build + Sign** for optional test signing.

From the repository root in WSL or Linux:

```bash
make -C tools/native
make -C tools/packaging build STOCK_BIN=/path/to/stock.bin \
  MANIFEST=/path/to/ETM_FFC.xml COMPANION="$PWD/build/arm/liba90_fullscreen.so.1"
make -C tools/packaging verify
```

The companion build uses GNU Make and an ARMv7-A hard-float cross-compiler (`arm-linux-gnueabihf-gcc`). Packaging uses Python 3 with `lxml`, `e2fsprogs`, `gzip` and `openssl`.

## Verification

Run the Python test suite and the GStreamer software projection fixture from the repository root:

```bash
python3 -m unittest discover -s tests -v
node tests/test_a90_performance_page.js
node tests/test_a90_sidebar_hmi.js
docker build -f tests/a90_software_image/Dockerfile -t a90-software-projection .
docker run --rm a90-software-projection
```

The fixture should report a 1280×480 crop, an 800×480 fallback and restoration of factory geometry on disconnect. Check for GStreamer plugin setup errors if the fixture fails before rendering. [Software fixture](tests/a90_software_image/a90_software_projection.c)

## Repository guide

| Path | Contents |
| --- | --- |
| [`tools/native/`](tools/native) | ARM companion, projection geometry and telemetry decoding |
| [`tools/packaging/`](tools/packaging) and [`tools/extraction/`](tools/extraction) | Offline FFC builder, container tooling and test signing |
| [`tools/patching/`](tools/patching) | Version-specific patch generators |
| [`tools/qualification/`](tools/qualification) and [`tests/`](tests) | Offline checks and regression fixtures |
| [`docs/`](docs/README.md) | Engineering notes, roadmap and verification evidence |

See the [engineering charter](AGENTS.md) for firmware handling and recovery requirements.
