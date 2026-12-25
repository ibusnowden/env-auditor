#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "linecount.py")
with tempfile.TemporaryDirectory() as td:
    path = os.path.join(td, "in.txt")
    open(path, "w").write("a\n\n  \nb\n")
    out = subprocess.run([sys.executable, "-I", script, path], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "2", out
    out = subprocess.run([sys.executable, "-I", script, os.path.join(td, "missing.txt")], capture_output=True, text=True)
    assert out.returncode == 66, "missing input not reported"
print("PASS")
PY
