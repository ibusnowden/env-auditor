#!/usr/bin/env bash
set -euo pipefail
cd "$APP_DIR"
cat <<'PY' > decode.py
import codecs, sys
src = sys.argv[1] if len(sys.argv) > 1 else "encoded.txt"
text = open(src, "r", encoding="utf-8").read().strip()
print(codecs.decode(text, "rot_13"))
PY
python3 decode.py encoded.txt > decoded.txt
