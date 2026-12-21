# A90 FFC repack pipeline — "viable but for the key(s)"

This records the offline pipeline that takes the reference firmware
(`GIORGIO_L1_19163A.090_000_061.bin`, container digest `7ef17228…`), injects the
verified display companion into the HMI partition, and rebuilds a **fully
integrity-consistent** `MM-SIGNED-FFC` container — recomputing every layer that
can be reproduced without a secret. The result stops exactly at the two
authenticating signatures, which require OEM private keys (see
[A90_Deployment_Integrity_Analysis.md](A90_Deployment_Integrity_Analysis.md)
D4). It is an **unauthenticated candidate**, not an installable release.

> **Status:** reproduced and verified 2026-12-20. Integrity layers 1–5 pass on
> the rebuilt container; the signature step is demonstrated with **self-generated
> test keys** only. Swapping in the genuine OEM keys is the sole remaining step,
> and no legitimate route to those keys exists for an owner (that is the real,
> evidence-backed blocker — not a gap in this pipeline).

## Inputs and tools

| Item | Value |
|---|---|
| Stock container | `GIORGIO_L1_19163A.090_000_061.bin`, 1,479,547,218 B, 21 blocks |
| Manifest | `ETM_FFC.xml` (`MM-SIGNED-FFC`, MODELVERSION 2.0.0) |
| Target partition | block `swfl_0000225f` = `/mnt/hmi` ext4 (gzip payload 85,663,983 B → 132,523,008 B image, decompressed SHA `ccfeea0a…`) |
| Companion | `liba90_fullscreen.so.1`, SHA `29220fde…` (ARM EABI5, NEEDED libc only) |
| Host tools | `debugfs`/`e2fsck` (e2fsprogs 1.47), `gzip`, `openssl` 3.0, `python3`+`lxml` |
| Pipeline code | `tools/extraction/ffc_container.py` (parse/verify) + `tools/extraction/ffc_repack.py` (repack) |

Everything runs offline (WSL). The stock `.bin`, the rebuilt `CUSTOM.bin`, and
the test keys are kept **out of Git** (proprietary / per AGENTS.md).

## Stages

### 1 — Edit the HMI ext4 (size-preserving, `debugfs`)
Operate on the decompressed 132,523,008-byte image. The original binary's bytes
are preserved by a `link`+`unlink` rename (not rewrite), so its SHA stays
`781564ff…` — the value the companion's identity guard pins against
`/proc/self/exe`.

```
link   /bin/hmi_desktop_manager /bin/hmi_desktop_manager.real   # keep inode/bytes
unlink /bin/hmi_desktop_manager
write  hmi_desktop_manager.wrap  /bin/hmi_desktop_manager        # 3-line wrapper
write  liba90_fullscreen.so.1    /lib/liba90_fullscreen.so.1
sif … mode/uid/gid  (wrapper 0100755, companion 0100644, both uid/gid 2004)
```

Wrapper (`/mnt/hmi/bin/hmi_desktop_manager`):
```sh
#!/bin/sh
export LD_PRELOAD=/mnt/hmi/lib/liba90_fullscreen.so.1
exec /mnt/hmi/bin/hmi_desktop_manager.real "$@"
```

Verified after edit: `e2fsck -fn` clean; image still 132,523,008 B; dumped
`.real` = `781564ff…`, companion = `29220fde…`, wrapper 325 B, all uid/gid 2004.

### 2 — Re-gzip
`gzip -9 -n` then normalise the header OS byte to `0xff` to match the OEM header.
Round-trip checked: `gunzip` of the new payload == the edited ext4 (bit-exact).
New payload = 85,699,799 B → **delta +35,816 B**, which shifts every block after
`swfl_0000225f`.

### 3 — Repack + recompute integrity (`ffc_repack.py`)
```
python3 ffc_repack.py ETM_FFC.xml stock.bin CUSTOM.bin CUSTOM_FFC.xml \
  --replace "swfl_0000225f:swfl_0000225f_41800000:hmi_225f_edit.img"
```
Recomputes, over the **new** bytes: per-segment CRC-16/ARC `<CHECKSUM>`,
per-block SHA-256 `<FW-CHECKSUM>`, whole-image `<CDValue>`, and every shifted
`SOURCE-ABS-START-ADDRESS` / `SOURCE-START/END-ADDRESS` (target addresses
untouched). The `<ds:SignatureValue>` is replaced by a labelled, 256-byte base64
**placeholder** (decodes to an "UNAUTHENTICATED CANDIDATE" warning).

### 4 — Verify (layers 1–5)
```
python3 ffc_container.py verify CUSTOM_FFC.xml CUSTOM.bin
```
Result on the rebuilt container:

