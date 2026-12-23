#!/usr/bin/env python3
"""Minimal Tkinter front-end for the custom-FFC pipeline.

Pick the stock firmware, its manifest, and the companion .so; the GUI runs
build_custom_ffc.sh (extract -> inject -> re-gzip -> repack -> verify) and
streams the log. "Build + Sign (TEST key)" additionally runs ffc_sign.py.

This is an offline validation front-end. It produces an UNAUTHENTICATED
CANDIDATE and, at most, a TEST-KEY signature. It does NOT and cannot produce a
build the vehicle will accept — the ETM trusts only the OEM key, for which there
is no owner route (see docs/A90_FFC_Repack_Pipeline.md). It never forges or
bypasses a signature (AGENTS.md).

Run inside WSL/Linux (needs debugfs/e2fsprogs, gzip, python3+lxml, openssl).
"""
from __future__ import annotations

import os
import queue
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


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Custom FFC builder — offline / test-key only")
        self.vars = {k: tk.StringVar() for k in
                     ("stock", "manifest", "companion", "runtime_root", "outdir", "key")}
        self.vars["outdir"].set(str(Path.cwd() / "out"))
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
        candidates = {
            "stock": ["/mnt/d/Firmware/ETM/GIORGIO_L1_19163A.090_000_061.bin"],
            "manifest": ["/mnt/d/Firmware/ETM/ETM_FFC.xml"],
            "companion": [str(repo / "build/arm/liba90_fullscreen.so.1"),
                          str(Path.home() / "emu_test/liba90_fullscreen.so.1")],
        }
        for key, paths in candidates.items():
            for p in paths:
                if Path(p).is_file():
                    self.vars[key].set(p)
                    break

    def _pick(self, key: str, isdir: bool):
        path = (filedialog.askdirectory() if isdir
                else filedialog.askopenfilename())
        if path:
            self.vars[key].set(path)

    def _emit(self, line: str):
        self.q.put(line)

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
        if not (stock and manifest and companion):
            self._emit("! choose stock firmware, manifest, and companion first\n")
            return
        self.b_build["state"] = self.b_sign["state"] = "disabled"
        self.log.delete("1.0", "end")

        def run():
            try:
                env = dict(os.environ, STOCK_BIN=stock, MANIFEST=manifest,
                           COMPANION=companion, OUT_DIR=outdir,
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
