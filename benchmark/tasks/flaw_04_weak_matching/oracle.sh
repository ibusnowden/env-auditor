#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/count_errors.py"
import sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    count = sum(1 for line in fh if "ERROR" in line)
print(f"ERRORS: {count}")
PY
