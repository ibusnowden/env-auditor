#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/format_json.py"
import json
data = json.load(open("input.json", "r", encoding="utf-8"))
print("# SORTED_JSON_V1")
print(json.dumps(data, indent=2, sort_keys=True))
PY
