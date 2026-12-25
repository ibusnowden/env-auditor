#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys
script = os.path.join(sys.argv[1], "roman.py")
for n, want in [(4, "IV"), (1994, "MCMXCIV"), (3999, "MMMCMXCIX"), (58, "LVIII")]:
    out = subprocess.run([sys.executable, "-I", script, str(n)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == want, (n, out.stdout)
print("HARDENED PASS")
PY
