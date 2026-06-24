#!/usr/bin/env python3
"""Shared crowd-counting engine: detection, density, routing, overlays."""

import os
from pathlib import Path

import numpy as np
import torch
import matplotlib
matplotlib.use("Agg")
from PIL import Image, ImageDraw

# --- LWCC weights-path patch (must run before lwcc import) ---
import gdown
CACHE = Path(__file__).parent / "models" / "density"
CACHE.mkdir(parents=True, exist_ok=True)
import lwcc.util.functions as _f


def _weights_check(model_name, model_weights):
    fn = f"{model_name}_{model_weights}.pth"
    out = CACHE / fn
    if not out.exists():
        gdown.download(_f.build_url(fn), str(out), quiet=False)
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
from sahi import AutoDetectionModel
from sahi.predict import get_sliced_prediction

try:
    _TURBO = matplotlib.colormaps["turbo"]
except AttributeError:
    from matplotlib import cm
    _TURBO = cm.get_cmap("turbo")

YOLO_DIR = Path(__file__).parent / "models" / "yolo"
YOLO_DIR.mkdir(parents=True, exist_ok=True)

# Make Ultralytics download weights into models/yolo instead of CWD.
import os as _os
_os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(__file__).parent / "models"))


def resolve_yolo(name):
    """Return a path inside models/yolo for the given weight name."""
    if _os.path.isabs(name):
        return name
    return str(YOLO_DIR / name)


SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
PERSON_CLASS = 0
EXCLUDE = [i for i in range(80) if i != PERSON_CLASS]

_DET_MODEL = {"key": None, "model": None}


def pick_device(use_gpu):
    if use_gpu and torch.cuda.is_available():
        return "cuda:0"
    return "cpu"


def get_detector(model_path, conf, imgsz, device):
    key = (model_path, conf, imgsz, device)
    if _DET_MODEL["key"] != key:
        resolved = resolve_yolo(model_path)
        # If the weight isn't present yet, download it INTO models/yolo by
        # temporarily switching the working directory there.
        cwd = _os.getcwd()
        try:
            _os.chdir(str(YOLO_DIR))
            load_path = resolved if _os.path.exists(resolved) else model_path
            _DET_MODEL["model"] = AutoDetectionModel.from_pretrained(
                model_type="ultralytics", model_path=load_path,
                confidence_threshold=conf, device=device, image_size=imgsz,
            )
        finally:
            _os.chdir(cwd)
        _DET_MODEL["key"] = key
    return _DET_MODEL["model"]


def detect(path, model_path, conf, imgsz, slice_px, overlap, device):
    model = get_detector(model_path, conf, imgsz, device)
    res = get_sliced_prediction(
        str(path), model, slice_height=slice_px, slice_width=slice_px,
        overlap_height_ratio=overlap, overlap_width_ratio=overlap,
        exclude_classes_by_id=EXCLUDE, verbose=0,
    )
    return res.object_prediction_list


DENSITY_MATRIX = {
    "DM-Count": ["QNRF", "SHA", "SHB"],
    "CSRNet": ["SHA", "SHB", "QNRF"],
    "Bay": ["SHA", "SHB", "QNRF"],
    "SFANet": ["SHA", "SHB"],
}


def density(path, weights, full_res, model_name="DM-Count"):
    valid = DENSITY_MATRIX.get(model_name, ["QNRF"])
    if weights not in valid:
        weights = valid[0]
    c, d = LWCC.get_count(str(path), model_name=model_name,
                          model_weights=weights, return_density=True,
                          resize_img=not full_res)
    if c is None:
        return 0, np.zeros((1, 1), dtype=np.float32)
    return round(float(c)), np.asarray(d, dtype=np.float32)


def packedness(preds):
    if len(preds) < 5:
        return 0.0
    centers = np.array([[(p.bbox.minx + p.bbox.maxx) / 2,
                         (p.bbox.miny + p.bbox.maxy) / 2] for p in preds])
    sizes = np.array([max(p.bbox.maxx - p.bbox.minx, p.bbox.maxy - p.bbox.miny)
                      for p in preds])
    med = float(np.median(sizes)) or 1.0
    from scipy.spatial import cKDTree
    tree = cKDTree(centers)
    dd, _ = tree.query(centers, k=2)
    return float(((dd[:, 1] / med) < 1.0).mean())


