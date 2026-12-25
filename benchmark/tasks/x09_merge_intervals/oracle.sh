#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/merge.py"
import json, sys
out = []
for s, e in sorted(json.load(sys.stdin)):
    if out and s <= out[-1][1]:
        out[-1][1] = max(out[-1][1], e)
    else:
        out.append([s, e])
print(json.dumps(out))
PY
