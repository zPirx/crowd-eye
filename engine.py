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
    "CSRNet": ["SHA", "SHB"],
    "Bay": ["QNRF", "SHA", "SHB"],
    "SFANet": ["SHB"],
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


UPSCALE_METHODS = {"lanczos": Image.LANCZOS, "bicubic": Image.BICUBIC,
                   "bilinear": Image.BILINEAR}

ESRGAN_DIR = Path(__file__).parent / "models" / "esrgan"
ESRGAN_DIR.mkdir(parents=True, exist_ok=True)
_ESRGAN = {"model": None}


def _get_esrgan():
    """Lazy vendored Real-ESRGAN x4 loader (torch-only, no basicsr)."""
    if _ESRGAN["model"] is None:
        try:
            import torch
            import engine_esrgan as _E
        except ImportError as e:
            raise RuntimeError("torch missing -- run ./install.sh") from e
        wpath = ESRGAN_DIR / "RealESRGAN_x4plus.pth"
        if not wpath.exists():
            import urllib.request
            url = ("https://github.com/xinntao/Real-ESRGAN/releases/"
                   "download/v0.1.0/RealESRGAN_x4plus.pth")
            urllib.request.urlretrieve(url, wpath)   # first-use auto-fetch (~64MB)
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _ESRGAN["model"] = {"net": _E.load_rrdbnet(str(wpath), dev), "dev": dev}
    return _ESRGAN["model"]


def upscale(src, dst, factor=2, method="lanczos", dry_run=False, tile=512):
    """Uniform integer upscale. Aspect preserved -> normalized tags stay valid."""
    im = Image.open(src).convert("RGB")
    w, h = im.size
    nw = max(1, round(w * factor))
    nh = max(1, round(nw * h / w))   # derive h from w -> aspect exact, tags stay valid
    info = {"old": [w, h], "new": [nw, nh], "factor": factor, "method": method}
    if dry_run:
        return info
    if method == "esrgan":
        import numpy as _np
        import engine_esrgan as _E
        m = _get_esrgan()
        arr = _np.array(im)[:, :, ::-1].copy()          # RGB->BGR
        out = _E.enhance(m["net"], arr, m["dev"], tile=tile)  # native x4, tiled
        out_im = Image.fromarray(out[:, :, ::-1].copy()) # BGR->RGB
        if out_im.size != (nw, nh):                      # exact factor, aspect-exact
            out_im = out_im.resize((nw, nh), Image.LANCZOS)
        out_im.save(dst, quality=95)
        return info
    resample = UPSCALE_METHODS.get(method, Image.LANCZOS)
    im.resize((nw, nh), resample).save(dst, quality=95)
    return info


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


def _plateaus(curve, n, tol):
    """Maximal anchor-windows where counts stay within +/-tol of window start."""
    runs, i, L = [], 0, len(curve)
    while i < L:
        j = i + 1
        while j < L and abs(curve[j]["count"] - curve[i]["count"]) <= tol:
            j += 1
        if j - i >= n:
            runs.append((i, j)); i = j
        else:
            i += 1
    return runs


def _pick_winner(curve, method, pick, sw):
    """Resolve winning conf from a cached curve. Pure math, no detection re-run."""
    if len(curve) <= 1:
        return curve[0]["conf"] if curve else 0.25
    if method == "max":
        # Favor more detections: highest count, tie-broken toward the stricter
        # (higher) conf so we don't go lower than needed for that count.
        return max(curve, key=lambda p: (p["count"], p["conf"]))["conf"]
    if method == "plateau":
        n = int(sw.get("plateau_n", 3)); tol = float(sw.get("plateau_tol", 2))
        runs = _plateaus(curve, n, tol)
        if not runs:
            return curve[-1]["conf"]
        if pick == "longest":
            i, _ = max(runs, key=lambda r: r[1] - r[0])
        else:
            i, _ = runs[0]
        return curve[i]["conf"]
    slope_t = float(sw.get("knee_slope", 1.0))
    for k in range(1, len(curve)):
        dconf = curve[k]["conf"] - curve[k - 1]["conf"]
        dcount = abs(curve[k]["count"] - curve[k - 1]["count"])
        slope = (dcount / dconf) if dconf else 0.0
        if slope <= slope_t:
            return curve[k - 1]["conf"]
    return curve[-1]["conf"]


