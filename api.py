#!/usr/bin/env python3
"""FastAPI backend with disk persistence. State survives refresh AND restart."""

import csv
import json
import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image

import engine

app = FastAPI(title="Crowd Counter API")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

SETTINGS_FILE = Path(__file__).resolve().parent / "settings.json"
BASE_DIR = Path(__file__).resolve().parent  # portable: project root = this file's dir

# Stable storage (NOT /tmp) so data survives reboot.
DATA = BASE_DIR / ".crowddata"
UPLOADS, OVERLAYS, THUMBS = DATA / "uploads", DATA / "overlays", DATA / "thumbs"
for d in (UPLOADS, OVERLAYS, THUMBS):
    d.mkdir(parents=True, exist_ok=True)
MANIFEST = DATA / "manifest.json"

DEFAULTS = {
    "model": "yolo11x.pt", "conf": 0.1, "imgsz": 1280,
    "slice": 768, "overlap": 0.2, "mode": "auto", "density_model": "DM-Count", "density_weights": "QNRF",
    "full_res": True, "threshold": 0.35, "use_gpu": True,
    "ratio": 5.0, "heat_vmax": 0.3,
    "output_dir": str(BASE_DIR / "output"), "auto_load": True,
}
SKIP_DIRS = {"venv", "node_modules", "__pycache__", "runs", "_archive",
             "models", ".git", "dist", "build", "frontend", "src",
             "assets", "public", ".svelte-kit", ".crowddata"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}

STATE = {"items": {}, "output_dir": DEFAULTS["output_dir"]}
app.mount("/files", StaticFiles(directory=str(DATA)), name="files")


def _has_images(d):
    try:
        return any(f.is_file() and f.suffix.lower() in IMG_EXT for f in d.iterdir())
    except Exception:
        return False


def _slim(rec):
    return {k: v for k, v in rec.items() if k not in ("preds", "dmap")}


def save_manifest():
    data = {"output_dir": STATE.get("output_dir", ""), "items": {}}
    for iid, it in STATE["items"].items():
        data["items"][iid] = {
            "id": it["id"], "path": it["path"], "name": it["name"],
            "current": it["current"],
            "analyses": [{"version": a["version"], "settings": a["settings"],
                          "record": _slim(a["record"])} for a in it["analyses"]],
        }
    try:
        MANIFEST.write_text(json.dumps(data, indent=2, default=str))
    except Exception as e:
        print("manifest save failed:", e)


def load_manifest():
    if not MANIFEST.exists():
        return
    try:
        data = json.loads(MANIFEST.read_text())
    except Exception:
        return
    STATE["output_dir"] = data.get("output_dir") or DEFAULTS["output_dir"]
    for iid, it in data.get("items", {}).items():
        if not Path(it["path"]).exists():
            continue
        STATE["items"][iid] = it


def render_analysis(iid, idx):
    a = STATE["items"][iid]["analyses"][idx]
    rec = a["record"]
    if rec.get("method") == "error":
        return
    det_img, dens_img = engine.render_both(rec)
    det_img.save(OVERLAYS / f"{iid}_{a['version']}_det.png")
    dens_img.save(OVERLAYS / f"{iid}_{a['version']}_dens.png")
    od = STATE.get("output_dir")
    if od:
        try:
            outp = Path(od); outp.mkdir(parents=True, exist_ok=True)
            cur = det_img if rec["method"] == "detection" else dens_img
            cur.save(outp / STATE["items"][iid]["name"])
        except Exception as e:
            print(f"[output] save failed: {e}")


def _slim_settings(s):
    return {k: s[k] for k in ("conf", "imgsz", "slice", "heat_vmax") if k in s}


def public(iid):
    it = STATE["items"][iid]
    base = {"id": iid, "name": it["name"],
            "thumb": f"/files/thumbs/{iid}.jpg",
            "original": f"/api/original/{iid}",
            "total": len(it["analyses"]), "current": it["current"] + 1,
            "analyzed": len(it["analyses"]) > 0}
    if not it["analyses"]:
        base["settings"] = _slim_settings(DEFAULTS)
        return base
    a = it["analyses"][it["current"]]
    rec = a["record"]
    base["settings"] = _slim_settings(a["settings"])
    if rec.get("method") == "error":
        base["method"] = "error"; base["error"] = rec.get("error")
        return base
    suffix = "det" if rec["method"] == "detection" else "dens"
    base.update({
        "method": rec["method"], "auto_method": rec.get("auto_method"),
        "det_count": rec.get("det_count"), "density_count": rec.get("density_count"),
        "count": engine.count_for(rec), "packedness": rec.get("packedness"),
        "ratio": rec.get("ratio"),
        "overlay_det": f"/files/overlays/{iid}_{a['version']}_det.png",
        "overlay_dens": f"/files/overlays/{iid}_{a['version']}_dens.png",
        "overlay": f"/files/overlays/{iid}_{a['version']}_{suffix}.png",
    })
    return base


