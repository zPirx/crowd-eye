#!/usr/bin/env bash
# Archive superseded files from the crowd-counter project.
# Default: DRY-RUN (shows what would move). Pass --apply to actually move.
set -euo pipefail

DRY=1
[ "${1:-}" = "--apply" ] && DRY=0

STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="_archive/${STAMP}"

# Files made obsolete by engine.py + api.py + frontend/
OBSOLETE=(
  "app.py"               # gradio app (replaced by api.py + frontend)
  "count.py"             # logic now in engine.py
  "heatmap.py"           # logic now in engine.py
  "detect.py"            # logic now in engine.py
  "detect_vis.py"        # logic now in engine.py
  "detect_tiled.py"      # logic now in engine.py
  "crowd.py"             # routing now in engine.py / api.py
  "make_crowd.py"        # synthetic generator (test scaffold)
  "_patch_router.py"     # one-off patch script
)

echo "🔍 Cleanup ($([ $DRY -eq 1 ] && echo DRY-RUN || echo APPLY)) — archive: ${ARCHIVE}"
echo

found=()
for f in "${OBSOLETE[@]}"; do
  if [ -e "$f" ]; then
    found+=("$f")
    echo "  • $f"
  fi
done

if [ ${#found[@]} -eq 0 ]; then
  echo "✅ Nothing to archive — already clean."
  exit 0
fi

echo
echo "Keeping: engine.py, api.py, frontend/, pictures/, requirements*, README*"
echo

if [ $DRY -eq 1 ]; then
  echo "🔍 Dry-run only. Re-run with:  bash cleanup.sh --apply"
  exit 0
fi

mkdir -p "$ARCHIVE"
for f in "${found[@]}"; do
  mv "$f" "$ARCHIVE/"
done
echo "✅ Moved ${#found[@]} file(s) to ${ARCHIVE}/"
echo "   (delete that folder yourself once you're sure: rm -rf ${ARCHIVE})"
