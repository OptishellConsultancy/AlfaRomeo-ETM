"""List dependencies with the exact A90 loader under QEMU, without running bcm_aap."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile

from tools.qualification.audit_a90_runtime import digest, inspect, name_ok
from tools.qualification.a90_relocation_trace import validate_trace


LOADER = "ld-linux-armhf.so.3"
INTERPRETER = f"/lib/{LOADER}"
LOADER_SHA256 = "679136f35a8bb3202782e77b6a9b478d638b10cd250c591a48c32a4833bfbfa4"
FACTORY_PRELOADS = ("librtbal.so.1", "libalsadltlogger.so")


def verify_files(root, expected):
    for name, sha256 in expected.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or digest(path) != sha256:
            raise ValueError(f"staged byte verification failed: {path}")


def verify_stage(root):
    path = root / "manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"invalid stage manifest: {path}")
    manifest = json.loads(path.read_text())
    if manifest["complete"] is not True or manifest["interpreter"] != INTERPRETER:
        raise ValueError("not a complete A90 closure")
    dependencies = manifest["dependencies"]
    if any(not name_ok(name) for name in dependencies):
        raise ValueError("invalid dependency filename")
    if LOADER not in dependencies:
        raise ValueError("target interpreter missing")
    lib = root / "lib"
    if lib.is_symlink() or not lib.is_dir():
        raise ValueError("unexpected staging lib directory")
    if {path.name for path in lib.iterdir()} != set(dependencies):
        raise ValueError("library directory differs from manifest")
    verify_files(root, {"bcm_aap": manifest["aap"]["sha256"]})
    verify_files(lib, {name: entry["sha256"] for name, entry in dependencies.items()})
    return manifest


def verify_interpreter(root, manifest):
    # Only the known loader is trusted to honor LD_TRACE_LOADED_OBJECTS.
    if manifest["dependencies"][LOADER]["sha256"] != LOADER_SHA256:
        raise ValueError("not the exact A90 090.000.061 interpreter")
    with (root / "bcm_aap").open("rb") as source:
        elf = ELFFile(source)
        interpreters = [segment.get_interp_name() for segment in elf.iter_segments()
                        if segment["p_type"] == "PT_INTERP"]
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or interpreters != [INTERPRETER]:
            raise ValueError("unexpected bcm_aap ELF interpreter")


@contextmanager
def stage_with_preloads(root, manifest, overlay):
    if overlay is None:
        yield root, manifest, ()
        return
    path = overlay / "manifest.json"
    if overlay.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f"invalid factory preload manifest: {path}")
    preloads = json.loads(path.read_text())
    providers = preloads["providers"]
    base = manifest["dependencies"]
    if (preloads["complete"] is not True
            or tuple(preloads["ordered_preloads"]) != FACTORY_PRELOADS
            or set(providers) != set(FACTORY_PRELOADS)
            or set(providers) & set(base)
            or preloads["total_providers"] != len(base) + len(providers)
            or {entry.name for entry in overlay.iterdir()} != {"manifest.json", *providers}):
        raise ValueError("invalid factory preload overlay")
    verify_files(overlay, {name: entry["sha256"] for name, entry in providers.items()})
    dependencies = {**base, **providers}
    for name, entry in providers.items():
        module = inspect(overlay / name)
        if (module.elf_type != "ET_DYN" or module.soname != name
                or module.needed != tuple(entry["needed"])
                or not set(module.needed) <= dependencies.keys()):
            raise ValueError(f"invalid factory preload dependencies: {name}")

    combined = {**manifest, "dependencies": dependencies}
    with tempfile.TemporaryDirectory(prefix="a90-loader-") as temporary:
        stage = Path(temporary).resolve()
        (stage / "lib").mkdir()
        shutil.copyfile(root / "bcm_aap", stage / "bcm_aap")
        for name in dependencies:
            source = overlay / name if name in providers else root / "lib" / name
            shutil.copyfile(source, stage / "lib" / name)
        # QEMU opens both ELF entry files as executables.
        (stage / "bcm_aap").chmod(0o700)
        (stage / "lib" / LOADER).chmod(0o700)
        (stage / "manifest.json").write_text(json.dumps(combined))
        yield stage, verify_stage(stage), FACTORY_PRELOADS


def validate_listing(output, root, dependencies):
    """Require one mapping per dependency and no out-of-stage providers."""
    seen = set()
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = re.fullmatch(r"([^\s]+)\s+=>\s+(.+?)\s+\(0x[0-9a-fA-F]+\)", line)
        if match:
            name, path = match.groups()
            if path != str(root / "lib" / name):
                raise ValueError(f"dependency resolved outside exact closure: {line}")
        else:
            match = re.fullmatch(r"([^\s]+)\s+\(0x[0-9a-fA-F]+\)", line)
            if match and match[1] in ("linux-vdso.so.1", "linux-gate.so.1"):
                continue
            if not match or match[1] not in (INTERPRETER, str(root / "lib" / LOADER)):
                raise ValueError(f"unrecognized loader output: {line}")
            name = LOADER
        if name not in dependencies or name in seen:
            raise ValueError(f"unexpected loader dependency: {line}")
        seen.add(name)
    missing = set(dependencies) - seen
    if missing:
        raise ValueError(f"loader did not list: {sorted(missing)}")


def qualify(qemu, mode, root, manifest, preloads, output, *, relocate=False):
    lib = root / "lib"
    if any(separator in str(lib) for separator in ",:;") and (mode == "pt-interp" or preloads):
        raise ValueError("stage path contains a separator reserved by QEMU or glibc")
    if relocate and mode != "pt-interp":
        raise ValueError("eager relocation requires normal PT_INTERP startup")
    argv = [qemu, "-cpu", "cortex-a9", "-L", str(root)]
    if preloads:
        argv += ["-E", f"LD_PRELOAD={':'.join(preloads)}"]
    if mode == "pt-interp":
        argv += ["-E", "LD_TRACE_LOADED_OBJECTS=1", "-E", f"LD_LIBRARY_PATH={lib}"]
    else:
        argv += [str(lib / LOADER), "--inhibit-cache", "--library-path", str(lib), "--list"]
    if relocate:
        argv += ["-E", "LD_WARN=1", "-E", "LD_BIND_NOW=1", "-E", "LD_DEBUG=reloc:versions:bindings"]
    argv.append(str(root / "bcm_aap"))

    report = {"mode": mode, "eager_relocation": relocate, "argv": argv, "preloads": list(preloads),
              "providers_expected": len(manifest["dependencies"]),
              "interpreter_sha256": manifest["dependencies"][LOADER]["sha256"],
              "returncode": None, "stdout": "", "stderr": "", "passed": False}
    with output.open("x") as evidence:
        try:
            # Supply QEMU guest variables explicitly; do not inherit host overrides.
            result = subprocess.run(argv, env={"PATH": os.defpath, "LC_ALL": "C"},
                                    cwd=root, capture_output=True, text=True,
                                    errors="replace", timeout=30)
            report.update(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
            if result.returncode or (not relocate and result.stderr.strip()):
                raise ValueError("loader reported an error")
            validate_listing(result.stdout, root, manifest["dependencies"])
            if relocate:
                report["relocation"] = validate_trace(result.stderr, root, manifest["dependencies"], INTERPRETER)
            report["passed"] = True
        except subprocess.TimeoutExpired as error:
            report.update(stdout=(error.stdout or b"").decode(errors="replace"),
                          stderr=(error.stderr or b"").decode(errors="replace"),
                          error=str(error))
            raise ValueError(f"loader timed out; see {output}") from error
        except (OSError, ValueError) as error:
            report["error"] = str(error)
            raise ValueError(f"{error}; see {output}") from error
        finally:
            json.dump(report, evidence, indent=2)
            evidence.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--qemu", default="qemu-arm")
    parser.add_argument("--mode", choices=("pt-interp", "direct"), default="pt-interp",
                        help="trace via PT_INTERP (default), or invoke the loader directly")
    parser.add_argument("--factory-preloads", type=Path, help="verified factory preload overlay directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--relocate", action="store_true", help="trace eager ELF relocations without calling the application")
    args = parser.parse_args()
    root = args.stage.resolve(strict=True)
    manifest = verify_stage(root)
    verify_interpreter(root, manifest)
    qemu = shutil.which(args.qemu)
    if qemu is None:
        parser.error("QEMU ARM user-mode executable missing")
    with stage_with_preloads(root, manifest, args.factory_preloads) as (stage, verified, preloads):
        qualify(qemu, args.mode, stage, verified, preloads, args.output, relocate=args.relocate)
    print("Exact staged providers listed by emulated target loader; application entry point not run.")


if __name__ == "__main__":
    main()
