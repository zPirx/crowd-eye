import pathlib
p = pathlib.Path("api.py")
s = p.read_text()

old = '''@app.get("/api/folders")
def folders():
    if not BASE_DIR.is_dir():
        return {"folders": []}
    out = [str(BASE_DIR)]
    for p in sorted(BASE_DIR.rglob("*")):
        if p.is_dir() and not p.name.startswith("."):
            out.append(str(p))
    return {"folders": out[:200]}'''

new = '''SKIP_DIRS = {"venv", "node_modules", "__pycache__", "runs",
             "_archive", "models", ".git", "dist", "build"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def _has_images(d):
    try:
        for f in d.iterdir():
            if f.is_file() and f.suffix.lower() in IMG_EXT:
                return True
    except Exception:
        pass
    return False


@app.get("/api/folders")
def folders():
    if not BASE_DIR.is_dir():
        return {"folders": []}
    out = []
    if _has_images(BASE_DIR):
        out.append(str(BASE_DIR))
    for p in sorted(BASE_DIR.rglob("*")):
        if not p.is_dir():
            continue
        if p.name.startswith(".") or any(part in SKIP_DIRS for part in p.parts):
            continue
        if _has_images(p):
            out.append(str(p))
    return {"folders": out[:200]}'''

if old not in s:
    raise SystemExit("ERROR: folders() not found as expected")
s = s.replace(old, new, 1)
p.write_text(s)
print("OK: patched api.py")
