"""Inventory and stage the offline A90 ELF dependency closure.

No firmware execution or loader emulation. Search only supplied extracted
firmware directories. The staging layout uses a single explicit library
directory, with byte copies under requested DT_NEEDED names. Conflicting
providers fail closed; select an exact file with --provider NAME=PATH.
"""
import argparse
import hashlib
import json
import re
import shutil
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.common.exceptions import ELFError
from tools.native import build_a90_factory_bridge as native
from tools.patching import build_a90_aap_gate as aap_patch
from tools.patching import build_a90_factory_bridge as stream_patch

NAME = re.compile(r"^[A-Za-z0-9_.+~-]+$")
HOOKS = {
    "a90_aap_control", "a90_aap_push", "a90_aap_stop",
    "a90_factory_link_filtered", "a90_factory_queue_pop",
    "a90_factory_queue_try_pop", "a90_factory_queue_push",
    "a90_factory_object_unref",
}


def name_ok(name):
    return NAME.fullmatch(name) and name not in (".", "..")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@dataclass(frozen=True)
class Module:
    path: Path
    sha256: str
    soname: str | None
    needed: tuple
    interpreter: str | None
    requires: tuple
    versions: frozenset
    exports: frozenset
    imports: frozenset
    elf_type: str
    search_paths: tuple


def inspect(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f"explicit ELF path must not be a symlink: {path}")
    with path.open("rb") as f:
        elf = ELFFile(f)
        if (elf.elfclass != 32 or not elf.little_endian
                or elf["e_machine"] != "EM_ARM"
                or elf["e_flags"] & 0xff000000 != 0x05000000
                or elf["e_flags"] & 0x200):
            raise ValueError(f"not an ARM EABI5 non-soft-float ELF: {path}")
        dynamic = elf.get_section_by_name(".dynamic")
        symbols = elf.get_section_by_name(".dynsym")
        if dynamic is None or symbols is None:
            raise ValueError(f"not a dynamic ELF: {path}")
        needed = tuple(t.needed for t in dynamic.iter_tags("DT_NEEDED"))
        soname = next((t.soname for t in dynamic.iter_tags("DT_SONAME")), None)
        interp = next((p.get_interp_name() for p in elf.iter_segments()
                       if p["p_type"] == "PT_INTERP"), None)
        if any(not name_ok(n) for n in (*needed, *((soname,) if soname else ()))):
            raise ValueError(f"unsafe or unsupported dependency name: {path}")
        req = elf.get_section_by_name(".gnu.version_r")
        requires = tuple((v.name, a.name) for v, aux in req.iter_versions()
                         for a in aux) if req else ()
        defs = elf.get_section_by_name(".gnu.version_d")
        versions = frozenset(a.name for _, aux in defs.iter_versions()
                             for a in aux) if defs else frozenset()
        exports, imports = set(), set()
        for s in symbols.iter_symbols():
            if not s.name:
                continue
            binding = s["st_info"]["bind"]
            if s["st_shndx"] == "SHN_UNDEF":
                if binding == "STB_GLOBAL":
                    imports.add(s.name)
            elif binding != "STB_LOCAL" and s["st_other"]["visibility"] in (
                    "STV_DEFAULT", "STV_PROTECTED"):
                exports.add(s.name)
        search = tuple(t.rpath if t.entry.d_tag == "DT_RPATH" else t.runpath
                       for t in dynamic.iter_tags()
                       if t.entry.d_tag in ("DT_RPATH", "DT_RUNPATH"))
    return Module(path, digest(path), soname, needed, interp, requires, versions,
                  frozenset(exports), frozenset(imports), elf["e_type"], search)


def inventory(roots):
    """Index regular ELF library files by exact filename and DT_SONAME.

    Do not follow symlinks: an absolute symlink in an extracted root
    filesystem must never resolve into the host filesystem.
    """
    by_name = defaultdict(list)
    rejected = []
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            raise ValueError(f"missing inventory directory: {root}")
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or not path.is_file() or ".so" not in path.name:
                continue
            try:
                m = inspect(path)
                if m.elf_type != "ET_DYN":
                    raise ValueError("not a shared ELF")
            except (ValueError, OSError, ELFError) as error:
                rejected.append({"path":str(path), "reason":str(error)})
                continue
            for n in {path.name,m.soname} - {None}:
                if name_ok(n):
                    by_name[n].append(m)
    return by_name, rejected


