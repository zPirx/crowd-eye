#!/usr/bin/env python3
"""Crowd counter web app (Gradio)."""

import json
import tempfile
from pathlib import Path

import gradio as gr
from PIL import Image

import engine

SETTINGS_FILE = Path.home() / ".crowdcounter_settings.json"
BASE_DIR = Path.home() / "Progs" / "top-counter"   # root for folder browsing
DEFAULTS = {
    "model": "yolo11x.pt", "conf": 0.1, "imgsz": 1280,
    "slice": 768, "overlap": 0.2, "density_weights": "QNRF",
    "full_res": True, "threshold": 0.35, "use_gpu": True,
}
STATE = {"records": []}

CSS = """
.gradio-container {max-width: 1400px !important; margin: auto !important;}
#title-bar {background:#1f2937; color:#fff; padding:16px 20px;
  border-radius:12px; margin-bottom:12px;}
#title-bar h1 {margin:0; font-size:22px; font-weight:600;}
#title-bar p {margin:4px 0 0; opacity:.85; font-size:13px;}
#run-btn {font-size:16px;}
"""


def load_settings():
    if SETTINGS_FILE.exists():
        try:
            return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text())}
        except Exception:
            pass
    return dict(DEFAULTS)


def save_settings(*vals):
    keys = ["model", "conf", "imgsz", "slice", "overlap",
            "density_weights", "full_res", "threshold", "use_gpu"]
    SETTINGS_FILE.write_text(json.dumps(dict(zip(keys, vals)), indent=2))
    return "✅ Settings saved."


def list_subdirs():
    if not BASE_DIR.is_dir():
        return []
    out = [str(BASE_DIR)]
    for p in sorted(BASE_DIR.rglob("*")):
        if p.is_dir() and not p.name.startswith("."):
            out.append(str(p))
    return out[:200]


def refresh_dirs():
    return gr.update(choices=list_subdirs())


def gather_inputs(uploaded, folder):
    paths = []
    if uploaded:
        paths += [Path(u) for u in uploaded]
    if folder and str(folder).strip():
        paths += engine.collect(str(folder).strip())
    seen, out = set(), []
    for p in paths:
        if p.name not in seen:
            seen.add(p.name); out.append(p)
    return out


def preview(uploaded, folder):
    paths = gather_inputs(uploaded, folder)
    thumbs = []
    for p in paths[:60]:
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((300, 300))
            thumbs.append((im, p.name))
        except Exception:
            pass
    return thumbs, (f"{len(paths)} image(s) ready." if paths
                    else "No images selected.")


def run_analysis(uploaded, folder, *setting_vals):
    keys = ["model", "conf", "imgsz", "slice", "overlap",
            "density_weights", "full_res", "threshold", "use_gpu"]
    settings = dict(zip(keys, setting_vals))
    paths = gather_inputs(uploaded, folder)
    if not paths:
        return [], [], "⚠️ No images provided.", gr.update(choices=[])
    records = []
    for p in paths:
        try:
            records.append(engine.analyze(p, settings))
        except Exception as e:
            records.append({"file": p.name, "path": str(p), "error": str(e),
                            "method": "error", "auto_method": "error",
                            "det_count": 0, "density_count": 0, "packedness": 0})
    STATE["records"] = records
    gallery, table = build_views()
    names = [r["file"] for r in records]
    dev = records[0].get("device", "?") if records else "?"
    return gallery, table, f"✅ Analyzed {len(records)} image(s) on **{dev}**.", \
        gr.update(choices=names, value=names[0] if names else None)


def build_views():
    gallery, table = [], []
    for r in STATE["records"]:
        if r.get("method") == "error":
            table.append([r["file"], "error", "-", "-", "-", r.get("error", "")])
            continue
        img = engine.render(r)
        tag = "📍" if r["method"] == "detection" else "🔥"
        gallery.append((img, f"{tag} {r['file']}: {engine.count_for(r)}"))
        table.append([r["file"], r["method"], engine.count_for(r),
                      r["det_count"], r["density_count"], r["packedness"]])
    return gallery, table


def override_method(filename, new_method):
    for r in STATE["records"]:
        if r["file"] == filename and r.get("method") != "error":
            r["method"] = new_method
            break
    gallery, table = build_views()
    return gallery, table, f"✅ {filename} → {new_method}"


