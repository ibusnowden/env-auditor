#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "fibmod.py")
with tempfile.NamedTemporaryFile("w") as f:
    f.write("12 1000\n30 1000\n")
    f.flush()
    out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
assert out.stdout.split() == ["144", "40"], out.stdout
print("HARDENED PASS")
PY
