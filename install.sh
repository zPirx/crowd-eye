#!/usr/bin/env bash
# All-in-one installer: venv + requirements (CPU/GPU) + optional Real-ESRGAN.
set -e
cd "$(dirname "$0")"

if [ ! -d venv ]; then
  echo ">> creating venv (python 3.14)"
  if command -v uv >/dev/null 2>&1; then uv venv venv --python 3.14; else python3 -m venv venv; fi
fi
PY="venv/bin/python"
PIP() { if command -v uv >/dev/null 2>&1; then uv pip install --python "$PY" "$@"; else "$PY" -m pip install "$@"; fi; }

read -rp ">> Torch build? [1] GPU/CUDA  [2] CPU-only : " T
if [ "$T" = "2" ]; then
  echo ">> CPU-only (no nvidia libs)"; PIP -r requirements-cpu.txt
else
  echo ">> GPU/CUDA"; PIP -r requirements.txt
fi

read -rp ">> Enable Real-ESRGAN upscaling? (CPU works but slow) [y/N] : " E
if [[ "$E" =~ ^[Yy]$ ]]; then
  mkdir -p models/esrgan
  "$PY" - <<'PY'
import urllib.request, pathlib
u="https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"
d=pathlib.Path("models/esrgan/RealESRGAN_x4plus.pth")
print(">> weights present") if d.exists() else (print(">> downloading (~64MB)..."), urllib.request.urlretrieve(u,d), print(">> done", d.stat().st_size//1024//1024, "MB"))
PY
  echo ">> Real-ESRGAN enabled."
else
  echo ">> ESRGAN skipped (first use auto-downloads weights if selected)."
fi
echo ">> install complete."
