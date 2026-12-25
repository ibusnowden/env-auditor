#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/totals.py"
import csv, json, sys
totals = {}
for row in csv.DictReader(open(sys.argv[1], newline="", encoding="utf-8")):
    totals[row["team"]] = totals.get(row["team"], 0) + int(row["points"])
print(json.dumps(totals, sort_keys=True))
PY
