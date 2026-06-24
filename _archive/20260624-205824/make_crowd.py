#!/usr/bin/env python3
"""Generate a synthetic overhead-crowd reference image with a known count."""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def make_background(w, h, rng):
    """Noisy, mildly textured ground."""
    base = rng.integers(90, 130)
    noise = rng.normal(0, 18, (h, w, 3))
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").filter(ImageFilter.GaussianBlur(1.2))
    return img


def draw_person(draw, x, y, r, rng):
    """A head-from-above: filled circle + darker rim + small shoulder ellipse."""
    skin = tuple(int(c) for c in rng.integers([60, 50, 45], [210, 180, 160]))
    rim = tuple(max(0, c - 40) for c in skin)
    # shoulders (slightly larger, behind head)
    draw.ellipse([x - r * 1.4, y - r * 1.1, x + r * 1.4, y + r * 1.3],
                 fill=tuple(max(0, c - 25) for c in skin))
    # head
    draw.ellipse([x - r, y - r, x + r, y + r], fill=skin, outline=rim, width=1)


def generate(w, h, count, seed, clustered):
    rng = np.random.default_rng(seed)
    img = make_background(w, h, rng)
    draw = ImageDraw.Draw(img)

    if clustered:
        # pick a few cluster centers, scatter people around them
        n_clusters = max(1, count // 60)
        centers = rng.uniform([0, 0], [w, h], (n_clusters, 2))
        pts = []
        for _ in range(count):
            c = centers[rng.integers(n_clusters)]
            p = c + rng.normal(0, min(w, h) * 0.08, 2)
            pts.append(np.clip(p, [8, 8], [w - 8, h - 8]))
    else:
        pts = rng.uniform([8, 8], [w - 8, h - 8], (count, 2))

    for x, y in pts:
        r = float(rng.uniform(4, 8))
        draw_person(draw, x, y, r, rng)

    return img.filter(ImageFilter.GaussianBlur(0.4))


def main():
    ap = argparse.ArgumentParser(description="Generate a synthetic crowd reference image.")
    ap.add_argument("-n", "--count", type=int, default=500, help="number of people to draw")
    ap.add_argument("-W", "--width", type=int, default=1200)
    ap.add_argument("-H", "--height", type=int, default=800)
    ap.add_argument("-o", "--out", default="pictures/synthetic_crowd.png")
    ap.add_argument("-s", "--seed", type=int, default=42, help="reproducible RNG seed")
    ap.add_argument("--clustered", action="store_true", help="group people instead of uniform")
    ap.add_argument("--dry-run", action="store_true", help="🔍 show settings, generate nothing")
    args = ap.parse_args()

    out = Path(args.out)

    if args.dry_run:
        print("🔍 Dry-run — would generate:")
        print(f"   size   : {args.width}x{args.height}")
        print(f"   count  : {args.count} (ground truth)")
        print(f"   layout : {'clustered' if args.clustered else 'uniform'}")
        print(f"   seed   : {args.seed}")
        print(f"   output : {out}")
        return

    out.parent.mkdir(parents=True, exist_ok=True)
    img = generate(args.width, args.height, args.count, args.seed, args.clustered)
    img.save(out)
    print(f"  ✅ wrote {out}  —  ground-truth count: {args.count}")


if __name__ == "__main__":
    main()