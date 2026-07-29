#!/usr/bin/env bash
# preflight_core.sh - TEMPLATE. The 3-phase session reconcile skeleton:
#   1) GIT   2) CLEAN .bak   3) VERIFY (layout + project asserts)
# Grep "[ADAPT" for every slot. Project asserts plug into PHASE 3 - the
# language layers (python.md s4 etc.) describe the assert recipes.
# FILLED from preflight_core.sh 3c9da45c23b6 - GENERATED, do not hand-edit;
# project asserts live in werk/preflight_local.sh (sourced in PHASE 3);
# regenerate: python3 /home/dave/Progs/werkguide/werkguide.py preflight .
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not a git repo"; exit 1; }
cd "$ROOT" || exit 1

# [ADAPT: env activation - venv/conda; report-only or auto-activate]
# [ADAPT: SRC=<source root>  BAKDIR=docs/.bak]
SRC="."
BAKDIR="werk/.bak"

ARG_MSG="${1:-}"
pause() { read -rp "$1 [y/N] " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }

# Full-run log, overwritten each run (paste-once)
LOG="preflight.log"
exec > >(tee "$LOG") 2>&1

echo "############ PHASE 1 - GIT ############"
git status -sb; echo
DIRTY=$(git status --porcelain | wc -l)
if [ "$DIRTY" -eq 0 ]; then
  echo ">> Tree CLEAN. Skipping to cleanup."
else
  git diff --stat HEAD; echo
  echo ">> $DIRTY uncommitted."
  if pause ">> Stage ALL + commit?"; then
    git add -A; git status -s; echo
    MSG="$ARG_MSG"; [ -z "$MSG" ] && read -rp ">> Commit message: " MSG
    [ -z "$MSG" ] && MSG="session checkout: stage working tree"
    git commit -m "$MSG" || { echo "!! commit failed - STOPPING"; exit 1; }
  else
    echo "!! Declined. Cleanup UNSAFE with uncommitted work. STOPPING."; exit 0
  fi
fi
DIRTY2=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRTY2" -ne 0 ] && { echo "!! tracked files still modified - STOPPING"; exit 1; }
echo ">> Clean. Proceeding."; echo

echo "############ PHASE 2 - CLEANUP (.bak + strays) ############"
mapfile -t STRAYS < <(git ls-files --others --exclude-standard | while read -r f; do [ -f "$f" ] && [ ! -s "$f" ] && echo "$f"; done)
if [ "${#STRAYS[@]}" -gt 0 ]; then
  echo "  !!  zero-byte untracked strays (echo-hazard class):"
  printf '   %s\n' "${STRAYS[@]}"
fi

echo "=== STALE-TRANSFER (transfer.txt stamp vs live merge) ==="
# [ADAPT: skip if this project has no checkout tooling]
MS=$(grep -m1 "MERGED by werkguide" werk/READ_FIRST.md 2>/dev/null | grep -o "[0-9a-f]\{7\}" | head -1)
TS=$(grep -m1 "^stamp: " werk/transfer.txt 2>/dev/null | cut -d" " -f2)
if [ ! -f werk/transfer.txt ]; then
  if grep -q "CHECKOUT RITUAL" werk/READ_FIRST.md 2>/dev/null; then
    echo "  !!  checkout tooling described in READ_FIRST but no transfer.txt exists"
    echo "      NEVER hand-write transfer.txt - it is generated: python3 <werkguide>/werkguide.py transfer ."
  else
    echo "  ..  no transfer.txt (checkout tooling not wired)"
  fi
elif [ -z "$TS" ]; then echo "  !!  transfer.txt has NO stamp line - suspected hand-written imitation; regenerate: python3 <werkguide>/werkguide.py transfer ."
elif [ "$TS" = "$MS" ]; then echo "  OK  transfer.txt stamp $TS matches merge"
else echo "  !!  transfer.txt STALE (stamp $TS vs merge $MS) - regenerate: python3 <werkguide>/werkguide.py transfer ."
fi
mapfile -t BAKS < <(find "$SRC" "$BAKDIR" -type f -name '*.bak*' 2>/dev/null)
if [ "${#BAKS[@]}" -eq 0 ]; then
  echo ">> No .bak files."
else
  ls -lt --time-style="+%F %H:%M" "${BAKS[@]}" | awk '{print "   " $6, $7, $8}'
  if pause ">> Delete ALL ${#BAKS[@]} .bak?"; then
    find "$SRC" "$BAKDIR" -type f -name '*.bak*' -delete; echo ">> deleted."
  else
    echo ">> kept."
  fi
