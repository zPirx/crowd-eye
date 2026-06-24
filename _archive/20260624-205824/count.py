#!/usr/bin/env python3
"""Crowd counter — density-map regression (DM-Count / QNRF). CPU only.

Works around an LWCC bug: lwcc hardcodes an unwritable absolute path
'/.lwcc/weights'. We replace its weights_check() with a fixed version
using a real per-user cache directory.
"""

import argparse
import sys
from pathlib import Path

import gdown
from PIL import Image

CACHE = Path.home() / ".lwcc" / "weights"
CACHE.mkdir(parents=True, exist_ok=True)

import lwcc.util.functions as _f


def _weights_check(model_name, model_weights):
    file_name = f"{model_name}_{model_weights}.pth"
    out = CACHE / file_name
    if not out.exists():
        gdown.download(_f.build_url(file_name), str(out), quiet=False)
    return str(out)


_f.weights_check = _weights_check
for _mod in ("CSRNet", "DMCount", "Bay", "SFANet"):
    try:
        m = __import__(f"lwcc.models.{_mod}", fromlist=[_mod])
        if hasattr(m, "weights_check"):
            m.weights_check = _weights_check
    except Exception:
        pass

from lwcc import LWCC

SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def collect(paths):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files += [f for f in sorted(p.iterdir()) if f.suffix.lower() in SUPPORTED]
        elif p.suffix.lower() in SUPPORTED:
            files.append(p)
        else:
            print(f"  \u2717 skipped (unsupported): {p}")
    return files


def check(files):
    print("\U0001F50D Dry-run \u2014 validating images:")
    ok = []
    for f in files:
        try:
            with Image.open(f) as im:
                im.verify()
            print(f"  \u2705 {f.name}")
            ok.append(f)
        except Exception as e:
            print(f"  \u2717 {f.name}: {e}")
    return ok


def run(files, model, weights, full_res):
    for f in files:
        n = LWCC.get_count(
            str(f), model_name=model, model_weights=weights,
            resize_img=not full_res,
        )
        print(f"  \u2705 {f.name}: {round(float(n))} people")


def main():
    ap = argparse.ArgumentParser(description="Count people in overhead crowd images.")
    ap.add_argument("paths", nargs="+", help="image files or a folder")
    ap.add_argument("--model", default="DM-Count")
    ap.add_argument("--weights", default="QNRF", help="QNRF/SHA = dense, SHB = sparse")
    ap.add_argument("--full-res", action="store_true",
                    help="disable auto-resize (better on dense crowds, slower)")
    ap.add_argument("--dry-run", action="store_true", help="validate only, no counting")
    args = ap.parse_args()

    files = collect(args.paths)
    if not files:
        print("\u2717 No supported images found."); sys.exit(1)

    files = check(files)
    if not files:
        print("\u2717 No valid images."); sys.exit(1)
    if args.dry_run:
        print("\U0001F50D Dry-run complete \u2014 no counting performed."); return

    print("\nCounting:")
    run(files, args.model, args.weights, args.full_res)


if __name__ == "__main__":
    main()
