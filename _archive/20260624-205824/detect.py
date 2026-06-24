#!/usr/bin/env python3
"""Count people by detection (YOLO). Boxes each visible person, counts boxes.

Complements count.py: detection wins on sparse/separable crowds; density
regression (count.py) wins on dense packed crowds. Uses the GPU if present.
"""

import argparse
import sys
from pathlib import Path

from ultralytics import YOLO

SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
PERSON_CLASS = 0  # COCO class id for 'person'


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


def run(files, model_name, conf, imgsz, save, device):
    model = YOLO(model_name)
    for f in files:
        res = model.predict(
            str(f), classes=[PERSON_CLASS], conf=conf, imgsz=imgsz,
            device=device, verbose=False, save=save,
        )[0]
        n = len(res.boxes)
        print(f"  \u2705 {f.name}: {n} people")
        if save:
            print(f"     boxed image: {res.save_dir}/{f.name}")


def main():
    ap = argparse.ArgumentParser(description="Count people via YOLO detection.")
    ap.add_argument("paths", nargs="+", help="image files or a folder")
    ap.add_argument("--model", default="yolo11x.pt",
                    help="yolo11n/s/m/l/x.pt or yolo26n/s/m/l/x.pt (auto-downloads)")
    ap.add_argument("--conf", type=float, default=0.25,
                    help="confidence threshold; LOWER = more sensitive (default 0.25)")
    ap.add_argument("--imgsz", type=int, default=1280,
                    help="inference size; HIGHER finds smaller/distant people (default 1280)")
    ap.add_argument("--device", default=None,
                    help="'0' for GPU, 'cpu' to force CPU (default: auto)")
    ap.add_argument("--save", action="store_true", help="write boxed image to runs/")
    ap.add_argument("--dry-run", action="store_true", help="list inputs, no detection")
    args = ap.parse_args()

    files = collect(args.paths)
    if not files:
        print("\u2717 No supported images found."); sys.exit(1)

    if args.dry_run:
        print("\U0001F50D Dry-run \u2014 would detect on:")
        for f in files:
            print(f"   {f}")
        print(f"   model={args.model} conf={args.conf} imgsz={args.imgsz}")
        return

    print("Detecting:")
    run(files, args.model, args.conf, args.imgsz, args.save, args.device)


if __name__ == "__main__":
    main()
