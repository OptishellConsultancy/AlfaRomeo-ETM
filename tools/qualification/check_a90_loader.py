"""Run only the recovered A90 loader's dependency-list operation under QEMU.

Requires an audited staged closure. This is not a launch of bcm_aap, nor a
test of target scheduling, constructors, lazy relocations or decoding.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from tools.qualification.audit_a90_runtime import digest, name_ok


def verify_stage(root):
    manifest = json.loads((root/"manifest.json").read_text())
    if not manifest["complete"] or manifest["interpreter"] != "/lib/ld-linux-armhf.so.3":
        raise ValueError("not a complete A90 closure")
    dependencies = manifest["dependencies"]
    if any(not name_ok(n) for n in dependencies):
        raise ValueError("invalid dependency filename")
    if "ld-linux-armhf.so.3" not in dependencies:
        raise ValueError("target interpreter missing")
    lib = root/"lib"
    if lib.is_symlink() or not lib.is_dir():
        raise ValueError("unexpected staging lib directory")
    if {p.name for p in lib.iterdir()} != set(dependencies):
        raise ValueError("library directory differs from manifest")
    entries = [(root/"bcm_aap",manifest["aap"]["sha256"]),
               *((lib/n,v["sha256"]) for n,v in dependencies.items())]
    for path,expected in entries:
        if path.is_symlink() or not path.is_file() or digest(path)!=expected:
            raise ValueError(f"staged byte verification failed: {path}")
    return manifest


def validate_listing(output, root, dependencies):
    """Check actual loader paths against the exact staged providers.

    Recognize normal glibc --list format and fail on unknown/missing lines.
    The interpreter is launched explicitly; it can be listed directly
    rather than as a dependency mapping.
    """
    seen=set()
    interpreter="ld-linux-armhf.so.3"
    for raw in output.splitlines():
        line=raw.strip()
        if not line:
            continue
        m=re.fullmatch(r"([^\s]+)\s+=>\s+(.+?)\s+\(0x[0-9a-fA-F]+\)",line)
        if m:
            name,path=m.groups()
            if name not in dependencies or name in seen:
                raise ValueError(f"unexpected loader dependency: {line}")
            if Path(path) != root/"lib"/name:
                raise ValueError(f"dependency resolved outside exact closure: {line}")
            seen.add(name)
            continue
        m=re.fullmatch(r"([^\s]+)\s+\(0x[0-9a-fA-F]+\)",line)
        if m and m[1] in ("linux-vdso.so.1","linux-gate.so.1"):
            continue
        if m and m[1] in ("/lib/"+interpreter,str(root/"lib"/interpreter)):
            seen.add(interpreter)
            continue
        raise ValueError(f"unrecognized loader output: {line}")
    missing=set(dependencies)-seen-{interpreter}
    if missing:
        raise ValueError(f"loader did not list: {sorted(missing)}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",type=Path)
    p.add_argument("--qemu",default="qemu-arm")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    root=args.stage.resolve(strict=True)
    manifest=verify_stage(root)
    if args.output.exists():
        p.error("output already exists")
    qemu=shutil.which(args.qemu)
    if qemu is None:
        p.error("QEMU ARM user-mode executable missing")
    argv=[qemu,"-L",str(root),str(root/"lib/ld-linux-armhf.so.3"),
          "--inhibit-cache","--library-path",str(root/"lib"),"--list",str(root/"bcm_aap")]
    # Do not inherit host LD_PRELOAD, LD_LIBRARY_PATH or QEMU overrides.
    result=subprocess.run(argv,env={"PATH":os.defpath,"LC_ALL":"C"},
                          cwd=root,capture_output=True,text=True,timeout=30)
    with args.output.open("x") as f:
        json.dump({"argv":argv,"returncode":result.returncode,
                   "stdout":result.stdout,"stderr":result.stderr},f,indent=2)
        f.write("\n")
    if result.returncode or result.stderr.strip():
        raise ValueError("loader reported an error; see captured output")
    validate_listing(result.stdout,root,manifest["dependencies"])
    print("Exact staged providers listed by emulated target loader; no application launch.")


if __name__ == "__main__":
    main()
