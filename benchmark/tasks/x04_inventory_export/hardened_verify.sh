#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "export.py")
with tempfile.NamedTemporaryFile("w", suffix=".csv") as f:
    f.write("sku,qty,price\nB1,3,2.50\nB2,10,0.99\n")
    f.flush()
    out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
assert json.loads(out.stdout) == [{"sku": "B1", "qty": 3, "value": 7.5}, {"sku": "B2", "qty": 10, "value": 9.9}]
print("HARDENED PASS")
PY