def export_data(fmt):
    rows = []
    for r in STATE["records"]:
        rows.append({
            "file": r["file"], "method": r.get("method"),
            "count": engine.count_for(r) if r.get("method") != "error" else None,
            "det_count": r.get("det_count"), "density_count": r.get("density_count"),
            "packedness": r.get("packedness"), "auto_method": r.get("auto_method"),
        })
    tmp = Path(tempfile.gettempdir())
    if fmt == "JSON":
        out = tmp / "crowd_results.json"
        out.write_text(json.dumps(rows, indent=2))
    else:
        import csv
        out = tmp / "crowd_results.csv"
        with out.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
            w.writeheader(); w.writerows(rows)
    return str(out)


def build_ui():
    s = load_settings()
    theme = gr.themes.Soft(primary_hue="blue", secondary_hue="slate")
    with gr.Blocks(title="Crowd Counter", theme=theme, css=CSS) as demo:
        gr.HTML('<div id="title-bar"><h1>👥 Crowd Counter</h1>'
                '<p>Auto-routes between detection (📍) and density (🔥). '
                'Override per image. Density counts are estimates.</p></div>')

        with gr.Row():
            with gr.Column(scale=1):
                with gr.Tab("Upload"):
                    uploaded = gr.File(label="Images", file_count="multiple",
                                       file_types=["image"], height=200)
                with gr.Tab("Server folder"):
                    folder = gr.Dropdown(list_subdirs(), label="Folder",
                                         allow_custom_value=True)
                    refresh_btn = gr.Button("🔄 Refresh folder list", size="sm")

                prev_gallery = gr.Gallery(label="Preview", columns=3, height=200,
                                          object_fit="contain",
                                          show_fullscreen_button=False,
                                          show_download_button=False)
                prev_msg = gr.Markdown("No images selected.")

                with gr.Accordion("Detection settings", open=False):
                    model = gr.Dropdown(
                        ["yolo11n.pt", "yolo11s.pt", "yolo11m.pt",
                         "yolo11l.pt", "yolo11x.pt"],
                        value=s["model"], label="YOLO model")
                    conf = gr.Slider(0.01, 0.9, value=s["conf"], step=0.01,
                                     label="Confidence")
                    imgsz = gr.Slider(640, 2048, value=s["imgsz"], step=64,
                                      label="Per-tile size")
                    slice_px = gr.Slider(256, 1280, value=s["slice"], step=64,
                                         label="Tile size")
                    overlap = gr.Slider(0.0, 0.5, value=s["overlap"], step=0.05,
                                        label="Tile overlap")
                with gr.Accordion("Density settings", open=False):
                    density_weights = gr.Dropdown(
                        ["QNRF", "SHA", "SHB"], value=s["density_weights"],
                        label="Weights")
                    full_res = gr.Checkbox(value=s["full_res"], label="Full-resolution")
                with gr.Accordion("Routing & device", open=False):
                    threshold = gr.Slider(0.0, 1.0, value=s["threshold"], step=0.05,
                                          label="Packedness → density threshold")
                    use_gpu = gr.Checkbox(value=s["use_gpu"], label="Use GPU if available")

                with gr.Row():
                    run_btn = gr.Button("▶ Analyze", variant="primary", elem_id="run-btn")
                    save_btn = gr.Button("💾 Save")

            with gr.Column(scale=2):
                status = gr.Markdown("")
                gallery = gr.Gallery(label="Results", columns=2, height=540,
                                     object_fit="contain",
                                     show_fullscreen_button=False)
                table = gr.Dataframe(
                    headers=["file", "method", "count", "det", "density", "packed"],
                    label="Counts", wrap=True)
                with gr.Accordion("Override a single image", open=True):
                    with gr.Row():
                        pick = gr.Dropdown([], label="Image")
                        method_radio = gr.Radio(["detection", "density"], label="Method")
                        apply_btn = gr.Button("Apply", variant="primary")
                with gr.Accordion("Export", open=False):
                    with gr.Row():
                        fmt = gr.Radio(["CSV", "JSON"], value="CSV", label="Format")
                        export_btn = gr.Button("Export")
                        download = gr.File(label="Download")

        setting_inputs = [model, conf, imgsz, slice_px, overlap,
                          density_weights, full_res, threshold, use_gpu]

        uploaded.change(preview, [uploaded, folder], [prev_gallery, prev_msg])
        folder.change(preview, [uploaded, folder], [prev_gallery, prev_msg])
        refresh_btn.click(refresh_dirs, None, folder)
        run_btn.click(run_analysis, [uploaded, folder] + setting_inputs,
                      [gallery, table, status, pick])
        save_btn.click(save_settings, setting_inputs, status)
        apply_btn.click(override_method, [pick, method_radio],
                        [gallery, table, status])
        export_btn.click(export_data, fmt, download)

    return demo


if __name__ == "__main__":
    build_ui().launch(server_name="0.0.0.0", server_port=7860)