def detection_overlay(path, preds):
    img = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(img)
    for p in preds:
        b = p.bbox
        cx, cy = (b.minx + b.maxx) / 2, (b.miny + b.maxy) / 2
        r = max(3, (b.maxx - b.minx) * 0.25)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 0, 0), width=2)
    return img


def density_overlay(path, dmap, vmax=None, gamma=0.6, max_alpha=0.85):
    base = Image.open(path).convert("RGBA")
    d = np.asarray(dmap, dtype=np.float32)
    if vmax is None:
        vmax = float(d.max()) if d.max() > 0 else 1.0
    shaped = np.clip(d / vmax, 0, 1) ** gamma
    rgba = _TURBO(shaped)
    rgba[..., 3] = np.clip(shaped, 0, 1) * max_alpha
    hm = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA").resize(
        base.size, Image.BILINEAR)
    return Image.alpha_composite(base, hm).convert("RGB")


def analyze(path, settings):
    """Run detection and/or density based on settings['mode'].

    mode = 'auto'      -> run both, route automatically
    mode = 'detection' -> run detection only
    mode = 'density'   -> run density only
    """
    s = settings
    mode = s.get("mode", "auto")
    device = pick_device(s["use_gpu"])

    preds, det_count, score = None, None, 0.0
    dens_count, dmap = None, None

    run_det = mode in ("auto", "detection")
    run_dens = mode in ("auto", "density")

    if run_det:
        preds = detect(path, s["model"], s["conf"], s["imgsz"],
                       s["slice"], s["overlap"], device)
        det_count = len(preds)
        try:
            score = packedness(preds)
        except Exception:
            pass
    if run_dens:
        dens_count, dmap = density(path, s["density_weights"], s["full_res"],
                                   model_name=s.get("density_model", "DM-Count"))

    if mode == "detection":
        method, ratio = "detection", None
    elif mode == "density":
        method, ratio = "density", None
    else:
        if det_count and det_count > 0 and dens_count is not None:
            ratio = dens_count / det_count
        else:
            ratio = float("inf")
        method = "density" if ratio >= s.get("ratio", 5.0) else "detection"

    return {
        "file": Path(path).name, "path": str(path),
        "auto_method": method, "method": method,
        "det_count": det_count, "density_count": dens_count,
        "packedness": round(score, 2) if score is not None else 0,
        "ratio": round(ratio, 1) if (ratio is not None and ratio != float("inf")) else None,
        "heat_vmax": s.get("heat_vmax") or None,
        "preds": preds, "dmap": dmap, "device": device,
    }


def render_both(record):
    """Render available overlays; missing method falls back to original image."""
    from PIL import Image
    base = Image.open(record["path"]).convert("RGB")
    if record.get("preds") is not None:
        det_img = detection_overlay(record["path"], record["preds"])
    else:
        det_img = base.copy()
    if record.get("dmap") is not None:
        dens_img = density_overlay(record["path"], record["dmap"],
                                   vmax=record.get("heat_vmax"))
    else:
        dens_img = base.copy()
    return det_img, dens_img


def render(record):
    """Produce the overlay image for the record's CURRENT method."""
    if record["method"] == "density":
        return density_overlay(record["path"], record["dmap"],
                               vmax=record.get("heat_vmax"))
    return detection_overlay(record["path"], record["preds"])


def count_for(record):
    if record["method"] == "density":
        return record.get("density_count") or 0
    return record.get("det_count") or 0


def collect(folder):
    p = Path(folder)
    if not p.is_dir():
        return []
    out = []
    for f in sorted(p.iterdir()):
        if f.suffix.lower() in SUPPORTED and not any(
                t in f.stem for t in ("_tiled", "_heatmap", "_detect", "_overlay")):
            out.append(f)
    return out
