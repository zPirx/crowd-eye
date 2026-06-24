import pathlib

p = pathlib.Path("engine.py")
s = p.read_text()

# Add a models dir + resolver near the top constants.
anchor = "SUPPORTED = {"
inject = '''YOLO_DIR = Path(__file__).parent / "models" / "yolo"
YOLO_DIR.mkdir(parents=True, exist_ok=True)

# Make Ultralytics download weights into models/yolo instead of CWD.
import os as _os
_os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(__file__).parent / "models"))


def resolve_yolo(name):
    """Return a path inside models/yolo for the given weight name."""
    if _os.path.isabs(name):
        return name
    return str(YOLO_DIR / name)


'''
if "YOLO_DIR" not in s:
    s = s.replace(anchor, inject + anchor, 1)

# Route the detector loader through resolve_yolo + a working-dir switch so
# any auto-download also lands in models/yolo.
old = '''def get_detector(model_path, conf, imgsz, device):
    key = (model_path, conf, imgsz, device)
    if _DET_MODEL["key"] != key:
        _DET_MODEL["model"] = AutoDetectionModel.from_pretrained(
            model_type="ultralytics", model_path=model_path,
            confidence_threshold=conf, device=device, image_size=imgsz,
        )
        _DET_MODEL["key"] = key
    return _DET_MODEL["model"]'''

new = '''def get_detector(model_path, conf, imgsz, device):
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
    return _DET_MODEL["model"]'''

if old not in s:
    raise SystemExit("ERROR: get_detector not found as expected")
s = s.replace(old, new, 1)

p.write_text(s)
print("OK: patched engine.py")
