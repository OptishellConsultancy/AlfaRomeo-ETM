#!/usr/bin/env python3
"""Minimal Tkinter front-end for the custom-FFC pipeline.

Pick the stock firmware, its manifest, and the companion .so; the GUI runs
build_custom_ffc.sh (extract -> inject -> re-gzip -> repack -> verify) and
streams the log. "Build + Sign (TEST key)" additionally runs ffc_sign.py.

This is an offline validation front-end. It produces an UNAUTHENTICATED
CANDIDATE and, at most, a TEST-KEY signature. It does NOT and cannot produce a
build the vehicle will accept — the ETM trusts only the OEM key, for which there
is no owner route (see docs/A90_FFC_Repack_Pipeline.md). It never forges or
bypasses a signature.

Run inside WSL/Linux (needs debugfs/e2fsprogs, gzip, python3+lxml, openssl).
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, ttk

HERE = Path(__file__).resolve().parent
BUILD_SH = HERE / "build_custom_ffc.sh"
SIGN_PY = HERE.parent / "extraction" / "ffc_sign.py"

BANNER = ("Offline validation only. Output is an UNAUTHENTICATED CANDIDATE; a "
          "test-key signature self-verifies but is REJECTED on the vehicle. "
          "No owner route to the OEM key exists.")

# Build on native ext4, never on the Windows drive (/mnt/*, DrvFs/9p): the repack
# does multi-hundred-MB reads/writes that fail with OSError ENOMEM under Windows
# host-memory pressure even when WSL itself has GBs free. Defaulting the output and
# the scratch/work dir here keeps the heavy I/O off DrvFs; DrvFs inputs are staged
# to native first (see App._stage_native).
NATIVE_ROOT = Path.home() / "a90-etm-build"
DEFAULT_OUTDIR = str(NATIVE_ROOT / "out")
NATIVE_WORK = str(NATIVE_ROOT / "work")
NATIVE_INPUTS = NATIVE_ROOT / "inputs"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Custom FFC builder — offline / test-key only")
        self.vars = {k: tk.StringVar() for k in
                     ("stock", "manifest", "companion", "runtime_root", "outdir", "key")}
        self.vars["outdir"].set(DEFAULT_OUTDIR)
        self.q: queue.Queue[str] = queue.Queue()
        self._guess_defaults()

        frm = ttk.Frame(root, padding=10)
        frm.grid(sticky="nsew")
        root.columnconfigure(0, weight=1); root.rowconfigure(0, weight=1)

        wrap = ttk.Label(frm, text=BANNER, wraplength=560, foreground="#a33")
        wrap.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        rows = [("Stock firmware (.bin)", "stock", False),
                ("Manifest (ETM_FFC.xml)", "manifest", False),
                ("Companion (liba90_fullscreen.so.1)", "companion", False),
                ("A90 runtime root (optional projection bench)", "runtime_root", True),
                ("Output folder", "outdir", True),
                ("RSA key (optional; blank = generate test key)", "key", False)]
        for i, (label, key, isdir) in enumerate(rows, start=1):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w")
            ttk.Entry(frm, textvariable=self.vars[key], width=52).grid(
                row=i, column=1, sticky="ew", padx=4)
            ttk.Button(frm, text="…",
                       command=lambda k=key, d=isdir: self._pick(k, d)).grid(
                row=i, column=2)
        frm.columnconfigure(1, weight=1)

        btns = ttk.Frame(frm); btns.grid(row=7, column=0, columnspan=3,
                                         sticky="w", pady=8)
        self.b_build = ttk.Button(btns, text="Build", command=self._build)
        self.b_build.grid(row=0, column=0, padx=(0, 6))
        self.b_sign = ttk.Button(btns, text="Build + Sign (TEST key)",
                                 command=lambda: self._build(sign=True))
        self.b_sign.grid(row=0, column=1)

        self.log = tk.Text(frm, height=20, width=80, wrap="none",
                           font=("monospace", 9))
        self.log.grid(row=8, column=0, columnspan=3, sticky="nsew")
        frm.rowconfigure(8, weight=1)
        sb = ttk.Scrollbar(frm, command=self.log.yview)
        sb.grid(row=8, column=3, sticky="ns"); self.log["yscrollcommand"] = sb.set

        root.after(100, self._drain)

    def _guess_defaults(self):
        """Pre-fill inputs from common locations when the files exist."""
        repo = HERE.parent.parent
        for folder in (repo / "build/firmware/ffc-roundtrip", Path("/mnt/d/Firmware/ETM")):
            stock = folder / "GIORGIO_L1_19163A.090_000_061.bin"
            manifest = folder / "ETM_FFC.xml"
            if stock.is_file() and manifest.is_file():
                self.vars["stock"].set(str(stock))
                self.vars["manifest"].set(str(manifest))
                break

        for companion in (repo / "build/arm/liba90_fullscreen.so.1",
                          Path.home() / "emu_test/liba90_fullscreen.so.1"):
            if companion.is_file():
                self.vars["companion"].set(str(companion))
                break

        runtime = repo / "build/a90-preview/ev_fs"
        if (runtime / "lib").is_dir() and (runtime / "usr/lib").is_dir():
            self.vars["runtime_root"].set(str(runtime.resolve()))

    def _pick(self, key: str, isdir: bool):
        path = (filedialog.askdirectory() if isdir
                else filedialog.askopenfilename())
        if path:
            self.vars[key].set(path)

    def _emit(self, line: str):
        self.q.put(line)

    def _stage_native(self, path: str) -> str:
        """Copy a DrvFs (/mnt/*) input to native ext4 and return the native path.
        Native inputs pass through unchanged. An existing staged copy is reused
        when its size already matches; the copy is written to a .part file and
        atomically renamed only after a size check, so an interrupted run can
        never leave a truncated input behind."""
        if not path.startswith("/mnt/"):
            return path
        src = Path(path)
        if not src.is_file():
            return path  # let the build script report the missing file
        NATIVE_INPUTS.mkdir(parents=True, exist_ok=True)
        dest = NATIVE_INPUTS / src.name
        size = src.stat().st_size
        if dest.is_file() and dest.stat().st_size == size:
            self._emit(f"==> reuse native copy: {src.name} ({size} bytes)\n")
            return str(dest)
        self._emit(f"==> staging to native ext4: {src.name} ({size} bytes)...\n")
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(str(src), str(part))
        if part.stat().st_size != size:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"native staging of {src.name} was incomplete")
        part.replace(dest)
        return str(dest)

    def _drain(self):
        try:
            while True:
                self.log.insert("end", self.q.get_nowait())
                self.log.see("end")
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _build(self, sign: bool = False):
        stock = self.vars["stock"].get().strip()
        manifest = self.vars["manifest"].get().strip()
        companion = self.vars["companion"].get().strip()
        runtime_root = self.vars["runtime_root"].get().strip()
        outdir = self.vars["outdir"].get().strip() or "out"
        key = self.vars["key"].get().strip()
        if not key:
            key = os.getenv("RSA_KEY") or (Path("rsa_key.pem").read_text() if Path("rsa_key.pem").is_file() else "")
        if not (stock and manifest and companion):
            self._emit("! choose stock firmware, manifest, and companion first\n")
            return
        self.b_build["state"] = self.b_sign["state"] = "disabled"
        self.log.delete("1.0", "end")

        def run():
            try:
                # Stage DrvFs inputs onto native ext4 and keep the scratch/work dir
                # native too, so the heavy repack I/O never touches the Windows
                # drive (avoids ENOMEM under host-memory pressure).
                stock_n = self._stage_native(stock)
                manifest_n = self._stage_native(manifest)
                companion_n = self._stage_native(companion)
                env = dict(os.environ, STOCK_BIN=stock_n, MANIFEST=manifest_n,
                           COMPANION=companion_n, OUT_DIR=outdir, WORK=NATIVE_WORK,
                           A90_RUNTIME_ROOT=runtime_root)
                self._stream(["bash", str(BUILD_SH)], env)
                if sign:
                    signed = str(Path(outdir) / "CUSTOM_FFC.signed.xml")
                    cmd = ["python3", str(SIGN_PY),
                           str(Path(outdir) / "CUSTOM_FFC.xml"), signed]
                    if key:
                        cmd += ["--key", key]
                    else:
                        cmd += ["--gen-test-key", str(Path(outdir) / "test_rsa2048.pem")]
                    self._emit("\n==> signing (test key)\n")
                    self._stream(cmd, env)
            except Exception as exc:  # noqa: BLE001
                self._emit(f"\n! {exc}\n")
            finally:
                self.root.after(0, self._reenable)

        threading.Thread(target=run, daemon=True).start()

    def _stream(self, cmd: list[str], env: dict):
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
        assert proc.stdout is not None
        for line in proc.stdout:
            self._emit(line)
        rc = proc.wait()
        self._emit(f"[exit {rc}]\n")
        if rc:
            raise subprocess.CalledProcessError(rc, cmd)

    def _reenable(self):
        self.b_build["state"] = self.b_sign["state"] = "normal"


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
