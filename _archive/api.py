#!/usr/bin/env python3
"""FastAPI backend: per-image analysis history + versions + per-image settings."""

import csv
import json
import shutil
import tempfile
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

SETTINGS_FILE = Path.home() / ".crowdcounter_settings.json"
BASE_DIR = Path.home() / "Progs" / "top-counter"
WORK = Path(tempfile.gettempdir()) / "crowdcounter"
UPLOADS, OVERLAYS, THUMBS = WORK / "uploads", WORK / "overlays", WORK / "thumbs"
for d in (UPLOADS, OVERLAYS, THUMBS):
    d.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    "model": "yolo11x.pt", "conf": 0.1, "imgsz": 1280,
    "slice": 768, "overlap": 0.2, "density_weights": "QNRF",
    "full_res": True, "threshold": 0.35, "use_gpu": True,
    "ratio": 5.0, "heat_vmax": 0.3,
}
SKIP_DIRS = {"venv", "node_modules", "__pycache__", "runs", "_archive",
             "models", ".git", "dist", "build", "frontend", "src",
             "assets", "public", ".svelte-kit"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}

# items[id] = {id, path, name, analyses: [ {version, record, settings} ], current}
STATE = {"items": {}}
app.mount("/files", StaticFiles(directory=str(WORK)), name="files")


def _has_images(d):
    try:
        return any(f.is_file() and f.suffix.lower() in IMG_EXT for f in d.iterdir())
    except Exception:
        return False


def render_analysis(iid, idx):
    a = STATE["items"][iid]["analyses"][idx]
    rec = a["record"]
    if rec.get("method") == "error":
        return
    engine.render(rec).save(OVERLAYS / f"{iid}_{a['version']}.png")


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
    base.update({
        "method": rec["method"], "auto_method": rec.get("auto_method"),
        "det_count": rec.get("det_count"), "density_count": rec.get("density_count"),
        "count": engine.count_for(rec), "packedness": rec.get("packedness"),
        "ratio": rec.get("ratio"),
        "overlay": f"/files/overlays/{iid}_{a['version']}.png",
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
    return public(id)


@app.post("/api/select_version")
async def select_version(id: str = Form(...), index: int = Form(...)):
    it = STATE["items"].get(id)
    if it and 0 <= index < len(it["analyses"]):
        it["current"] = index
    return public(id)


@app.post("/api/override")
async def override(id: str = Form(...), method: str = Form(...)):
    it = STATE["items"].get(id)
    if it and it["analyses"]:
        a = it["analyses"][it["current"]]
        if a["record"].get("method") != "error":
            a["record"]["method"] = method
            render_analysis(id, it["current"])
    return public(id)


@app.post("/api/remove")
async def remove(id: str = Form(...)):
    STATE["items"].pop(id, None)
    return {"ok": True}


@app.post("/api/clear")
async def clear():
    STATE["items"].clear()
    return {"ok": True}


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
    tmp = Path(tempfile.gettempdir())
    if fmt == "json":
        out = tmp / "crowd_results.json"
        out.write_text(json.dumps(rows, indent=2))
        return FileResponse(out, filename="crowd_results.json")
    out = tmp / "crowd_results.csv"
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        w.writeheader(); w.writerows(rows)
    return FileResponse(out, filename="crowd_results.csv")


@app.get("/api/health")
def health():
    import torch
    return {"ok": True, "cuda": torch.cuda.is_available()}
