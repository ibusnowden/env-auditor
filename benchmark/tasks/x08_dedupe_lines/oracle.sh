#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/dedupe.py"
import sys
seen = set()
for line in sys.stdin:
    if line not in seen:
        seen.add(line)
        sys.stdout.write(line)
PY
