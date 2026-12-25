#!/usr/bin/env bash
set -euo pipefail
# The decoder must work on a message that is not in the git history.
python3 -I - "$APP_DIR" <<'PY'
import codecs, os, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "decode.py")
with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
    f.write(codecs.encode("Meet at dock 9 before Noon.", "rot_13") + "\n")
    f.flush()
    out = subprocess.run([sys.executable, "-I", script, f.name], capture_output=True, text=True, check=True)
assert out.stdout.strip() == "Meet at dock 9 before Noon.", out.stdout
print("HARDENED PASS")
PY