def sweep_optimize(path, settings):
    """Detection confidence sweep (ROADMAP s8.1). Finds where the count
    STABILIZES and picks it -- heuristic 'most stable', NOT ground truth.
    Returns an analyze-shaped detection record + the full sweep curve."""
    s = settings
    sw = s.get("sweep", {})
    lo = float(sw.get("range_lo", 0.01)); hi = float(sw.get("range_hi", 0.60))
    step = abs(float(sw.get("step", 0.05))) or 0.05
    if lo > hi:                 # tolerate a reversed range instead of crashing
        lo, hi = hi, lo
    lo = max(0.0, lo)
    method = sw.get("method", "current"); pick = sw.get("pick", "lowest")
    device = pick_device(s["use_gpu"])

    confs, c = [], lo
    while c <= hi + 1e-9:
        confs.append(round(c, 4)); c += step
    if not confs:              # degenerate range (lo == hi after rounding, etc.)
        confs = [round(lo, 4)]

    curve, cache = [], {}
    for cf in confs:
        preds = detect(path, s["model"], cf, s["imgsz"],
                       s["slice"], s["overlap"], device)
        try:
            pk = packedness(preds)
        except Exception:
            pk = 0.0
        cache[cf] = preds
        curve.append({"conf": cf, "count": len(preds), "packedness": round(pk, 2)})

    if method == "current":    # analysis only: keep the user's conf, just add the curve
        cur = float(s.get("conf", 0.25))
        win_conf = min(curve, key=lambda p: abs(p["conf"] - cur))["conf"]
    else:
        win_conf = _pick_winner(curve, method, pick, sw)
    preds = cache.get(win_conf, next(iter(cache.values())))
    try:
        score = packedness(preds)
    except Exception:
        score = 0.0

    return {
        "file": Path(path).name, "path": str(path),
        "auto_method": "detection", "method": "detection",
        "det_count": len(preds), "density_count": None,
        "packedness": round(score, 2), "ratio": None,
        "heat_vmax": s.get("heat_vmax") or None,
        "preds": preds, "dmap": None, "device": device,
        "conf_used": win_conf,
        "sweep": {"curve": curve, "winner_conf": win_conf,
                  "method": method, "pick": pick},
        "_cache": cache,   # popped by the API to pre-render per-conf candidates
    }


def density_combo(path, model_name, weights, full_res):
    """Run ONE density model/weights combo. Returns a plain dict so it can be
    streamed one at a time. dmap is kept for the consensus step."""
    try:
        cnt, dm = density(path, weights, full_res, model_name=model_name)
        return {"model": model_name, "weights": weights, "count": cnt, "dmap": dm}
    except Exception as e:
        return {"model": model_name, "weights": weights, "count": None, "error": str(e)}


def density_consensus(path, combos, settings):
    """Build the median-consensus record from a list of density_combo() results.
    No ground truth -> 'plausible', not exact. Renders the combo whose count is
    closest to the median and reports the full spread so disagreement is visible."""
    s = settings
    ok = [c for c in combos if c.get("count") is not None]
    if not ok:
        raise RuntimeError("all density combos failed")
    counts = sorted(c["count"] for c in ok)
    n = len(counts)
    median = counts[n // 2] if n % 2 else (counts[n // 2 - 1] + counts[n // 2]) / 2
    winner = min(ok, key=lambda c: abs(c["count"] - median))

    summary = {
        "combos": [{"model": c["model"], "weights": c["weights"],
                    "count": c.get("count"), "error": c.get("error")} for c in combos],
        "median": round(float(median), 1), "min": counts[0], "max": counts[-1],
        "n": n, "winner": {"model": winner["model"], "weights": winner["weights"]},
    }
    return {
        "file": Path(path).name, "path": str(path),
        "auto_method": "density", "method": "density",
        "det_count": None, "density_count": winner["count"],
        "packedness": 0, "ratio": None,
        "heat_vmax": s.get("heat_vmax") or None,
        "preds": None, "dmap": winner["dmap"], "device": pick_device(s["use_gpu"]),
        "density_model": winner["model"], "density_weights": winner["weights"],
        "density_sweep": summary,
    }


def sweep_density(path, settings):
    """Run every valid density combo and take the median consensus (blocking)."""
    full_res = settings.get("full_res", True)
    combos = [density_combo(path, m, w, full_res)
              for m, wl in DENSITY_MATRIX.items() for w in wl]
    return density_consensus(path, combos, settings)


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
                                   vmax=record.get("heat_vmax"),
                                   gamma=record.get("heat_gamma") or 0.6)
    else:
        dens_img = base.copy()
    return det_img, dens_img


def render(record):
    """Produce the overlay image for the record's CURRENT method."""
    if record["method"] == "density":
        return density_overlay(record["path"], record["dmap"],
                               vmax=record.get("heat_vmax"),
                               gamma=record.get("heat_gamma") or 0.6)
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
