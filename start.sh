#!/usr/bin/env bash
# start.sh - launch crowd-counter for development.
#   venv -> backend (uvicorn :8000) -> wait-for-health -> frontend (vite :5173)
#   Backend + frontend run as a SPLIT VIEW via tmux inside one Konsole window.
#   Falls back to separate Konsole windows if tmux is absent (or pass --tabs).
#   Paths are relative to this script, so the folder can be moved/renamed.
#
# Flags:
#   --no-reload      disable uvicorn --reload (default: reload ON).
#   --tabs           force separate Konsole windows instead of a tmux split.
#   --skip-frontend  backend only.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SESSION="crowdcounter"
BACKEND_PORT=8000
HEALTH_URL="http://localhost:${BACKEND_PORT}/api/health"
RELOAD="--reload"
LAYOUT="tmux"
RUN_FRONTEND=true
for arg in "$@"; do
  case "$arg" in
    --no-reload)     RELOAD="" ;;
    --tabs)          LAYOUT="tabs" ;;
    --skip-frontend) RUN_FRONTEND=false ;;
    *) echo "unknown flag: $arg"; exit 1 ;;
  esac
done

# venv guard
if [ ! -f "$ROOT/venv/bin/activate" ]; then
  echo "!! no venv at $ROOT/venv - create it:"
  echo "   python -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
  exit 1
fi

# Kill stale instances (duplicate-process source)
pkill -f "uvicorn api:app" 2>/dev/null
pkill -f "vite" 2>/dev/null
sleep 0.5

ACT="source \"$ROOT/venv/bin/activate\""
BACKEND_CMD="$ACT && cd \"$ROOT\" && echo '[backend] uvicorn :$BACKEND_PORT reload=${RELOAD:-off}' && python -m uvicorn api:app --host 0.0.0.0 --port $BACKEND_PORT $RELOAD"
FRONTEND_CMD="cd \"$ROOT/frontend\" && echo '[frontend] waiting for backend health...' && until curl -s \"$HEALTH_URL\" >/dev/null 2>&1; do sleep 0.5; done && echo '[frontend] backend up - starting vite' && npm run dev -- --host"

if [ "$LAYOUT" = "tmux" ] && command -v tmux >/dev/null 2>&1; then
  tmux kill-session -t "$SESSION" 2>/dev/null
  tmux new-session -d -s "$SESSION" -n dev
  tmux send-keys -t "$SESSION:0.0" "$BACKEND_CMD" C-m
  if $RUN_FRONTEND; then
    tmux split-window -h -t "$SESSION:0.0"
    tmux send-keys -t "$SESSION:0.1" "$FRONTEND_CMD" C-m
    tmux select-layout -t "$SESSION" even-horizontal
  fi
  if command -v konsole >/dev/null 2>&1; then
    konsole -e tmux attach -t "$SESSION" >/dev/null 2>&1 &
    echo "launched in Konsole (tmux split '$SESSION'). detach: Ctrl-b d | kill: tmux kill-session -t $SESSION"
  else
    tmux attach -t "$SESSION"
  fi
else
  if command -v konsole >/dev/null 2>&1; then
    konsole --title "crowd-counter backend" -e bash -lc "$BACKEND_CMD; exec bash" &
    $RUN_FRONTEND && konsole --title "crowd-counter frontend" -e bash -lc "$FRONTEND_CMD; exec bash" &
    echo "launched backend + frontend in separate Konsole windows."
  else
    echo "no tmux and no konsole - running backend here; start the frontend yourself."
    bash -lc "$BACKEND_CMD"
  fi
fi
