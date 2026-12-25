#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/columns.py"
import json, sys
def name(n):
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out
print(json.dumps([name(n) for n in json.load(sys.stdin)]))
PY
