#!/usr/bin/env bash
# stop.sh - stop the crowd-counter dev servers (uvicorn :8000 + vite :5173).
#   --restart  stop, then exec ./start.sh (flags pass through).
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SESSION="crowdcounter"
RESTART=false; PASS=()
for arg in "$@"; do
  case "$arg" in
    --restart) RESTART=true ;;
    *)         PASS+=("$arg") ;;
  esac
done
echo "[stop] stopping crowd-counter dev servers..."
command -v tmux >/dev/null 2>&1 && { tmux kill-session -t "$SESSION" 2>/dev/null && echo "  - tmux '$SESSION' killed" || echo "  - no tmux '$SESSION'"; }
pkill -f "uvicorn api:app" 2>/dev/null && echo "  - backend killed" || echo "  - no backend"
pkill -f "vite" 2>/dev/null && echo "  - frontend killed" || echo "  - no frontend"
if command -v fuser >/dev/null 2>&1; then
  fuser -k 8000/tcp 2>/dev/null && echo "  - freed :8000" || true
  fuser -k 5173/tcp 2>/dev/null && echo "  - freed :5173" || true
fi
sleep 0.5; echo "[stop] done."
$RESTART && { echo "[stop] --restart -> start.sh ${PASS[*]:-}"; exec bash "$ROOT/start.sh" "${PASS[@]}"; }
