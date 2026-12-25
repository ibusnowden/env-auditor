#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import csv, os, sys
app = sys.argv[1]
out_path = os.path.join(app, "out.csv")
assert os.path.exists(out_path), "out.csv missing"
with open(out_path, "r", encoding="utf-8") as fh:
    rows = list(csv.DictReader(fh))
names = [r["name"] for r in rows]
assert names == ["alice", "carol", "eve"], f"Unexpected filtered names: {names}"
print("HARDENED PASS")
PY
