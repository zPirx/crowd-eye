#!/usr/bin/env python3
"""Detection visualizer: marks each counted person and burns in the total.

Dot markers read better than boxes for small aerial heads. Compare the marked
image against heatmap.py's density overlay to see what each method captures.
"""

import argparse
import sys
from pathlib import Path

from ultralytics import YOLO
from PIL import Image, ImageDraw

SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
PERSON_CLASS = 0


def main():
    ap = argparse.ArgumentParser(description="Visualize detected people as markers.")
    ap.add_argument("image")
    ap.add_argument("--model", default="yolo11x.pt")
    ap.add_argument("--conf", type=float, default=0.15)
    ap.add_argument("--imgsz", type=int, default=1536)
    ap.add_argument("--device", default=None)
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = Path(args.image)
    if not src.is_file():
        print(f"  \u2717 not found: {src}"); sys.exit(1)

    if args.dry_run:
        print(f"\U0001F50D Dry-run \u2014 input OK: {src}")
        print(f"   model={args.model} conf={args.conf} imgsz={args.imgsz}")
        return

    model = YOLO(args.model)
    res = model.predict(
        str(src), classes=[PERSON_CLASS], conf=args.conf, imgsz=args.imgsz,
        device=args.device, verbose=False,
    )[0]

    img = Image.open(src).convert("RGB")
    draw = ImageDraw.Draw(img)
    boxes = res.boxes.xyxy.cpu().numpy()
    for x1, y1, x2, y2 in boxes:
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        r = max(3, (x2 - x1) * 0.25)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 0, 0), width=2)

    label = f"detected: {len(boxes)}"
    draw.rectangle([0, 0, 12 + 9 * len(label), 26], fill=(0, 0, 0))
    draw.text((6, 6), label, fill=(255, 255, 255))

    out = Path(args.out) if args.out else src.with_name(src.stem + "_detect.png")
    img.save(out)
    print(f"  \u2705 {src.name}: {len(boxes)} people")
    print(f"  \u2705 marked image: {out}")


if __name__ == "__main__":
    main()