fi
echo

echo "############ PHASE 3 - VERIFY ############"

echo "=== BATON (expect exactly ONE werk/FOLLOWUP_*.md) ==="
mapfile -t FUS < <(ls werk/FOLLOWUP_*.md 2>/dev/null)
if [ "${#FUS[@]}" -eq 1 ]; then printf "  OK  baton: %s\n" "${FUS[0]}"
elif [ "${#FUS[@]}" -eq 0 ]; then echo "  !!  NO baton in werk/ - checkout broken"
else printf "  !!  %s batons - archive the older to werk/legacy/followups/\n" "${#FUS[@]}"; fi
[ -d werk/legacy/followups ] && echo "  OK  werk/legacy/followups/" || echo "  ..  werk/legacy/followups/ not present (created at first archive)"
echo

echo "=== KEY FILES (exists? lines) ==="
# [ADAPT: list every file whose absence means a broken tree]
for f in werk/READ_FIRST.md werk/USER_TODO.md; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo

echo "=== PROJECT ASSERTS ==="
[ -f werk/preflight_local.sh ] && . werk/preflight_local.sh
# [ADAPT: plug the layer assert recipes in here, escalation order:
#   python.md s4: py_compile -> import -> cycle-walk -> INVOKE keystones
#                 -> stubbed run on a TMP store copy
#   svelte.md s5: npm run build tail (post-apply validator)
#   react.md  s5: bundler/tsc pass + endpoint contract asserts
#  Every assert prints "  OK  <what>" or "  !!  <what>" - the summary greps these.]
echo "=== WERKGUIDE MERGE STAMP ==="
# [ADAPT: WERKGUIDE=<path to the werkguide clone>; delete this block if the
#  project does not use merged READ_FIRST]
WERKGUIDE="/home/dave/Progs/werkguide"
RF="werk/READ_FIRST.md"
if [ -f "$RF" ] && [ -d "$WERKGUIDE/.git" ]; then
  STAMP=$(grep -om1 "MERGED by werkguide [0-9a-f]*" "$RF" | awk '{print $NF}')
  # The merge basis is the last commit touching an input the merge READS, meaning layers/
  # or the generator, rather than repository HEAD. Measured at walk 34: 20 of 40 commits
  # touched neither, so this rung redded a stamp that was in fact current on roughly half
  # of all commits, and a rung that reds on a clean tree is a rung whose red gets waved
  # through. One question, one algorithm (queue-402, wg-0027).
  CUR=$(git -C "$WERKGUIDE" log -1 --format=%h -- layers/ werkguide.py)
  [ -n "$CUR" ] || CUR=$(git -C "$WERKGUIDE" rev-parse --short HEAD)
  if [ -z "$STAMP" ]; then echo "  ??  READ_FIRST.md carries no merge stamp"
  elif [ "$STAMP" = "$CUR" ]; then
    SLINES=$(grep -om1 "lines: [0-9]*" "$RF" | grep -o "[0-9]*")
    FLINES=$(wc -l < "$RF")
    if [ -n "$SLINES" ] && [ "$FLINES" -lt "$SLINES" ]; then
      echo "  !!  TRUNCATED: file $FLINES lines, stamp claims $SLINES - re-merge and investigate"
    else echo "  OK  merge current ($CUR, $FLINES lines)"
    fi
  else echo "  !!  stale merge: built from $STAMP, werkguide at $CUR - run: python $WERKGUIDE/werkguide.py merge <project>"
  fi
else
  echo "  ??  no READ_FIRST.md beside preflight or werkguide path unset [ADAPT]"
fi
echo


echo "############ SUMMARY ############"
sleep 0.3
NOK=$(grep -c "^  OK " "$LOG" || true)
NBAD=$(grep -c "^  !! " "$LOG" || true)
NMISS=$(grep -c "^  ?? " "$LOG" || true)
echo "  OK: $NOK   !!: $NBAD   ??: $NMISS"
if [ "$NBAD" -eq 0 ] && [ "$NMISS" -eq 0 ]; then
  echo "ALL GREEN - proceed with the baton frontier."
else
  echo "ATTENTION - paste from here down:"
  grep -E "^  (!!|\?\?) " "$LOG"
fi
echo ">> full log: $LOG (overwritten each run)"
