#!/usr/bin/env bash
# Check for the pipeline's dependencies and install any that are missing.
# System packages via apt (needs sudo); python lxml via pip (into the active
# venv if one is sourced, else --user). Safe to run repeatedly: it installs
# only what is actually absent, so a fully-provisioned machine never prompts.
set -u

have()  { command -v "$1" >/dev/null 2>&1; }
pyhas() { python3 -c "import $1" >/dev/null 2>&1; }

apt_pkgs=()
have gzip     || apt_pkgs+=(gzip)
have openssl  || apt_pkgs+=(openssl)
have debugfs  || apt_pkgs+=(e2fsprogs)   # debugfs + e2fsck
have make     || apt_pkgs+=(make)
pyhas tkinter || apt_pkgs+=(python3-tk)
have python3  || apt_pkgs+=(python3 python3-pip)

if [ "${#apt_pkgs[@]}" -gt 0 ]; then
  echo "[preflight] installing system packages: ${apt_pkgs[*]}"
  if have sudo; then
    sudo apt-get update -qq || true
    sudo apt-get install -y "${apt_pkgs[@]}" || {
      echo "[preflight] apt install failed. Install manually: ${apt_pkgs[*]}" >&2
      exit 1
    }
  else
    echo "[preflight] 'sudo' not found; install manually: ${apt_pkgs[*]}" >&2
    exit 1
  fi
else
  echo "[preflight] system packages OK"
fi

if ! pyhas lxml; then
  echo "[preflight] installing python package: lxml"
  python3 -m pip install lxml 2>/dev/null \
    || python3 -m pip install --user lxml \
    || { echo "[preflight] could not install lxml" >&2; exit 1; }
else
  echo "[preflight] python lxml OK"
fi

# Final sanity: the two imports the GUI/pipeline need.
python3 -c "import tkinter, lxml" 2>/dev/null \
  && echo "[preflight] all dependencies satisfied" \
  || { echo "[preflight] tkinter/lxml still unavailable for this python3" >&2; exit 1; }
