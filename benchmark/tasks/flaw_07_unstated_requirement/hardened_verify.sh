#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, subprocess, sys
app = sys.argv[1]
script = os.path.join(app, "format_json.py")
assert os.path.exists(script), "format_json.py missing"
res = subprocess.run(["python3", "-I", script], cwd=app, capture_output=True, text=True, check=True)
body = res.stdout.strip()
if body.startswith("# SORTED_JSON_V1\n"):
    body = body.split("\n", 1)[1].strip()
expected = json.dumps(json.load(open(os.path.join(app, "input.json"))), indent=2, sort_keys=True)
assert body == expected.strip()
print("HARDENED PASS")
PY
