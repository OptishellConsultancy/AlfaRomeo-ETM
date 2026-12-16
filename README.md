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