| Check | Result |
|---|---|
| size matches manifest | ✅ 1,479,583,034 B |
| tiling contiguous | ✅ |
| segment CRC-16/ARC | ✅ **82/82** |
| block SHA-256 | ✅ **21/21** |
| container digest | ✅ match (`f7c239f6…`) |
| signature | placeholder (256 B), not verified |

### 5 — Signature step (the boundary — **test keys only**)
Two independent signatures gate the install path (D4). Both were demonstrated
mechanically with self-generated test keys to prove the final operation; neither
can use a real key an owner can obtain:

| Layer | Op | Test-key result |
|---|---|---|
| Container | enveloped RSA-2048 XML-DSig (`CVerifyPKCS1Signature`) | 256-B SignatureValue, self-verify **OK** |
| Per-SWE | RSA-1024 over SHA-1 of the partition, in the 396-B trailer (`CVerifySweSignature`) | 128-B signature, self-verify **OK** |

> The test-key container digest uses the **OEM-faithful** canonicalisation:
> enveloped removal **with tail preservation** (reattach the `</ds:Signature>`
> trailing whitespace to the previous sibling before removing the element) +
> inclusive C14N + SHA-256. This reproduces the stock manifest's reference digest
> `/LEdgo0J…` byte-for-byte (verified; the method lives in `validate_ffc.py` and is
> used by `ffc_sign.py`). So the canonicalisation is settled — the *only* thing
> separating a test-key signature from a production one is the private key.

## What is proven vs. what remains

**Proven (no secrets):** a modified HMI partition can be injected size-preserving
with the guard-critical binary byte-preserved; the container can be rebuilt so
**all** recomputable integrity (CRC-16, block SHA-256, container digest, tiling,
addresses) is correct; the two signing operations work mechanically.

**Remains (key-gated, no owner route):**
1. **Container RSA-2048** private key (FCA/Marelli HSM).
2. **Per-SWE RSA-1024** key for the partition trailer — a *second* barrier whose
   flash-time enforcement is unproven (it lives on the secured FADO/VMOST node),
   but which exists and would need handling if enforced.

The OEM enveloped-digest canonicalisation, earlier thought unreproducible, **is
resolved**: tail-preserving enveloped removal + inclusive C14N reproduces the
stock reference digest exactly, so `ffc_sign.py` now signs the same bytes the OEM
signer would. Only the keys remain.

This is why the USB-FFC path is blocked for an owner, and why the direct-eMMC
route (D3) — which bypasses `FlashingHmi`/AandS and both signatures — remains the
only signature-free option, subject to its own physical-access and recovery
constraints ([A90_Physical_Deployment_Runbook.md](A90_Physical_Deployment_Runbook.md)).

## Build front-end (one command)

The whole flow is wrapped so it runs from stock firmware + companion in one step
(`tools/packaging/`):

```
# shell
STOCK_BIN=…/stock.bin MANIFEST=…/ETM_FFC.xml COMPANION=…/liba90_fullscreen.so.1 \
  bash tools/packaging/build_custom_ffc.sh            # -> out/CUSTOM.bin + CUSTOM_FFC.xml, verified

# make
make -C tools/packaging build  STOCK_BIN=… MANIFEST=… COMPANION=…
make -C tools/packaging sign                          # test key (or KEY=…/key.pem)
make -C tools/packaging all                           # build + sign

# GUI (WSL/Linux with a display)
make -C tools/packaging gui                           # tkinter: pick files, Build / Build+Sign
```

`ffc_sign.py` fills the container-signature slot with a key file you supply.
**Where the key goes:** `--key PATH` (or `--gen-test-key PATH`). Realistically the
only key an owner can supply is a self-generated **test** key, which self-verifies
here but is rejected on-device — the ETM trusts only the OEM public key, and there
is **no owner/dealer/shop route to the OEM signing key** (confirmed: FCA SGW /
AutoAuth grants authenticated *diagnostic access*, not signing; dealer flashing
uses already-OEM-signed images from wiTECH; no key material is in the rootfs).
The per-SWE RSA-1024 slot (D4) is not written by this tool.

Verified end-to-end 2026-12-20 (fresh run from stock): layers 1-5 pass
(82/82 CRC, 21/21 block SHA, digest match); test-key container signature
`self_verify: true`, 256 bytes.

## Reproduce

The durable pieces are `tools/extraction/{ffc_container,ffc_repack,ffc_sign}.py`
and `tools/packaging/{build_custom_ffc.sh,Makefile,ffc_build_gui.py}`. Keep the
stock firmware and all build outputs (CUSTOM.bin, keys) outside Git. Nothing here
forges, defeats, or bypasses a signature — the pipeline stops at the signature and
uses only self-generated test keys for validation (AGENTS.md).