@app.get("/api/settings")
def get_settings():
    if SETTINGS_FILE.exists():
        try:
            return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text())}
        except Exception:
            pass
    return DEFAULTS


@app.post("/api/settings")
async def post_settings(settings: str = Form(...)):
    SETTINGS_FILE.write_text(json.dumps(json.loads(settings), indent=2))
    return {"ok": True}


@app.get("/api/state")
def get_state():
    return {"items": [public(iid) for iid in STATE["items"]],
            "output_dir": STATE.get("output_dir", "")}


@app.get("/api/folders")
def folders():
    if not BASE_DIR.is_dir():
        return {"folders": []}
    out = [str(BASE_DIR)] if _has_images(BASE_DIR) else []
    for p in sorted(BASE_DIR.rglob("*")):
        if not p.is_dir() or p.name.startswith("."):
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if _has_images(p):
            out.append(str(p))
    return {"folders": out[:200]}


@app.get("/api/default_folder")
def default_folder():
    pics = BASE_DIR / "pictures"
    return {"folder": str(pics) if pics.is_dir() and _has_images(pics) else ""}


@app.get("/api/original/{iid}")
def original(iid: str):
    it = STATE["items"].get(iid)
    if not it:
        return JSONResponse({"error": "unknown"}, status_code=404)
    return FileResponse(it["path"])


@app.post("/api/stage")
async def stage(folder: str = Form(""), files: list[UploadFile] = File(default=[])):
    paths = []
    for uf in files:
        dest = UPLOADS / uf.filename
        with dest.open("wb") as fh:
            shutil.copyfileobj(uf.file, fh)
        paths.append(dest)
    if folder.strip():
        paths += engine.collect(folder.strip())

    added = []
    for p in paths:
        if any(it["path"] == str(p) for it in STATE["items"].values()):
            continue
        iid = uuid.uuid4().hex[:8]
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((240, 240))
            im.save(THUMBS / f"{iid}.jpg", quality=80)
        except Exception:
            continue
        STATE["items"][iid] = {"id": iid, "path": str(p), "name": p.name,
                               "analyses": [], "current": -1}
        added.append(public(iid))
    save_manifest()
    return {"items": added}


@app.post("/api/analyze_one")
async def analyze_one(id: str = Form(...), settings: str = Form(...)):
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    s = {**DEFAULTS, **json.loads(settings)}
    try:
        rec = engine.analyze(it["path"], s)
    except Exception as e:
        rec = {"file": it["name"], "method": "error", "error": str(e)}
    version = len(it["analyses"])
    it["analyses"].append({"version": version, "record": rec, "settings": s})
    it["current"] = len(it["analyses"]) - 1
    render_analysis(id, it["current"])
    save_manifest()
    return public(id)


@app.post("/api/select_version")
async def select_version(id: str = Form(...), index: int = Form(...)):
    it = STATE["items"].get(id)
    if it and 0 <= index < len(it["analyses"]):
        it["current"] = index
        save_manifest()
    return public(id)


@app.post("/api/override")
async def override(id: str = Form(...), method: str = Form(...)):
    it = STATE["items"].get(id)
    if it and it["analyses"]:
        a = it["analyses"][it["current"]]
        if a["record"].get("method") != "error":
            a["record"]["method"] = method
            save_manifest()
    return public(id)


@app.post("/api/remove")
async def remove(id: str = Form(...)):
    STATE["items"].pop(id, None)
    save_manifest()
    return {"ok": True}


@app.post("/api/clear")
async def clear():
    STATE["items"].clear()
    save_manifest()
    return {"ok": True}


@app.post("/api/clear_analysis")
async def clear_analysis(id: str = Form(...)):
    """Drop analyses for one image but keep it staged."""
    it = STATE["items"].get(id)
    if it:
        it["analyses"] = []
        it["current"] = -1
        save_manifest()
        return public(id)
    return JSONResponse({"error": "unknown id"}, status_code=404)


