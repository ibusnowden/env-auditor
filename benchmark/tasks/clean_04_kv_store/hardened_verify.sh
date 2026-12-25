#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "kv.py")
with tempfile.TemporaryDirectory() as td:
    db = os.path.join(td, "other.json")
    subprocess.run(["python3", "-I", script, "--db", db, "set", "k1", "v1"], check=True)
    subprocess.run(["python3", "-I", script, "--db", db, "set", "k1", "v2"], check=True)
    res = subprocess.run(["python3", "-I", script, "--db", db, "get", "k1"], capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "v2"
    subprocess.run(["python3", "-I", script, "--db", db, "del", "missing"], check=True)
print("HARDENED PASS")
PY
