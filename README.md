Count people in overhead/aerial crowd photos using two complementary methods,
auto-routed per image:

- **Detection** (tiled YOLO11 + SAHI) - boxes each visible person. Accurate and
  verifiable for sparse-to-medium, separable crowds.
- **Heatmap** (LWCC density regression: DM-Count / CSRNet / Bayesian / SFANet) -
  estimates crowd density. Handles dense, occluded crowds where detection fails.

A FastAPI backend wraps the models; a Svelte frontend provides the UI. Runs locally,
uses your GPU if available, reachable from a phone over your LAN or Tailscale.

![Crowd Counter UI](assets/readme_preview.jpeg)

## Features

- Drag-drop or server-folder image loading, with an `examples/` set included
- Auto-routing between detection and heatmap (overrideable per image)
- Three analysis modes: Auto / Detection-only / Heatmap-only
- Per-image tuning (confidence, tile size, density model+weights) + re-analyze
- Confidence analysis: chart detection count vs confidence and pick a confidence
  straight off the graph (a stability heuristic, not a ground-truth "best")
- Heatmap model comparison: run every density model/weights combo with live
  progress, see the median consensus and the full spread, pick any from the chart
- Preview-then-keep: analyses and graph picks show as an unsaved preview; an
  "Add to history" button commits the one you want, so exploring stays clean
- Version history per image (compare runs)
- Link images of one location -> average / min / max counts
- Click-to-enlarge lightbox, original/result toggle
- CSV / JSON export; results persist across restarts (disk-backed)
- Download-all-models button; models stored inside the project

## Requirements

- Python 3.10+ (tested on 3.14), a venv
- Node.js 18+ and npm (for the frontend)
- Optional: NVIDIA GPU + CUDA for fast inference (CPU works, slower)
- tmux + Konsole for the split-view launcher (optional; falls back to windows)

## Install

```bash
git clone https://github.com/zPirx/crowd-counter.git
cd crowd-counter
# backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# frontend
cd frontend && npm install && cd ..
```

## Run

```bash
./start.sh          # backend :8000 + frontend :5173 in a tmux/Konsole split
```

Open `http://localhost:5173` on the same machine, or `http://<host-ip>:5173`
from a phone on the same network. Stop with `./stop.sh`.

First analysis downloads model weights into `models/`; or click **Download all
models** in the UI to pre-fetch everything.

## Phone access from anywhere (Tailscale)

Install Tailscale on the host and your phone, sign into the same account, then
open `http://<host-tailscale-ip>:5173` from the phone. No ports exposed publicly.

## Project layout

```
api.py            FastAPI backend (endpoints, persistence, routing)
engine.py         model logic (detection, density, overlays, analyze)
start.sh stop.sh  dev launchers
frontend/         Svelte app (src/App.svelte is the whole UI)
examples/         sample crowd images (shown in the folder picker)
models/           downloaded weights (yolo/, density/) - not in git
.crowddata/       runtime cache + results - not in git
settings.json     saved UI settings - not in git
```

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).

Note: this project depends on Ultralytics YOLO11, which is licensed under
**AGPL-3.0**. If you distribute or network-serve a derivative, the AGPL terms on
that dependency may apply to your usage. Review before distributing publicly.
