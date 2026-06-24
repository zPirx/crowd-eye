#!/usr/bin/env python3
"""Run LWCC and save a density-map heatmap overlay with an absolute scale.

--vmax sets the density value that maps to full red. Use the SAME --vmax
across images to compare densities; raise it if everything looks red, lower
it if everything looks blue.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
from matplotlib import cm
try:
    _TURBO = matplotlib.colormaps['turbo']
except AttributeError:
    _TURBO = cm.get_cmap('turbo')
from PIL import Image

import count  # applies the lwcc weights-path patch on import
from lwcc import LWCC


def colorize(density, size, vmax, gamma, max_alpha):
    """Map a 2D density array to an RGBA heatmap on an ABSOLUTE scale."""
    d = np.asarray(density, dtype=np.float32)
    if vmax is None:
        vmax = float(d.max()) if d.max() > 0 else 1.0
    norm = np.clip(d / vmax, 0.0, 1.0)
    shaped = norm ** gamma
    rgba = _TURBO(shaped)                          # HxWx4 floats 0..1
    rgba[..., 3] = np.clip(shaped, 0.0, 1.0) * max_alpha
    arr = (rgba * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA").resize(size, Image.BILINEAR), vmax


def main():
    ap = argparse.ArgumentParser(description="Save a density heatmap overlay.")
    ap.add_argument("image")
    ap.add_argument("--model", default="DM-Count")
    ap.add_argument("--weights", default="QNRF")
    ap.add_argument("--full-res", action="store_true",
                    help="disable auto-resize (better on dense crowds, slower)")
    ap.add_argument("--vmax", type=float, default=None,
                    help="density mapped to full red (fixed scale for comparing images)")
    ap.add_argument("--gamma", type=float, default=0.6,
                    help="contrast curve; <1 lifts faint areas (default 0.6)")
    ap.add_argument("--max-alpha", type=float, default=0.85,
                    help="opacity at hotspots, 0..1 (default 0.85)")
    ap.add_argument("-o", "--out", default=None, help="output overlay path")
    ap.add_argument("--dry-run", action="store_true", help="check input only, no model run")
    args = ap.parse_args()

    src = Path(args.image)
    if not src.is_file():
        print(f"  \u2717 not found: {src}"); sys.exit(1)

    if args.dry_run:
        print(f"\U0001F50D Dry-run \u2014 input OK: {src}")
        print(f"   vmax={args.vmax}  gamma={args.gamma}  max_alpha={args.max_alpha}")
        print(f"   would write: {src.with_name(src.stem + '_heatmap.png')}")
        return

    count_val, density = LWCC.get_count(
        str(src), model_name=args.model, model_weights=args.weights,
        return_density=True, resize_img=not args.full_res,
    )
    d = np.asarray(density, dtype=np.float32)
    print(f"  \u2705 {src.name}: {round(float(count_val))} people")
    print(f"     density max={d.max():.3f}  (use --vmax near this to calibrate color)")

    base = Image.open(src).convert("RGBA")
    overlay, used_vmax = colorize(d, base.size, args.vmax, args.gamma, args.max_alpha)
    blended = Image.alpha_composite(base, overlay)

    out = Path(args.out) if args.out else src.with_name(src.stem + "_heatmap.png")
    blended.convert("RGB").save(out)
    print(f"  \u2705 heatmap saved: {out}  (vmax={used_vmax:.3f})")


if __name__ == "__main__":
    main()
