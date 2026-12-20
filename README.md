# Alfa Romeo ETM — native fullscreen Android Auto

Make Android Auto fill the **8.8″ 1280×480** display of a privately owned 2018
Giulia (A90 ETM, rotary controller, no touchscreen) **without** a Carlinkit-style
adapter, by loading a small display companion (`liba90_fullscreen.so.1`) into the
unit's own HMI. 800×480 compatibility, CarPlay, rotary controls, camera and
notifications must all be preserved.

This is reverse-engineering and offline modification of one's own device. See
[AGENTS.md](AGENTS.md) for the engineering rules.

---

## Status (2026-12-20)

| Piece | State |
|---|---|
| Display companion `liba90_fullscreen.so.1` | built; **ARM-emulation-verified** (load, interposition wiring, 1280×480 geometry path). Full visual render is **bench-only**. |
| FFC repack pipeline | **built and verified** — a modified container rebuilds with every recomputable integrity layer correct (82/82 segment CRCs, 21/21 block SHA-256, container digest). |
| **Install blocker** | **two OEM signatures** gate the USB-FFC path: container **RSA-2048** (confirmed enforced) + per-SWE **RSA-1024** partition-trailer. **No owner/dealer/shop route to either key** exists. |
| Vehicle deployment | **not done.** No flashing has been performed. |

**Bottom line:** everything that can be done offline *without a secret* is done and
verified. The remaining step is OEM signing, which is not obtainable — so the
USB-FFC path is blocked. The only signature-free route is a direct eMMC edit
(physical, with recovery), documented but not performed. Details:
[Deployment integrity analysis](docs/A90_Deployment_Integrity_Analysis.md),
[FFC repack pipeline](docs/A90_FFC_Repack_Pipeline.md).

---

## Build a custom FFC (offline)

Produces an **unauthenticated candidate** (optionally test-key-signed). It will
**not** flash on the vehicle — a test key self-verifies but the ETM trusts only
the OEM key. This is for pipeline validation and specialist hand-off.

**Windows (GUI):** double-click **`build.bat`** — pick the stock firmware, its
manifest, and the companion; click *Build* or *Build + Sign*. (Runs through WSL.)

**WSL / command line:**
```bash
make -C tools/packaging build  STOCK_BIN=…/stock.bin MANIFEST=…/ETM_FFC.xml COMPANION=…/liba90_fullscreen.so.1
make -C tools/packaging sign                 # test key (or KEY=…/key.pem)
make -C tools/packaging all                  # build + sign
```

Requirements (WSL/Linux): `python3` + `lxml`, `e2fsprogs` (debugfs/e2fsck),
`gzip`, `openssl`. Stock firmware, build outputs and keys stay **out of Git**.

---

## Repository map

```
build.bat              Windows launcher for the build GUI
AGENTS.md              engineering charter (rules — read first)
README.md              this file
docs/                  research evidence & write-ups  (see docs/README.md for the index)
tools/
  extraction/          FFC container library + repack + signer
                       (ffc_container.py, ffc_repack.py, ffc_sign.py)
  packaging/           build front-end: build_custom_ffc.sh, Makefile, ffc_build_gui.py
  native/              the display companion and its C sources
  patching/            binary-patch generators (adaptive AAP experiments)
  qualification/       offline checkers (loader, session, runtime audit)
  verification/        arm_emu/ — QEMU-ARM harness for the companion
tests/                 pytest suite (patch mechanics, companion behaviour, geometry)
patches/               historical fixed-wide manifests + the ILM diff
```

---

## Key documents

Start here, then use [`docs/README.md`](docs/README.md) for the full index.

- **Deployment & signing:** [Deployment integrity analysis](docs/A90_Deployment_Integrity_Analysis.md) ·
  [FFC repack pipeline](docs/A90_FFC_Repack_Pipeline.md) ·
  [Physical deployment runbook](docs/A90_Physical_Deployment_Runbook.md) ·
  [Shop hand-off one-pager](docs/A90_Shop_Handoff_OnePage.md)
- **The companion:** [ARM-emulation verification](docs/A90_ARM_Emulation_Verification.md) ·
  [Desktop companion guard](docs/A90_Desktop_Companion_Guard.md) ·
  [Fullscreen plan](docs/A90_Fullscreen_Plan.md)
- **Android Auto geometry / plan:** [Roadmap](docs/ROADMAP.md) ·
  [Adaptive AAP](docs/Adaptive_AAP_090.000.061.md) ·
  [Pixel-exact geometry](docs/A90_Pixel_Exact_Geometry.md)

---

## Tests

```bash
python -m unittest discover -s tests -v     # or: pytest -q
```

These cover patch mechanics, companion behaviour and geometry — **not** vehicle
runtime. Synthetic/host/ARM-emulation results do not qualify the real ETM patch;
the verification ladder (static → host → ARM-emulation → bench → vehicle) is kept
explicit in the docs.

---

## Rules & safety

Read [AGENTS.md](AGENTS.md). In short: analyse integrity mechanisms freely, but do
not forge or defeat a third-party signature, use a key obtained without
authorization, or rely on a verification flaw to run unsigned code on the vehicle;
offline pipelines use self-generated **test** keys only. Do not flash the vehicle
without explicit authorization and a validated recovery procedure. Keep proprietary
firmware and extracted binaries out of Git.
