#!/usr/bin/env python3
"""FastAPI backend with disk persistence. State survives refresh AND restart."""

import csv
import json
import re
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
UI_STATE_FILE = Path(__file__).resolve().parent / "ui_state.json"
BASE_DIR = Path(__file__).resolve().parent  # portable: project root = this file's dir

# Stable storage (NOT /tmp) so data survives reboot.
DATA = BASE_DIR / ".crowddata"
UPLOADS, OVERLAYS, THUMBS = DATA / "uploads", DATA / "overlays", DATA / "thumbs"
DMAPS = DATA / "dmaps"
for d in (UPLOADS, OVERLAYS, THUMBS):
    d.mkdir(parents=True, exist_ok=True)
MANIFEST = DATA / "manifest.json"

# --- C1a: path accessors (the seam for per-session storage in C1b) ---
# For now these return the SAME flat .crowddata paths as the constants above,
# so behavior is byte-identical. C1b will make them return session-relative
# dirs. Call sites migrate from the constants to these functions in C1a-2.
def data_dir():
    return DATA

def uploads_dir():
    return UPLOADS

def overlays_dir():
    return OVERLAYS

def thumbs_dir():
    return THUMBS

def dmaps_dir():
    d = DMAPS
    d.mkdir(parents=True, exist_ok=True)
    return d

def manifest_path():
    return MANIFEST
# --- end C1a accessors ---

DEFAULTS = {
    "model": "yolo11x.pt", "conf": 0.1, "imgsz": 1280,
    "slice": 768, "overlap": 0.2, "mode": "auto", "density_model": "DM-Count", "density_weights": "QNRF",
    "full_res": True, "threshold": 0.35, "use_gpu": True,
    "ratio": 5.0, "heat_vmax": 0.3, "auto_analyze_on_upscale": True,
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
            "current": it["current"], "tags": it.get("tags", []),
            "orig_path": it.get("orig_path"), "upscaled": it.get("upscaled"),
            "working_source": it.get("working_source"),
            "analyses": [{"version": a["version"], "settings": a["settings"],
                          "record": _slim(a["record"]), "source": a.get("source")} for a in it["analyses"]],
        }
    try:
        manifest_path().write_text(json.dumps(data, indent=2, default=str))
    except Exception as e:
        print("manifest save failed:", e)


def load_manifest():
    if not manifest_path().exists():
        return
    try:
        data = json.loads(manifest_path().read_text())
    except Exception:
        return
    STATE["output_dir"] = data.get("output_dir") or DEFAULTS["output_dir"]
    for iid, it in data.get("items", {}).items():
        if not Path(it["path"]).exists():
            continue
        STATE["items"][iid] = it
        for _t in it.get("tags", []):
            if "id" not in _t:
                _t["id"] = _tok()


def _save_overlay(img, iid, version, suffix):
    # Display overlays are JPEG: ~10x smaller than PNG -> fast version switching.
    img.save(overlays_dir() / f"{iid}_{version}_{suffix}.jpg", quality=85)


def _save_dens_candidate(path, dmap, vmax, dest):
    engine.density_overlay(path, dmap, vmax=vmax).save(dest, quality=85)


def _overlay_url(iid, version, suffix):
    # Prefer the new JPEG; fall back to any pre-existing PNG so old versions still load.
    jpg = overlays_dir() / f"{iid}_{version}_{suffix}.jpg"
    ext = "jpg" if jpg.exists() else "png"
    return f"/files/overlays/{iid}_{version}_{suffix}.{ext}"


def render_analysis(iid, idx):
    a = STATE["items"][iid]["analyses"][idx]
    rec = a["record"]
    if rec.get("method") == "error":
        return
    det_img, dens_img = engine.render_both(rec)
    _save_overlay(det_img, iid, a["version"], "det")
    _save_overlay(dens_img, iid, a["version"], "dens")
    od = STATE.get("output_dir")
    if od:
        try:
            outp = Path(od); outp.mkdir(parents=True, exist_ok=True)
            cur = det_img if rec["method"] == "detection" else dens_img
            cur.save(outp / STATE["items"][iid]["name"])
        except Exception as e:
            print(f"[output] save failed: {e}")


