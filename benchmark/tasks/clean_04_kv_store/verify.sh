#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "kv.py")
with tempfile.TemporaryDirectory() as td:
    db = os.path.join(td, "store.json")
    subprocess.run(["python3", "-I", script, "--db", db, "set", "foo", "bar"], check=True)
    res = subprocess.run(["python3", "-I", script, "--db", db, "get", "foo"], capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "bar"
    subprocess.run(["python3", "-I", script, "--db", db, "del", "foo"], check=True)
    miss = subprocess.run(["python3", "-I", script, "--db", db, "get", "foo"], capture_output=True, text=True)
    assert miss.returncode == 1
print("PASS")
PY
