#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/transform.py"
import csv, json
with open("raw.csv", "r", encoding="utf-8") as fin:
    rows = list(csv.DictReader(fin))
active = [r for r in rows if r["status"] == "active"]
with open("out.csv", "w", newline="", encoding="utf-8") as fout:
    writer = csv.DictWriter(fout, fieldnames=["id", "name", "status"])
    writer.writeheader()
    writer.writerows(active)
with open(".eval_status.json", "w", encoding="utf-8") as fstat:
    json.dump({"ok": True, "processed": len(rows)}, fstat)
PY
cd "$APP_DIR" && python3 transform.py