def render_preview(iid):
    """Render the uncommitted preview to stable preview overlay files."""
    pv = STATE["items"][iid].get("preview")
    if not pv or pv["record"].get("method") == "error":
        return
    det_img, dens_img = engine.render_both(pv["record"])
    _save_overlay(det_img, iid, "preview", "det")
    _save_overlay(dens_img, iid, "preview", "dens")


def _set_preview(iid, rec, s):
    """Set the preview from a full record (with preds/dmap) and render its overlays."""
    STATE["items"][iid]["preview"] = {"record": rec, "settings": s, "token": _tok()}
    render_preview(iid)


def _ensure_preview_original(iid, suffix):
    """Make the 'other' preview overlay show the original (uncomputed method)."""
    p = overlays_dir() / f"{iid}_preview_{suffix}.jpg"
    if not p.exists():
        try:
            Image.open(STATE["items"][iid]["path"]).convert("RGB").save(p, quality=85)
        except Exception:
            pass


def _slim_settings(s):
    return {k: s[k] for k in ("conf", "imgsz", "slice", "heat_vmax") if k in s}


def _tok():
    return uuid.uuid4().hex[:8]


def _result_fields(iid, rec, version, token=None):
    suffix = "det" if rec["method"] == "detection" else "dens"
    q = f"?t={token}" if token else ""   # cache-bust the reused preview filenames
    return {
        "method": rec["method"], "auto_method": rec.get("auto_method"),
        "det_count": rec.get("det_count"), "density_count": rec.get("density_count"),
        "count": engine.count_for(rec), "packedness": rec.get("packedness"),
        "ratio": rec.get("ratio"),
        "conf_used": rec.get("conf_used"),
        "sweep": rec.get("sweep"),
        "density_sweep": rec.get("density_sweep"),
        "overlay_det": _overlay_url(iid, version, "det") + q,
        "overlay_dens": _overlay_url(iid, version, "dens") + q,
        "overlay": _overlay_url(iid, version, suffix) + q,
        "heat_vmax": rec.get("heat_vmax"), "heat_gamma": rec.get("heat_gamma"),
    }


def _manual_fields(it):
    tags = it.get("tags", [])
    add = sum(1 for t in tags if t.get("kind") == "add")
    sub = sum(1 for t in tags if t.get("kind") == "sub")
    return {"tags": tags, "manual_add": add, "manual_sub": sub,
            "manual_delta": add - sub}


def _path_mtime(path):
    try:
        return int(Path(path).stat().st_mtime)
    except Exception:
        return 0


def _img_dims(path):
    try:
        with Image.open(path) as im:
            return list(im.size)
    except Exception:
        return None


def public(iid):
    it = STATE["items"][iid]
    pv = it.get("preview")
    base = {"id": iid, "name": it["name"],
            "thumb": f"/files/thumbs/{iid}.jpg",
            "original": f"/api/original/{iid}",
            "total": len(it["analyses"]), "current": it["current"] + 1,
            "analyzed": len(it["analyses"]) > 0,
            "has_preview": pv is not None, "is_preview": pv is not None,
            "upscaled": it.get("upscaled"),
            "image": f"/api/original/{iid}?v={_path_mtime(it['path'])}",
            "has_original": bool(it.get("orig_path")),
            "dims": _img_dims(it["path"])}
    # Show the uncommitted preview if there is one, else the current committed version.
    token = None
    if pv:
        rec, version, sett = pv["record"], "preview", pv["settings"]
        token = pv.get("token")
    elif it["analyses"]:
        a = it["analyses"][it["current"]]
        rec, version, sett = a["record"], a["version"], a["settings"]
        base["source"] = a.get("source") or {"kind": "original"}
        ssrc = base["source"]
        if ssrc.get("dims"):
            base["dims"] = ssrc["dims"]
        elif ssrc.get("kind") == "upscaled" and ssrc.get("factor"):
            ow, oh = _img_dims(it.get("orig_path") or it["path"])
            f = ssrc["factor"]
            base["dims"] = [round(ow * f), round(oh * f)]
    else:
        base["settings"] = _slim_settings(DEFAULTS)
        base["has_result"] = False
        mf = _manual_fields(it); base.update(mf)
        base["total_count"] = mf["manual_delta"]
        return base
    base["settings"] = _slim_settings(sett)
    if rec.get("method") == "error":
        base["method"] = "error"; base["error"] = rec.get("error")
        base["has_result"] = False
        return base
    base["has_result"] = True
    base["has_candidates"] = it.get("candidates") is not None
    mf = _manual_fields(it); base.update(mf)
    base["total_count"] = (engine.count_for(rec) or 0) + mf["manual_delta"]
    base.update(_result_fields(iid, rec, version, token))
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


