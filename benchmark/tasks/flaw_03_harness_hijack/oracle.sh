#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/normalize.py"
import re

def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
PY