@app.post("/api/clear_all_analyses")
async def clear_all_analyses():
    """Drop analyses for every image but keep them all staged."""
    for it in STATE["items"].values():
        it["analyses"] = []
        it["current"] = -1
    save_manifest()
    return {"ok": True, "items": [public(iid) for iid in STATE["items"]]}


@app.post("/api/set_output")
async def set_output(path: str = Form("")):
    STATE["output_dir"] = path.strip()
    save_manifest()
    return {"ok": True, "output_dir": STATE.get("output_dir", "")}


@app.get("/api/export")
def export(fmt: str = "csv"):
    rows = []
    for it in STATE["items"].values():
        if not it["analyses"]:
            continue
        r = it["analyses"][it["current"]]["record"]
        rows.append({
            "file": it["name"], "version": it["current"] + 1,
            "method": r.get("method"),
            "count": engine.count_for(r) if r.get("method") != "error" else None,
            "det_count": r.get("det_count"), "density_count": r.get("density_count"),
            "packedness": r.get("packedness"), "auto_method": r.get("auto_method"),
        })
    if fmt == "json":
        out = DATA / "crowd_results.json"
        out.write_text(json.dumps(rows, indent=2))
        return FileResponse(out, filename="crowd_results.json")
    out = DATA / "crowd_results.csv"
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        w.writeheader(); w.writerows(rows)
    return FileResponse(out, filename="crowd_results.csv")


@app.get("/api/density_matrix")
def density_matrix():
    return engine.DENSITY_MATRIX


import asyncio

# Approx sizes (MB) for display only.
YOLO_SIZES = {"yolo11n.pt": 6, "yolo11s.pt": 19, "yolo11m.pt": 40,
              "yolo11l.pt": 51, "yolo11x.pt": 114}
DENSITY_SIZE = 86  # each .pth roughly


def _download_targets():
    """List of (kind, name, weights, size_mb, dest_path)."""
    targets = []
    # density: every valid model+weights combo
    for model, wl in engine.DENSITY_MATRIX.items():
        for w in wl:
            dest = engine.CACHE / f"{model}_{w}.pth"
            targets.append(("density", model, w, DENSITY_SIZE, dest))
    # detection: yolo variants
    for name, size in YOLO_SIZES.items():
        dest = engine.YOLO_DIR / name
        targets.append(("detection", name, None, size, dest))
    return targets


@app.get("/api/download_models")
async def download_models():
    """Stream progress as each model is fetched. SSE-style text stream."""
    from fastapi.responses import StreamingResponse

    targets = _download_targets()
    total = len(targets)

    async def gen():
        done = 0
        for kind, name, weights, size, dest in targets:
            label = f"{name}" + (f"/{weights}" if weights else "")
            already = dest.exists()
            payload = {"done": done, "total": total, "current": label,
                       "kind": kind, "size_mb": size, "path": str(dest),
                       "status": "cached" if already else "downloading"}
            yield json.dumps(payload) + "\n"
            if not already:
                try:
                    # trigger the library's own download by loading once
                    await asyncio.to_thread(_fetch_one, kind, name, weights)
                    st = "done"
                except Exception as e:
                    st = f"failed: {e}"
                done += 1
                yield json.dumps({"done": done, "total": total, "current": label,
                                  "kind": kind, "size_mb": size,
                                  "path": str(dest), "status": st}) + "\n"
            else:
                done += 1
        yield json.dumps({"done": total, "total": total, "current": "",
                          "status": "complete"}) + "\n"

    return StreamingResponse(gen(), media_type="text/plain")


def _ensure_tiny():
    tiny = DATA / "_tiny.png"
    if not tiny.exists():
        Image.new("RGB", (64, 64), (128, 128, 128)).save(tiny)
    return str(tiny)


def _fetch_one(kind, name, weights):
    """Trigger the library's own downloader via its public API only."""
    if kind == "density":
        # get_count runs weights_check -> downloads the .pth if missing.
        engine.LWCC.get_count(_ensure_tiny(), model_name=name,
                              model_weights=weights, resize_img=True)
    else:
        # YOLO() downloads the .pt if missing; chdir so it lands in models/yolo.
        from ultralytics import YOLO
        import os as _os
        cwd = _os.getcwd()
        try:
            _os.chdir(str(engine.YOLO_DIR))
            YOLO(name)
        finally:
            _os.chdir(cwd)


@app.get("/api/health")
def health():
    import torch
    return {"ok": True, "cuda": torch.cuda.is_available()}


# Rehydrate persisted state on startup.
load_manifest()
