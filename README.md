# Crowd Counter

Count people in overhead/aerial crowd photos using two complementary methods,
auto-routed per image:

- **Detection** (tiled YOLO11 + SAHI) - boxes each visible person. Accurate and
  verifiable for sparse-to-medium, separable crowds.
- **Heatmap** (LWCC density regression: DM-Count / CSRNet / Bayesian / SFANet) -
  estimates crowd density. Handles dense, occluded crowds where detection fails.

A FastAPI backend wraps the models; a Svelte frontend provides the UI. Runs locally,
uses your GPU if available, reachable from a phone over your LAN or Tailscale.

[![Crowd Counter UI](assets/readme_full.jpeg)](assets/readme_full.jpeg)

## Features

- Drag-drop or server-folder image loading, with an `examples/` set included
- Auto-routing between detection and heatmap (overrideable per image)
- Three analysis modes: Auto / Detection-only / Heatmap-only
- Per-image tuning (confidence, tile size, density model+weights) + re-analyze
- Live heatmap tuning: scale (vmax) and gamma sliders re-render the overlay instantly
  (display-only - they change how the heatmap looks, never the count)
- Confidence analysis: chart detection count vs confidence and pick a confidence
  straight off the graph (a stability heuristic, not a ground-truth "best")
- Heatmap model comparison: run every density model/weights combo with live
  progress, see the median consensus and the full spread, pick any from the chart
- Preview-then-keep: analyses and graph picks show as an unsaved preview; an
  "Add to history" button commits the one you want, so exploring stays clean
- Image upscaling before analysis: classical (Lanczos/bicubic/bilinear) or
  Real-ESRGAN (local GAN, GPU) to restore detail so the detector sees more;
  per-version, revert-able, cumulative from the true original
- Version history per image (compare runs)
- Adjustable control sizes (pills, buttons, dropdowns, sliders) with a live
  preview; UI layout state (panel folds, zoom, open image) persists across reloads
- Link images of one location -> average / min / max counts
- Click-to-enlarge lightbox, original/result toggle
- CSV / JSON export; results persist across restarts (disk-backed)
- Download-all-models button; models stored inside the project

## Roadmap

Planned milestones (subject to change):

- Progress bars and time estimates across all operations
- Model-size sweep (compare YOLO variants per image)
- Per-region confidence
- Manual person tagging (correct a count by hand)
- Vision-model cross-check for count plausibility
- Multi-model ensemble / detection fusion
- Point-based detection for extreme density
- Video / multi-frame counting
- One-port deployment bundle with optional auth
- Fine-tuning on your own labeled crowds
- Permissively-licensed detector option (would enable closed/commercial use, unlike the current AGPL YOLO11 path)

## Requirements

- Python 3.10+ (tested on 3.14)
- Node.js 18+ and npm (for the frontend)
- Optional: NVIDIA GPU + CUDA for fast inference (CPU works, slower)
- Linux: tmux + Konsole for the split-view launcher (optional; falls back to windows)

## Installing Python (Windows users start here)

If you have never used Python on Windows, pick ONE of these. Either works.

### Option A - Standard Python installer (simplest)

1. Go to https://www.python.org/downloads/windows/ and download the latest
   "Windows installer (64-bit)".
2. Run it. On the FIRST screen, tick **"Add python.exe to PATH"** (important -
   easy to miss), then click **Install Now**.
3. Open a new **Command Prompt** (search "cmd" in the Start menu) and check:

   ```bat
   python --version
   ```

   A version number means you are ready. If "python is not recognized" appears, the
   PATH box was not ticked - re-run the installer and enable it.

### Option B - Miniconda (good if you want isolated environments)

1. Download Miniconda from https://www.anaconda.com/download/success (Windows
   64-bit) and install with default options.
2. Open **Anaconda Prompt** from the Start menu.
3. Create and activate an environment, then use it in place of the `venv` below:

   ```bat
   conda create -n crowd python=3.12 -y
   conda activate crowd
   ```

Either way you also need Node.js: download the "LTS" installer from
https://nodejs.org and run it with default options. Verify with `node --version`.

## Install

Clone the repo first:

```bash
git clone https://github.com/zPirx/crowd-eye.git
cd crowd-eye
```

### Recommended: the installer script

The installer creates the virtual environment, lets you pick a **GPU/CUDA** or
**CPU-only** PyTorch build, and optionally pre-downloads the Real-ESRGAN weights.

**Windows:**

```bat
install.bat
```

**Linux / macOS:**

```bash
./install.sh
```

Then install the frontend dependencies:

```bash
cd frontend && npm install && cd ..
```

