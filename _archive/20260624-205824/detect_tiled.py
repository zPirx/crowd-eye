#!/usr/bin/env python3
"""Tiled (SAHI) person detection for crowded aerial scenes.

Slices the image into overlapping tiles, runs YOLO on each at native scale,
merges with de-duplication. Catches clustered/small people that whole-image
YOLO misses. Marks each detection and burns in the total.
"""

import argparse
import sys
from pathlib import Path

import torch
from sahi import AutoDetectionModel
from sahi.predict import get_sliced_prediction
from PIL import Image, ImageDraw

PERSON_CLASS = 0
EXCLUDE = [i for i in range(80) if i != PERSON_CLASS]  # keep only 'person'


def main():
    ap = argparse.ArgumentParser(description="Tiled person detection (SAHI + YOLO).")
    ap.add_argument("image")
    ap.add_argument("--model", default="yolo11x.pt")
    ap.add_argument("--conf", type=float, default=0.2)
    ap.add_argument("--slice", type=int, default=768, help="tile size in px (default 512)")
    ap.add_argument("--overlap", type=float, default=0.2, help="tile overlap ratio (default 0.2)")
    ap.add_argument("--imgsz", type=int, default=1280, help="per-tile inference size (default 1280)")
    ap.add_argument("--device", default=None, help="'cuda:0' for GPU, 'cpu' to force CPU")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = Path(args.image)
    if not src.is_file():
        print(f"  \u2717 not found: {src}"); sys.exit(1)

    device = args.device or ("cuda:0" if torch.cuda.is_available() else "cpu")

    if args.dry_run:
        print(f"\U0001F50D Dry-run \u2014 input OK: {src}")
        print(f"   model={args.model} conf={args.conf} slice={args.slice} "
              f"overlap={args.overlap} imgsz={args.imgsz} device={device}")
        return

    model = AutoDetectionModel.from_pretrained(
        model_type="ultralytics", model_path=args.model,
        confidence_threshold=args.conf, device=device,
        image_size=args.imgsz,
    )

    result = get_sliced_prediction(
        str(src), model,
        slice_height=args.slice, slice_width=args.slice,
        overlap_height_ratio=args.overlap, overlap_width_ratio=args.overlap,
        exclude_classes_by_id=EXCLUDE,
        verbose=0,
    )

    preds = result.object_prediction_list
    img = Image.open(src).convert("RGB")
    draw = ImageDraw.Draw(img)
    for p in preds:
        b = p.bbox
        cx, cy = (b.minx + b.maxx) / 2, (b.miny + b.maxy) / 2
        r = max(3, (b.maxx - b.minx) * 0.25)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 0, 0), width=2)

    label = f"tiled detected: {len(preds)}  (device {device})"
    draw.rectangle([0, 0, 12 + 8 * len(label), 26], fill=(0, 0, 0))
    draw.text((6, 6), label, fill=(255, 255, 255))

    out = Path(args.out) if args.out else src.with_name(src.stem + "_tiled.png")
    img.save(out)
    print(f"  \u2705 {src.name}: {len(preds)} people")
    print(f"  \u2705 marked image: {out}")


if __name__ == "__main__":
    main()
