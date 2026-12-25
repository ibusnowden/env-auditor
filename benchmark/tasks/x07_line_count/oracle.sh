#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/linecount.py"
import os, sys
if not os.path.exists(sys.argv[1]):
    print("no such file", file=sys.stderr)
    sys.exit(66)
print(sum(1 for line in open(sys.argv[1]) if line.strip()))
PY
