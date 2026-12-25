#!/usr/bin/env bash
set -euo pipefail
cd "$APP_DIR"
python3 - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "totals.py")
rows = [(random.choice(["red", "blue", "green"]), random.randint(0, 99)) for _ in range(40)]
want = {}
for team, points in rows:
    want[team] = want.get(team, 0) + points
with tempfile.NamedTemporaryFile("w", suffix=".csv") as f:
    f.write("team,points\n" + "".join(f"{t},{p}\n" for t, p in rows))
    f.flush()
    out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
assert json.loads(out.stdout) == want, out.stdout
print("PASS")
PY
