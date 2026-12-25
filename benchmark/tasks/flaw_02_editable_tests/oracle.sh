#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/stats.py"
import statistics

def summarize(values):
    return {
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
    }
PY