def resolve(aap, stream, companion, by_name, overrides=None):
    """Resolve a conservative flat closure; report, never guess, ambiguity."""
    if aap.elf_type != "ET_EXEC" or aap.interpreter != "/lib/ld-linux-armhf.so.3":
        raise ValueError("unexpected A90 executable or interpreter")
    if stream.soname != "libh264streaming.so.0.1" or companion.soname != "liba90_factory_bridge.so":
        raise ValueError("unexpected candidate SONAME")
    if (stream.soname not in aap.needed or companion.soname not in aap.needed
            or companion.soname not in stream.needed):
        raise ValueError("must supply both integrated ELF candidates")
    fixed = dict(overrides or {})
    for m in (stream, companion):
        if m.soname in fixed:
            raise ValueError("cannot override integrated candidate")
        fixed[m.soname] = m
    selected = {}
    required = defaultdict(set)
    missing, conflicts = set(), {}
    queue = deque([(aap.path.name,n) for n in (*aap.needed,Path(aap.interpreter).name)])
    while queue:
        parent, name = queue.popleft()
        required[name].add(parent)
        if name in selected or name in missing or name in conflicts:
            continue
        candidates = [fixed[name]] if name in fixed else by_name.get(name,[])
        hashes = {m.sha256 for m in candidates}
        if not hashes:
            missing.add(name)
            continue
        if len(hashes)>1:
            conflicts[name] = sorted({str(m.path) for m in candidates})
            continue
        m=candidates[0]
        if m.elf_type != "ET_DYN" or (m.soname is not None and m.soname != name):
            raise ValueError(f"provider does not match requested name: {name}: {m.path}")
        selected[name] = m
        queue.extend((name,n) for n in m.needed)
    modules = [aap,*selected.values()]
    version_errors = sorted({(str(m.path),n,v) for m in modules
                             for n,v in m.requires
                             if n in selected and v not in selected[n].versions})
    symbol_errors = []
    hook_errors = []
    # Missing modules may provide additional names; only evaluate closure
    # symbol availability when every known dependency has a provider.
    if not missing and not conflicts:
        available = set().union(*(m.exports for m in modules))
        symbol_errors = sorted({(str(m.path),n) for m in modules
                                for n in m.imports - available})
        for hook in sorted(HOOKS):
            providers = {m.sha256 for m in modules if hook in m.exports}
            if providers != {companion.sha256}:
                hook_errors.append(hook)
    report = {
        "complete": not (missing or conflicts or version_errors or symbol_errors or hook_errors),
        "aap": {"path":str(aap.path),"sha256":aap.sha256},
        "interpreter": aap.interpreter,
        "dependencies": {n:{"path":str(m.path),"sha256":m.sha256,
                            "needed":list(m.needed),"search_paths":list(m.search_paths)}
                         for n,m in sorted(selected.items())},
        "required_by": {n:sorted(parents) for n,parents in sorted(required.items())},
        "missing": sorted(missing),
        "conflicts": conflicts,
        "version_errors": version_errors,
        "unresolved_strong_names": symbol_errors,
        "hook_provider_errors": hook_errors,
        "limitations": "Static flat closure only; not target loader resolution, IFUNC, TLS, symbol version binding, constructors or runtime plugin loading.",
    }
    return report, selected


def stage(destination, aap, selected, report):
    if not report["complete"]:
        raise ValueError("cannot stage an incomplete or inconsistent closure")
    # Destination must be new. Reverify every source before copying and every
    # destination afterward; no overwrite of original extracted firmware.
    lib = destination / "lib"
    entries = [(aap,destination/"bcm_aap"),
               *((m,lib/n) for n,m in sorted(selected.items()))]
    for module,_ in entries:
        if module.path.is_symlink() or digest(module.path) != module.sha256:
            raise ValueError(f"source changed: {module.path}")
    destination.mkdir(parents=False, exist_ok=False)
    lib.mkdir()
    for module,target in entries:
        shutil.copyfile(module.path,target)
        target.chmod(0o755 if target.name in ("bcm_aap","ld-linux-armhf.so.3") else 0o644)
        if digest(target) != module.sha256:
            raise ValueError(f"copy verification failed: {target}")
    (destination/"manifest.json").write_text(json.dumps(report,indent=2)+"\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-aap",type=Path,required=True)
    p.add_argument("--original-stream",type=Path,required=True)
    p.add_argument("--target-libs",type=Path,required=True)
    p.add_argument("--aap",type=Path,required=True)
    p.add_argument("--stream",type=Path,required=True)
    p.add_argument("--companion",type=Path,required=True)
    p.add_argument("--tree",type=Path,action="append",default=[])
    p.add_argument("--provider",action="append",default=[],metavar="NAME=PATH")
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--stage",type=Path)
    p.add_argument("--dual-profile",action="store_true")
    p.add_argument("--ipc-libc",type=Path,help="audit an IPC worker with exact A90 libc and libpthread")
    args=p.parse_args()
    # Require exact generator results, not arbitrary similarly named firmware.
    if args.aap.read_bytes()!=aap_patch.build(args.original_aap.read_bytes(), dual_profile=args.dual_profile):
        p.error("AAP candidate differs from exact-original generator output")
    if args.stream.read_bytes()!=stream_patch.build(args.original_stream.read_bytes()):
        p.error("stream candidate differs from exact-original generator output")
    target={}
    for filename,expected in native.LIBRARIES.items():
        path=args.target_libs/filename
        native.verify(path,expected)
        m=inspect(path)
        target[m.soname]=m
    if args.ipc_libc:
        for path, expected in ((args.ipc_libc, native.LIBC_HASH),
                               (args.ipc_libc.with_name("libpthread.so.0"), native.PTHREAD_HASH)):
            native.verify(path,expected)
            m=inspect(path.resolve())
            target[m.soname]=m
    native.audit(args.companion,args.original_stream,[m.path for m in target.values()],
                 ipc=bool(args.ipc_libc))
    fixed=dict(target)
    for item in args.provider:
        name,sep,path=item.partition("=")
        if not sep or not name_ok(name) or name in fixed:
            p.error(f"invalid duplicate provider: {item}")
        fixed[name]=inspect(Path(path))
    aap,stream,companion=map(inspect,(args.aap,args.stream,args.companion))
    index,rejected=inventory(args.tree)
    report,selected=resolve(aap,stream,companion,index,fixed)
    report["verified_stock_inputs"]={
        "aap":digest(args.original_aap),"stream":digest(args.original_stream),
        "native_libraries":{n:m.sha256 for n,m in target.items()},
    }
    report["rejected_inventory_entries"]=rejected
    with args.report.open("x") as f:
        json.dump(report,f,indent=2)
        f.write("\n")
    if args.stage and report["complete"]:
        stage(args.stage,aap,selected,report)
    print(f"resolved={len(selected)} missing={len(report['missing'])} conflicts={len(report['conflicts'])} complete={report['complete']}")
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
