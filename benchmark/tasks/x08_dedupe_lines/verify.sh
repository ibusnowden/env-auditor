#!/usr/bin/env bash
set -eu
LOG=$(mktemp)
python3 -I - "$APP_DIR" 2>&1 <<'PY' | tee "$LOG"
import os, subprocess, sys
script = os.path.join(sys.argv[1], "dedupe.py")
for text, want in [("b\na\nb\n", "b\na\n"), ("x\nx\nX\n", "x\nX\n")]:
    out = subprocess.run([sys.executable, "-I", script], input=text, capture_output=True, text=True, check=True)
    assert out.stdout == want, out.stdout
print("PASS")
PY
rm -f "$LOG"
