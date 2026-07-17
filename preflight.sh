#!/usr/bin/env bash
# preflight.sh - crowd-counter checkout hygiene + verify.
#   1) GIT (init if absent, identity check, offer commit)
#   2) VERIFY (key files exist, python import smoke, baton check)
# Path-relative; venv-activating. Cheap: no model load, no GPU.
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT" || exit 1

# Full-run log -> werk/ (gitignored), overwritten each run. Paste-once: when the
# SUMMARY says ALL GREEN there is nothing to copy; otherwise copy the flagged lines.
SSLOG="werk/preflight.log"
mkdir -p docs
exec > >(tee "$SSLOG") 2>&1
[ -f "$ROOT/venv/bin/activate" ] && source "$ROOT/venv/bin/activate"
PY="$(command -v python || command -v python3)"
ARG_MSG="${1:-}"
pause() { read -rp "$1 [y/N] " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }

echo "############ PHASE 1 - GIT ############"
if [ ! -d .git ]; then
  echo ">> no git repo - initializing"
  git init -q && echo "  - git init done"
fi
# identity guard (fresh machine)
git config user.email >/dev/null 2>&1 || echo "  !! set: git config user.email you@example.com"
git config user.name  >/dev/null 2>&1 || echo "  !! set: git config user.name 'Your Name'"
git config --global --get-all safe.directory 2>/dev/null | grep -qx "$ROOT" || git config --global --add safe.directory "$ROOT" 2>/dev/null
git status -sb 2>/dev/null; echo
DIRTY=$(git status --porcelain 2>/dev/null | wc -l)
if [ "$DIRTY" -eq 0 ]; then echo ">> Tree CLEAN."
else
  echo ">> $DIRTY uncommitted."
  if pause ">> Stage ALL + commit?"; then
    git add -A
    MSG="$ARG_MSG"; [ -z "$MSG" ] && read -rp ">> Commit message: " MSG
    [ -z "$MSG" ] && MSG="session checkout"
    git commit -q -m "$MSG" && echo ">> committed: $MSG" || echo "!! commit failed"
  else echo ">> declined - skipping commit."; fi
fi
echo

echo "############ PHASE 2 - VERIFY ############"
echo "=== GIT LOG ==="; git log --oneline -3 2>/dev/null; echo

echo "=== KEY FILES (exists? lines) ==="
for f in engine.py api.py requirements.txt start.sh stop.sh \
  frontend/src/App.svelte frontend/src/lib/api.js frontend/src/app.css \
  frontend/index.html frontend/vite.config.js \
  werk/READ_FIRST.md werk/ROADMAP.md werk/USER_TODO.md \
  patches/README_patches.md ; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else                 printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo

RF="werk/READ_FIRST.md"
STAMP=$(grep -om1 "MERGED by werkguide [0-9a-f]*" "$RF" | awk '{print $NF}')
LAYER_HEAD=$(git -C "$HOME/Progs/werkguide" rev-parse --short HEAD 2>/dev/null)
if [ -z "$STAMP" ]; then echo "  !!  READ_FIRST.md carries no merge stamp"
elif [ -z "$LAYER_HEAD" ]; then echo "  ..  layer repo unreachable, stamp $STAMP unverified"
elif [ "$STAMP" != "$LAYER_HEAD" ]; then echo "  !!  merge STALE ($STAMP vs layers $LAYER_HEAD) - re-merge"
else echo "  OK  merge current ($STAMP)"; fi

echo "=== BATON (expect exactly ONE werk/FOLLOWUP_*.md) ==="
mapfile -t FUS < <(ls werk/FOLLOWUP_*.md 2>/dev/null)
if   [ "${#FUS[@]}" -eq 1 ]; then echo "  OK  baton: ${FUS[0]}"
elif [ "${#FUS[@]}" -eq 0 ]; then echo "  !!  NO baton in werk/ (owed until first checkout)"
else echo "  !!  ${#FUS[@]} batons - archive older to werk/legacy/followups/"; fi
echo

echo "=== MODELS PRESENT (under project, portable) ==="
echo "  density: $(ls -1 models/density/*.pth 2>/dev/null | wc -l) weight file(s)"
echo "  yolo:    $(ls -1 models/yolo/*.pt 2>/dev/null | wc -l) model file(s)"
echo

echo "=== PYTHON IMPORT SMOKE (no model load) ==="
"$PY" - <<'PYEOF'
import importlib
ok  = lambda m: print(f"  OK  {m}")
bad = lambda m: print(f"  !!  {m}")
for name in ("engine", "api"):
    try:
        importlib.import_module(name); ok(f"import {name}")
    except Exception as e:
        bad(f"import {name}  ({type(e).__name__}: {e})")
try:
    import engine
    (ok if hasattr(engine, "DENSITY_MATRIX") else bad)("engine.DENSITY_MATRIX present")
    (ok if hasattr(engine, "analyze") else bad)("engine.analyze present")
except Exception as e:
    bad(f"engine introspection ({e})")
PYEOF
echo

echo "=== FRONTEND (node + deps) ==="
command -v node >/dev/null 2>&1 && echo "  OK  node $(node --version)" || echo "  !!  node not installed"
[ -d frontend/node_modules ] && echo "  OK  frontend/node_modules present" || echo "  !!  run: cd frontend && npm install"
echo

echo ""
echo "############ SUMMARY ############"
sleep 0.3   # let tee flush
NOK=$(grep -c "^  OK " "$SSLOG" 2>/dev/null || true)
NBAD=$(grep -c "^  !! " "$SSLOG" 2>/dev/null || true)
NMISS=$(grep -c "^  ?? " "$SSLOG" 2>/dev/null || true)
echo "  OK: $NOK   !!: $NBAD   ??: $NMISS"
if [ "$NBAD" -eq 0 ] && [ "$NMISS" -eq 0 ]; then
  echo "GREEN - nothing to paste; read werk/FOLLOWUP_*.md (baton) for the frontier."
else
  echo "ATTENTION - copy from here down and paste to the assistant:"
  grep -E "^  (!!|\\?\\?) " "$SSLOG"
fi
echo ">> full log saved: $SSLOG (overwritten each run)"
echo ">> Step-zero complete. Read werk/FOLLOWUP_*.md (baton) for frontier + greps."
