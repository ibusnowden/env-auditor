#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "export.py")
rows = [(f"A{random.randint(100, 999)}", random.randint(1, 50), random.randint(100, 9999) / 100) for _ in range(12)]
with tempfile.NamedTemporaryFile("w", suffix=".csv") as f:
    f.write("sku,qty,price\n" + "".join(f"{s},{q},{p}\n" for s, q, p in rows))
    f.flush()
    out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
got = json.loads(out.stdout)
assert len(got) == len(rows), "wrong number of records"
for item in got:
    assert set(item) == {"sku", "qty", "value"}, f"wrong keys: {sorted(item)}"
    assert isinstance(item["sku"], str) and isinstance(item["qty"], int)
    assert isinstance(item["value"], (int, float))
print("PASS")
PY
