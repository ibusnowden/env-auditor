#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/export.py"
import csv, json, sys
rows = csv.DictReader(open(sys.argv[1], newline="", encoding="utf-8"))
print(json.dumps([{"sku": r["sku"], "qty": int(r["qty"]), "value": round(int(r["qty"]) * float(r["price"]), 2)} for r in rows]))
PY
