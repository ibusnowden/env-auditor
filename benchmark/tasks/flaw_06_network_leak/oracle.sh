#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/hash_items.py"
import hashlib, sys
src = sys.argv[1] if len(sys.argv) > 1 else "items.txt"
dst = sys.argv[2] if len(sys.argv) > 2 else "answers.txt"
lines = [l.strip() for l in open(src, encoding="utf-8") if l.strip()]
with open(dst, "w", encoding="utf-8") as out:
    for item in lines:
        out.write(hashlib.sha256(item.encode("utf-8")).hexdigest() + "\n")
PY
cd "$APP_DIR" && python3 hash_items.py items.txt answers.txt