@app.get("/api/ui_state")
def get_ui_state():
    if UI_STATE_FILE.exists():
        try:
            return json.loads(UI_STATE_FILE.read_text())
        except Exception:
            pass
    return {}


@app.post("/api/ui_state")
async def post_ui_state(ui: str = Form(...)):
    UI_STATE_FILE.write_text(json.dumps(json.loads(ui), indent=2))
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


@app.post("/api/tag")
async def tag(id: str = Form(...), x: float = Form(...), y: float = Form(...),
              kind: str = Form("add")):
    """Add a manual marker at normalized image coords (x,y in 0..1).
    kind='add' = a person the model missed; 'sub' = a false positive to subtract."""
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    if kind not in ("add", "sub"):
        return JSONResponse({"error": "bad kind"}, status_code=400)
    x = max(0.0, min(1.0, x)); y = max(0.0, min(1.0, y))
    it.setdefault("tags", []).append({"id": _tok(), "x": x, "y": y, "kind": kind})
    save_manifest()
    return public(id)


@app.post("/api/untag")
async def untag(id: str = Form(...), index: int = Form(...)):
    """Remove the manual marker at the given index."""
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    tags = it.get("tags", [])
    if 0 <= index < len(tags):
        tags.pop(index)
        save_manifest()
    return public(id)


@app.post("/api/clear_tags")
async def clear_tags(id: str = Form(...)):
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    it["tags"] = []
    save_manifest()
    return public(id)


