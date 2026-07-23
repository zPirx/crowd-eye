#!/usr/bin/env bash
# update.sh - project-side werkguide staleness report (GENERATED; wrapper only)
cd "$(dirname "$0")" || exit 1
python3 /home/dave/Progs/werkguide/werkguide.py update-project .