Miniconda users: activate your `crowd` environment first, then run the installer -
it detects and uses the active environment instead of creating a `venv`.

### Manual install (if you prefer to do it by hand)

```bash
python -m venv venv

# activate the environment:
source venv/bin/activate            # Linux / macOS
# venv\Scripts\activate.bat         # Windows (Command Prompt)
# venv\Scripts\Activate.ps1         # Windows (PowerShell)

pip install -r requirements.txt     # GPU/CUDA build
# pip install -r requirements-cpu.txt   # CPU-only build (no NVIDIA libs)

# frontend
cd frontend && npm install && cd ..
```

On PowerShell, if `Activate.ps1` is blocked by the execution policy, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` once in that window first.

## Run (Linux / macOS)

```bash
./start.sh          # backend :8000 + frontend :5173 in a tmux/Konsole split
```

`start.sh` also **stops any already-running backend/frontend first**, so re-running
it cleanly restarts both servers - you do not need to kill them by hand.

Flags:

```
--no-reload       disable backend auto-reload (default: reload ON)
--tabs            two separate Konsole windows instead of a tmux split
                  (use this if you want plain scroll/copy without tmux)
--skip-frontend   backend only
```

By default the two servers run as a split view in one Konsole window via tmux. If
tmux is not installed it falls back to separate windows automatically. In the tmux
split, hold **Shift** while selecting to copy with the terminal's own clipboard.

Stop everything with `./stop.sh` (or `./stop.sh --restart` to stop then relaunch).

## Run (Windows)

```bat
start.bat
```

`start.bat` activates the venv and opens the backend (:8000) and frontend (:5173)
in two separate console windows. Re-running it restarts both.

Stop the servers with:

```bat
stop.bat
```

`stop.bat` closes both server windows and frees ports 8000 and 5173. (Closing the
two console windows by hand also works.)

Windows notes:
- No tmux/Konsole split - the two console windows are the equivalent.
- If you used Miniconda, activate your `crowd` environment first, then run
  `start.bat` from that Anaconda Prompt.
- A CUDA GPU still works; otherwise it runs on CPU.

## Open the app

After launch, open:

- `http://localhost:5173` on the same machine, or
- `http://<host-ip>:5173` from a phone on the same Wi-Fi network.

Your browser may warn the page is **not secure** - that is expected for a local
`http://` dev server on your own network and is safe to ignore. (It only means the
connection is not encrypted, which does not matter on a private LAN.)

First analysis downloads model weights into `models/`; or click **Download all
models** in the UI to pre-fetch everything.

## Phone access from anywhere (Tailscale)

To reach the app off your home network without exposing any public ports:

1. Install Tailscale on the host machine and on your phone.
2. Sign both into the same Tailscale account.
3. From the phone, open `http://<host-tailscale-ip>:5173`.

Traffic stays inside your private Tailscale mesh - nothing is opened to the public
internet.

## Project layout

```
api.py             FastAPI backend (endpoints, persistence, routing)
engine.py          model logic (detection, density, overlays, analyze)
install.sh         all-in-one installer (Linux / macOS)
install.bat        all-in-one installer (Windows)
start.sh stop.sh   dev launchers (Linux / macOS)
start.bat stop.bat dev launchers (Windows)
frontend/          Svelte app (src/App.svelte is the whole UI)
examples/          sample crowd images (shown in the folder picker)
assets/            README images
models/            downloaded weights (yolo/, density/) - not in git
.crowddata/        runtime cache + results - not in git
settings.json      saved analysis settings - not in git
ui_state.json      saved UI view-state (sizes, folds, zoom) - not in git
```

## How this code was made

This code is AI-drafted but human-directed and human-verified from the concept phase through every single step. Including testing and checking the code comments.

No agent tools like Claude Code or Codex are involved. Every step is executed manually by me and every result is checked and thoroughly tested.

Full policy: [AI_POLICY.md](AI_POLICY.md)

## License

AGPL-3.0-only, see [LICENSE](LICENSE).

Copyright (C) 2026 zPirx.

crowd-eye uses Ultralytics YOLO11, which is AGPL-3.0. A work that includes it
must be AGPL-compatible, so crowd-eye is AGPL-3.0-only.

Section 13 matters here. crowd-eye is a network service. If you run a modified
version and let other people reach it over a network, you must offer them the
source of your modifications.

Using this code in a closed product would require replacing YOLO11 with a
permissively licensed detector, or buying an Ultralytics Enterprise license.

## AI policy

The code here is drafted by AI and directed and verified by me, with no autonomous agents or agent swarms. The full policy, including how to contribute with AI, is in [AI_POLICY.md](AI_POLICY.md).