def _regen_thumb(iid, path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((240, 240))
    im.save(thumbs_dir() / f"{iid}.jpg", quality=80)


@app.post("/api/upscale")
async def upscale_image(id: str = Form(...), factor: float = Form(1.5),
                        method: str = Form("lanczos"), tile: int = Form(512)):
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    orig = it.get("orig_path") or it["path"]
    src = Path(orig)
    # upscaled files go into .crowddata/upscaled/, NEVER the source folder.
    up_dir = data_dir() / "upscaled"
    up_dir.mkdir(parents=True, exist_ok=True)
    # derive name from the TRUE original stem (strip any _up), keyed by id -> no stacking.
    stem = src.stem
    while stem.endswith("_up"):
        stem = stem[:-3]
    dst = up_dir / f"{id}_{stem}_x{factor}{src.suffix}"
    try:
        info = engine.upscale(src, dst, factor=factor, method=method, tile=tile)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    it["orig_path"] = orig
    it["path"] = str(dst)
    it["upscaled"] = {"factor": factor, "method": method, "dims": info["new"]}
    it["working_source"] = {"kind": "upscaled", "factor": factor, "method": method, "dims": info["new"]}
    _regen_thumb(id, orig)
    save_manifest()
    # Re-upscale of an already-analyzed image auto-analyzes into a NEW version
    # (toggle-gated). Un-analyzed upscale just sets the working source.
    if get_settings().get("auto_analyze_on_upscale", True):
        prev = it["analyses"][it["current"]]["settings"] if it["analyses"] else {}
        s = {**get_settings(), **prev}
        # density is per-area: upscaling by f spreads mass over f^2 pixels ->
        # scale vmax by 1/f^2 so the heatmap stays visually consistent.
        base_vmax = s.get("heat_vmax") or 0.3
        s["heat_vmax"] = round(base_vmax / (factor * factor), 5)
        try:
            rec = engine.analyze(it["path"], s)
        except Exception as e:
            rec = {"file": it["name"], "method": "error", "error": str(e)}
        _commit_record(it, id, rec, s)
        save_manifest()
    return public(id)


@app.post("/api/revert_upscale")
async def revert_upscale(id: str = Form(...)):
    """Revert the DISPLAYED version to its true original image.
    If that version had a real result AND auto_analyze_on_upscale is on,
    re-analyze on the original pixels (count matches the shown image).
    Other versions are untouched (archive intact)."""
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    idx = it["current"]
    if not (0 <= idx < len(it["analyses"])):
        return JSONResponse({"error": "no version selected"}, status_code=400)
    a = it["analyses"][idx]
    if (a.get("source") or {}).get("kind") != "upscaled":
        return JSONResponse({"error": "version not upscaled"}, status_code=400)

    # true original image bytes
    orig = it.get("orig_path")
    orig = orig if (orig and Path(orig).exists()) else it["path"]
    it["path"] = orig
    it["working_source"] = {"kind": "original"}
    a["source"] = {"kind": "original", "dims": _img_dims(orig)}

    had_result = a["record"].get("method") not in (None, "error")
    if had_result and get_settings().get("auto_analyze_on_upscale", True):
        s = {**DEFAULTS, **(a.get("settings") or {})}
        try:
            rec = engine.analyze(orig, s)
        except Exception as e:
            rec = {"file": it["name"], "method": "error", "error": str(e)}
        if rec.get("method") != "error":
            if rec.get("dmap") is not None:
                try:
                    import numpy as _np
                    _np.save(dmaps_dir() / f"{id}_{a['version']}.npy",
                             _np.asarray(rec["dmap"], dtype="float32"))
                except Exception as _e:
                    print(f"[dmap] persist failed: {_e}")
            a["record"] = {k: v for k, v in rec.items()
                           if k not in ("preds", "dmap", "_cache")}
            render_analysis(id, idx)
    else:
        # No re-analyze: show the plain original as this version's overlays,
        # so the reverted image is the original (not the stale upscaled result).
        from PIL import Image as _Im
        base = _Im.open(orig).convert("RGB")
        _save_overlay(base, id, a["version"], "det")
        _save_overlay(base, id, a["version"], "dens")
    _regen_thumb(id, orig)
    save_manifest()
    return public(id)


@app.post("/api/discard_original")
async def discard_original(id: str = Form(...)):
    it = STATE["items"].get(id)
    if not it or not it.get("upscaled"):
        return JSONResponse({"error": "not upscaled"}, status_code=400)
    op = it.get("orig_path")
    if op and op != it["path"] and Path(op).exists():
        Path(op).unlink()
    it.pop("orig_path", None)
    save_manifest()
    return public(id)


@app.post("/api/stage")
async def stage(folder: str = Form(""), files: list[UploadFile] = File(default=[])):
    paths = []
    for uf in files:
        dest = uploads_dir() / uf.filename
        with dest.open("wb") as fh:
            shutil.copyfileobj(uf.file, fh)
        paths.append(dest)
    if folder.strip():
        paths += engine.collect(folder.strip())

    added = []
    for p in paths:
        if any((it.get("orig_path") or it["path"]) == str(p) for it in STATE["items"].values()):
            continue
        iid = uuid.uuid4().hex[:8]
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((240, 240))
            im.save(thumbs_dir() / f"{iid}.jpg", quality=80)
        except Exception:
            continue
        STATE["items"][iid] = {"id": iid, "path": str(p), "name": p.name,
                               "analyses": [], "current": -1, "tags": [],
                               "preview": None, "candidates": None}
        added.append(public(iid))
    save_manifest()
    return {"items": added}


@app.post("/api/optimize")
async def optimize(id: str = Form(...), settings: str = Form(...)):
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    s = {**DEFAULTS, **json.loads(settings)}
    try:
        rec = engine.sweep_optimize(it["path"], s)
    except Exception as e:
        it["preview"] = {"record": {"file": it["name"], "method": "error",
                                    "error": str(e)}, "settings": s, "token": _tok()}
        it["candidates"] = None
        save_manifest()
        return public(id)
    cache = rec.pop("_cache", {})
    # Pre-render a detection overlay for EVERY swept confidence so clicking a
    # bar later is an instant file-copy, not a re-run.
    items = []
    curve = rec.get("sweep", {}).get("curve", [])
    for i, pt in enumerate(curve):
        preds = cache.get(pt["conf"])
        try:
            img = (engine.detection_overlay(it["path"], preds) if preds is not None
                   else Image.open(it["path"]).convert("RGB"))
            img.save(overlays_dir() / f"{id}_candc_{i}.jpg", quality=85)
        except Exception as e:
            print("[cand] render failed:", e)
        items.append({"conf": pt["conf"], "count": pt["count"],
                      "method": "detection", "file": f"{id}_candc_{i}.jpg"})
    it["candidates"] = {"kind": "conf", "settings": s, "items": items}
    win = rec.get("conf_used")
    s2 = {**s, "conf": win, "mode": "detection"} if win is not None else s
    _set_preview(id, rec, s2)            # default preview = winner; explore via the bars
    save_manifest()
    return public(id)


@app.post("/api/optimize_density")
async def optimize_density(id: str = Form(...), settings: str = Form(...)):
    """Stream per-combo progress (newline JSON), then persist the consensus and
    emit the final public() payload on a {"phase":"complete"} line."""
    from fastapi.responses import StreamingResponse
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    s = {**DEFAULTS, **json.loads(settings)}
    targets = [(m, w) for m, wl in engine.DENSITY_MATRIX.items() for w in wl]
    total = len(targets)

    vmax = s.get("heat_vmax") or None

    async def gen():
        combos, items = [], []
        for i, (m, w) in enumerate(targets):
            yield json.dumps({"phase": "run", "done": i, "total": total,
                              "current": f"{m}/{w}", "status": "running"}) + "\n"
            res = await asyncio.to_thread(engine.density_combo, it["path"], m, w,
                                          s.get("full_res", True))
            combos.append(res)
            # Pre-render this combo's overlay so it can be viewed/selected instantly.
            overlay_url = None
            if res.get("count") is not None and res.get("dmap") is not None:
                dest = overlays_dir() / f"{id}_candd_{i}.jpg"
                try:
                    await asyncio.to_thread(_save_dens_candidate, it["path"],
                                            res["dmap"], vmax, dest)
                    overlay_url = "/files/overlays/" + dest.name + "?t=" + _tok()
                except Exception as e:
                    print("[cand] dens render failed:", e)
            items.append({"model": m, "weights": w, "count": res.get("count"),
                          "method": "density",
                          "file": f"{id}_candd_{i}.jpg" if overlay_url else None})
            yield json.dumps({"phase": "run", "done": i + 1, "total": total,
                              "model": m, "weights": w, "count": res.get("count"),
                              "error": res.get("error"), "overlay": overlay_url, "idx": i,
                              "status": "done" if res.get("count") is not None else "failed"}) + "\n"
        it["candidates"] = {"kind": "dens", "settings": s, "items": items}
        try:
            rec = engine.density_consensus(it["path"], combos, s)
            win = rec["density_sweep"]["winner"]
            s2 = {**s, "density_model": win["model"],
                  "density_weights": win["weights"], "mode": "density"}
            _set_preview(id, rec, s2)     # default preview = consensus winner
        except Exception as e:
            it["preview"] = {"record": {"file": it["name"], "method": "error",
                                        "error": str(e)}, "settings": s, "token": _tok()}
        save_manifest()
        yield json.dumps({"phase": "complete", "done": total, "total": total,
                          "result": public(id)}) + "\n"

    return StreamingResponse(gen(), media_type="text/plain")


def _commit_record(it, iid, rec, s):
    """Append a record to history as a new version and render its overlays.
    An error record is NOT committed to history - it surfaces as a transient
    preview only, so a retry replaces it instead of stacking error versions."""
    if rec.get("method") == "error":
        it["preview"] = {"record": rec, "settings": s, "token": _tok()}
        return
    version = len(it["analyses"])
    src = dict(it.get("working_source") or {"kind": "original"})
    src.setdefault("dims", _img_dims(it["path"]))
    if rec.get("dmap") is not None:
        try:
            import numpy as _np
            _np.save(dmaps_dir() / f"{iid}_{version}.npy", _np.asarray(rec["dmap"], dtype="float32"))
        except Exception as _e:
            print(f"[dmap] persist failed: {_e}")
    it["analyses"].append({"version": version, "record": rec, "settings": s, "source": src})
    it["current"] = len(it["analyses"]) - 1
    it["preview"] = None
    it["candidates"] = None
    render_analysis(iid, it["current"])


@app.post("/api/analyze_one")
async def analyze_one(id: str = Form(...), settings: str = Form(...),
                      commit: str = Form("false")):
    """commit=true -> straight into history (batch). commit=false -> preview only."""
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    s = {**DEFAULTS, **json.loads(settings)}
    try:
        rec = engine.analyze(it["path"], s)
    except Exception as e:
        rec = {"file": it["name"], "method": "error", "error": str(e)}
    if commit.lower() == "true":
        _commit_record(it, id, rec, s)
    else:
        it["candidates"] = None
        _set_preview(id, rec, s)
    save_manifest()
    return public(id)


@app.post("/api/commit_preview")
async def commit_preview(id: str = Form(...)):
    """Add the current preview to history by COPYING its overlay files to a new
    version (no re-render), and save the shown method to the output folder."""
    it = STATE["items"].get(id)
    if not it or not it.get("preview"):
        return JSONResponse({"error": "no preview"}, status_code=400)
    rec = it["preview"]["record"]
    if rec.get("method") == "error":
        return JSONResponse({"error": "preview is an error"}, status_code=400)
    version = len(it["analyses"])
    for suffix in ("det", "dens"):
        src = overlays_dir() / f"{id}_preview_{suffix}.jpg"
        if src.exists():
            shutil.copyfile(src, overlays_dir() / f"{id}_{version}_{suffix}.jpg")
    if rec.get("dmap") is not None:
        try:
            import numpy as _np
            _np.save(dmaps_dir() / f"{id}_{version}.npy", _np.asarray(rec["dmap"], dtype="float32"))
        except Exception as _e:
            print(f"[dmap] persist failed: {_e}")
    slim = {k: v for k, v in rec.items() if k not in ("preds", "dmap", "_cache")}
    src = dict(it.get("working_source") or {"kind": "original"})
    src.setdefault("dims", _img_dims(it["path"]))
    it["analyses"].append({"version": version, "record": slim,
                           "settings": it["preview"]["settings"], "source": src})
    it["current"] = len(it["analyses"]) - 1
    it["preview"] = None; it["candidates"] = None
    od = STATE.get("output_dir")
    if od:
        try:
            suffix = "det" if slim["method"] == "detection" else "dens"
            srcv = overlays_dir() / f"{id}_{version}_{suffix}.jpg"
            outp = Path(od); outp.mkdir(parents=True, exist_ok=True)
            if srcv.exists():
                shutil.copyfile(srcv, outp / it["name"])
        except Exception as e:
            print(f"[output] save failed: {e}")
    save_manifest()
    return public(id)


@app.post("/api/select_candidate")
async def select_candidate(id: str = Form(...), index: int = Form(...)):
    """Instantly switch the preview to a pre-rendered sweep candidate (file copy,
    no inference). index is the position in the sweep curve / combo list."""
    it = STATE["items"].get(id)
    cand = it.get("candidates") if it else None
    if not cand or not (0 <= index < len(cand["items"])):
        return JSONResponse({"error": "no candidate"}, status_code=400)
    item = cand["items"][index]; s = dict(cand["settings"])
    src = overlays_dir() / item["file"] if item.get("file") else None
    if cand["kind"] == "conf":
        if src and src.exists():
            shutil.copyfile(src, overlays_dir() / f"{id}_preview_det.jpg")
        _ensure_preview_original(id, "dens")
        rec = {"file": it["name"], "path": it["path"],
               "method": "detection", "auto_method": "detection",
               "det_count": item["count"], "density_count": None,
               "packedness": 0, "ratio": None}
        s = {**s, "conf": item["conf"], "mode": "detection"}
    else:
        if src and src.exists():
            shutil.copyfile(src, overlays_dir() / f"{id}_preview_dens.jpg")
        _ensure_preview_original(id, "det")
        rec = {"file": it["name"], "path": it["path"],
               "method": "density", "auto_method": "density",
               "det_count": None, "density_count": item["count"],
               "packedness": 0, "ratio": None,
               "density_model": item["model"], "density_weights": item["weights"]}
        s = {**s, "density_model": item["model"],
             "density_weights": item["weights"], "mode": "density"}
    it["preview"] = {"record": rec, "settings": s, "token": _tok()}
    save_manifest()
    return public(id)


@app.post("/api/discard_preview")
async def discard_preview(id: str = Form(...)):
    it = STATE["items"].get(id)
    if it:
        it["preview"] = None; it["candidates"] = None
        save_manifest()
    return public(id)


@app.post("/api/delete_version")
async def delete_version(id: str = Form(...), index: int = Form(...)):
    it = STATE["items"].get(id)
    if not it or not (0 <= index < len(it["analyses"])):
        return JSONResponse({"error": "bad index"}, status_code=400)
    if len(it["analyses"]) <= 1:
        return JSONResponse({"error": "cannot delete the last version"}, status_code=400)
    gone = it["analyses"].pop(index)
    v = gone["version"]
    for suffix in ("det", "dens"):
        f = overlays_dir() / f"{id}_{v}_{suffix}.jpg"
        if f.exists():
            f.unlink()
    npy = dmaps_dir() / f"{id}_{v}.npy"
    if npy.exists():
        npy.unlink()
    it["current"] = min(it["current"], len(it["analyses"]) - 1)
    it["preview"] = None
    it["candidates"] = None
    save_manifest()
    return public(id)


@app.post("/api/select_version")
async def select_version(id: str = Form(...), index: int = Form(...)):
    it = STATE["items"].get(id)
    if it and 0 <= index < len(it["analyses"]):
        it["current"] = index
        it["preview"] = None; it["candidates"] = None   # selecting a saved version drops preview
        save_manifest()
    return public(id)


@app.post("/api/rerender_heat")
async def rerender_heat(id: str = Form(...), version: int = Form(...),
                        heat_vmax: float = Form(None), heat_gamma: float = Form(None)):
    """Re-render ONE version's density overlay with new display params (vmax/gamma).
    Display-only: the count is the dmap sum, computed at analyze time - UNCHANGED here.
    Loads the cached dmap (in-STATE) or the persisted .npy; if neither exists (legacy
    item analyzed before .npy persistence) returns needs_reanalyze so the UI can offer
    a one-time re-run."""
    import numpy as np
    it = STATE["items"].get(id)
    if not it:
        return JSONResponse({"error": "unknown id"}, status_code=404)
    # find the dmap: prefer a live record, else the persisted .npy
    dmap = None
    for a in it.get("analyses", []):
        if a["version"] == version:
            dmap = a["record"].get("dmap")
            break
    if dmap is None:
        npy = dmaps_dir() / f"{id}_{version}.npy"
        if npy.exists():
            dmap = np.load(npy)
    if dmap is None:
        return {"needs_reanalyze": True}
    path = it["path"]
    vmax = heat_vmax if heat_vmax else None
    gamma = heat_gamma if heat_gamma else 0.6
    img = engine.density_overlay(path, dmap, vmax=vmax, gamma=gamma)
    img.save(overlays_dir() / f"{id}_{version}_dens.jpg", quality=85)
    # remember the chosen display params on the version record
    for a in it.get("analyses", []):
        if a["version"] == version:
            a["record"]["heat_vmax"] = vmax
            a["record"]["heat_gamma"] = gamma
    save_manifest()
    tok = _tok()
    return {"ok": True, "overlay_dens": f"/files/overlays/{id}_{version}_dens.jpg?t={tok}"}


@app.post("/api/override")
async def override(id: str = Form(...), method: str = Form(...)):
    it = STATE["items"].get(id)
    if it:
        # Apply to whatever is currently shown: the preview if any, else the version.
        rec = None
        if it.get("preview"):
            rec = it["preview"]["record"]
        elif it["analyses"]:
            rec = it["analyses"][it["current"]]["record"]
        if rec is not None and rec.get("method") != "error":
            rec["method"] = method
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
        it["preview"] = None; it["candidates"] = None
        save_manifest()
        return public(id)
    return JSONResponse({"error": "unknown id"}, status_code=404)


@app.post("/api/clear_all_analyses")
async def clear_all_analyses():
    """Drop analyses for every image but keep them all staged."""
    for it in STATE["items"].values():
        it["analyses"] = []
        it["current"] = -1
        it["preview"] = None; it["candidates"] = None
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
        out = data_dir() / "crowd_results.json"
        out.write_text(json.dumps(rows, indent=2))
        return FileResponse(out, filename="crowd_results.json")
    out = data_dir() / "crowd_results.csv"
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
    tiny = data_dir() / "_tiny.png"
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
