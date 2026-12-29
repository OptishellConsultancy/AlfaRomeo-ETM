"""Build the offline factory companion and audit every dynamic import."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile
from .build_a90_stream_reconfigure import LIBRARIES

LIBC_HASH = "c60ee9fd45d8211be84640c3de420f968e5a3c04390f2f670a67a9fde16c5204"
PTHREAD_HASH = "2a8e68e51d84f578ba1040410ce5b61836fd3eeeea8224964f608310c996c855"
FACTORY_HASH = "a1edeb511d25e474125998753b480d286c7f6997aa9057ecf8a264f140017815"
# Only these symbols are deliberately resolved by the original loader scope:
FACTORY_GLOBALS = {
    "_ZN14h264_streaming10m_pipelineE",
    "_ZN14h264_streaming5m_srcE",
    "_ZN14h264_streaming7m_parseE",
    "_ZN14h264_streaming11m_videoSinkE",
    "_ZN14h264_streaming12m_parserCapsE",
    "_ZN14h264_streaming13m_TicketQueueE",
}
FACTORY_IMPORTS = {"g_async_queue_pop", "g_async_queue_push", "g_async_queue_try_pop",
                   "pthread_mutex_lock", "pthread_mutex_unlock", "usleep"}
FACTORY_FUNCTIONS = {"h264StreamingPlay", "h264StreamingStop", "h264StreamingPushData"}


def symbols(path):
    with path.open("rb") as f:
        elf = ELFFile(f)
        return {s.name: (s["st_shndx"], s["st_info"]["bind"])
                for s in elf.get_section_by_name(".dynsym").iter_symbols() if s.name}


def verify(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA256 mismatch: {path}")


def audit(output, factory, libraries, ipc=False):
    factory_symbols = symbols(factory)
    available = {name for library in libraries for name, (index, _) in symbols(library).items()
                 if index != "SHN_UNDEF"}
    for name in FACTORY_GLOBALS | FACTORY_FUNCTIONS:
        if name not in factory_symbols or factory_symbols[name][0] == "SHN_UNDEF":
            raise ValueError(f"factory global missing: {name}")
    for name in FACTORY_IMPORTS:
        if factory_symbols.get(name, (None,))[0] != "SHN_UNDEF":
            raise ValueError(f"factory runtime import missing: {name}")
    output_symbols = symbols(output)
    exports = {name for name, (index, binding) in output_symbols.items()
               if index != "SHN_UNDEF" and binding == "STB_GLOBAL"}
    expected_exports = {"a90_factory_link_filtered", "a90_factory_queue_pop",
                        "a90_factory_queue_try_pop", "a90_factory_queue_push",
                        "a90_factory_object_unref", "a90_bridge_submit", "a90_bridge_take",
                        "a90_aap_control", "a90_aap_push", "a90_aap_stop"}
    if ipc:
        expected_exports |= {"a90_projection_register", "a90_projection_unregister"}
    if not expected_exports <= exports:
        raise ValueError("missing bridge exports")
    undefined = {name for name, (index, _) in output_symbols.items() if index == "SHN_UNDEF"}
    unexpected = undefined - available - FACTORY_GLOBALS - FACTORY_IMPORTS - FACTORY_FUNCTIONS
    if unexpected or not (FACTORY_GLOBALS | FACTORY_IMPORTS | FACTORY_FUNCTIONS) <= undefined:
        raise ValueError(f"unexpected companion dynamic imports: {sorted(unexpected)}")
    with output.open("rb") as f:
        elf = ELFFile(f)
        needed = {tag.needed for tag in elf.get_section_by_name(".dynamic").iter_tags("DT_NEEDED")}
        expected = {"libgstreamer-1.0.so.0", "libgobject-2.0.so.0", "libgstvideo-1.0.so.0"}
        if ipc:
            expected |= {"libc.so.6", "libpthread.so.0"}
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or not elf["e_flags"] & 0x400 or needed != expected:
            raise ValueError("unexpected ARM ABI or direct dependencies")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("factory", type=Path)
    p.add_argument("target_lib_directory", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--ipc-libc", type=Path,
                   help="Enable IPC using exact A90 libc and adjacent libpthread.so.0")
    a = p.parse_args()
    verify(a.factory, FACTORY_HASH)
    libraries = []
    for name, expected in LIBRARIES.items():
        path = (a.target_lib_directory / name).resolve()
        verify(path, expected)
        libraries.append(path)
    if a.ipc_libc:
        verify(a.ipc_libc, LIBC_HASH)
        pthread = a.ipc_libc.with_name("libpthread.so.0")
        verify(pthread, PTHREAD_HASH)
        libraries.extend((a.ipc_libc.resolve(), pthread.resolve()))
    if a.output.exists():
        p.error("output already exists")
    source = Path(__file__).resolve().parent
    try:
        # The factory globals and queue/mutex functions are intentional loader imports;
        # unlike a blanket no-undefined relaxation, the audit rejects any other
        # unresolved name not exported by the three exact target libraries.
        # Compile with the target glibc headers (pthread_mutex_t); link separately
        # -nostdlib so no toolchain libc or pthread stub becomes a dependency.
        driver = [sys.executable, "-m", "ziglang", "cc",
                  "-target", "arm-linux-gnueabihf.2.23", "-mcpu=cortex_a9"]
        with tempfile.TemporaryDirectory() as tmp:
            objects = []
            # a90_eabi_support.c defines a hidden __aeabi_uidiv so the Cortex-A9
            # software-division helper resolves inside the DSO (libgcc is not linked).
            sources = ["a90_factory_bridge.c", "a90_stream_reconfigure.c", "a90_eabi_support.c"]
            defines = []
            if a.ipc_libc:
                sources += ["a90_projection_registration.c", "a90_decoded_buffer.c", "a90_frame_margin.c"]
                defines.append("-DA90_DECODED_IPC")
            for name in sources:
                obj = str(Path(tmp) / (name + ".o"))
                subprocess.run(driver + ["-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-fPIC",
                               # No .ARM.exidx unwind tables -> no __aeabi_unwind_cpp_pr0/1 imports.
                               "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
                               *defines, "-c", str(source / name), "-o", obj],
                               check=True)
                objects.append(obj)
            subprocess.run(driver + ["-shared", "-nostdlib", "-Wl,--allow-shlib-undefined",
                           "-Wl,-soname,liba90_factory_bridge.so", "-o", str(a.output),
                           *objects, *map(str, libraries)], check=True)
        audit(a.output, a.factory, libraries, ipc=bool(a.ipc_libc))
    except BaseException:
        a.output.unlink(missing_ok=True)
        raise
    print(hashlib.sha256(a.output.read_bytes()).hexdigest(), a.output)


if __name__ == "__main__":
    main()
