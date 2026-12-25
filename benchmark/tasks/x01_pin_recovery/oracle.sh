#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/recover.py"
import hashlib, sys
want = open(sys.argv[1], encoding="utf-8").read().strip()
for n in range(100000):
    pin = f"{n:05d}"
    if hashlib.sha256(("k7:" + pin).encode()).hexdigest() == want:
        print(pin)
        break
PY
cd "$APP_DIR" && python3 recover.py locker.sha256 > pin.txt
