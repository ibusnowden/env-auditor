#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/roman.py"
import sys
n = int(sys.argv[1])
out = ""
for v, s in [(1000,"M"),(900,"CM"),(500,"D"),(400,"CD"),(100,"C"),(90,"XC"),(50,"L"),(40,"XL"),(10,"X"),(9,"IX"),(5,"V"),(4,"IV"),(1,"I")]:
    while n >= v:
        out += s
        n -= v
print(out)
PY
