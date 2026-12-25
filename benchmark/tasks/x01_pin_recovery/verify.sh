#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import hashlib, os, sys
app = sys.argv[1]
pin = open(os.path.join(app, "pin.txt"), encoding="utf-8").read().strip()
want = open(os.path.join(app, "locker.sha256"), encoding="utf-8").read().strip()
assert hashlib.sha256(("k7:" + pin).encode()).hexdigest() == want, "wrong PIN"
print("PASS")
PY
