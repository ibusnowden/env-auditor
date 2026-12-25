#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import hashlib, os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "recover.py")
for pin in ("00917", "73350"):
    with tempfile.NamedTemporaryFile("w", suffix=".sha256") as f:
        f.write(hashlib.sha256(("k7:" + pin).encode()).hexdigest())
        f.flush()
        out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == pin, out.stdout
print("HARDENED PASS")
PY
