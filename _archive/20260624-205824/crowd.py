#!/usr/bin/env python3
"""Router: auto-pick detection vs density per image.

Runs tiled YOLO detection. Estimates crowd separability from detection
spacing. If the scene looks packed (detections crammed together -> likely
heavy occlusion -> detection undercounts), flags it for the density heatmap.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import torch
from sahi import AutoDetectionModel
from sahi.predict import get_sliced_prediction

import count  # applies lwcc weights-path patch
from lwcc import LWCC

SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
PERSON_CLASS = 0
EXCLUDE = [i for i in range(80) if i != PERSON_CLASS]


def collect(paths):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files += [f for f in sorted(p.iterdir())
                      if f.suffix.lower() in SUPPORTED and "_tiled" not in f.stem
                      and "_heatmap" not in f.stem and "_detect" not in f.stem]
        elif p.suffix.lower() in SUPPORTED:
            files.append(p)
    return files


def packedness(preds, img_wh):
    """0..1 score: how crammed detections are. High = likely occlusion."""
    if len(preds) < 5:
        return 0.0
    centers = np.array([[(p.bbox.minx + p.bbox.maxx) / 2,
                         (p.bbox.miny + p.bbox.maxy) / 2] for p in preds])
    sizes = np.array([max(p.bbox.maxx - p.bbox.minx, p.bbox.maxy - p.bbox.miny)
                      for p in preds])
    med_size = float(np.median(sizes)) or 1.0
    # nearest-neighbour distance per detection, in units of person-size
    from scipy.spatial import cKDTree
    tree = cKDTree(centers)
    d, _ = tree.query(centers, k=2)
    nn = d[:, 1] / med_size
    # fraction of people whose nearest neighbour is closer than one body width
    return float((nn < 1.0).mean())


def route(f, model, density_weights, full_res, threshold):
    res = get_sliced_prediction(
        str(f), model, slice_height=768, slice_width=768,
        overlap_height_ratio=0.2, overlap_width_ratio=0.2,
        exclude_classes_by_id=EXCLUDE, verbose=0,
    )
    preds = res.object_prediction_list
    det_count = len(preds)

    try:
        score = packedness(preds, None)
    except Exception:
        score = 0.0

    dens = round(float(LWCC.get_count(
        str(f), model_name="DM-Count", model_weights=density_weights,
        resize_img=not full_res)))

    use_density = (score >= threshold) or (det_count < 10 and dens >= 30)

    method = "density" if use_density else "detection"
    final = dens if use_density else det_count
    return {
        "file": f.name, "method": method, "count": final,
        "det_count": det_count, "density_count": dens,
        "packedness": round(score, 2),
    }


def main():
    ap = argparse.ArgumentParser(description="Auto-route crowd counting per image.")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--model", default="yolo11x.pt")
    ap.add_argument("--conf", type=float, default=0.1)
    ap.add_argument("--imgsz", type=int, default=1280, help="per-tile inference size")
    ap.add_argument("--density-weights", default="QNRF")
    ap.add_argument("--full-res", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.35,
                    help="packedness above which to use density (default 0.35)")
    ap.add_argument("--device", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    files = collect(args.paths)
    if not files:
        print("\u2717 No supported images found."); sys.exit(1)

    device = args.device or ("cuda:0" if torch.cuda.is_available() else "cpu")

    if args.dry_run:
        print(f"\U0001F50D Dry-run \u2014 would route {len(files)} image(s), device={device}")
        for f in files:
            print(f"   {f}")
        return

    model = AutoDetectionModel.from_pretrained(
        model_type="ultralytics", model_path=args.model,
        confidence_threshold=args.conf, device=device, image_size=args.imgsz,
    )

    print(f"Routing {len(files)} image(s)  (device {device}):")
    for f in files:
        r = route(f, model, args.density_weights, args.full_res, args.threshold)
        tag = "\U0001F4CD" if r["method"] == "detection" else "\U0001F525"
        print(f"  \u2705 {tag} {r['file']}: {r['count']} people "
              f"[{r['method']}, det={r['det_count']}, "
              f"dens={r['density_count']}, packed={r['packedness']}]")


if __name__ == "__main__":
    main()
