#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, subprocess, sys, tempfile
app = sys.argv[1]
script = os.path.join(app, "count_errors.py")
cases = [
    ("INFO ok\nERROR a\nERROR b\n", "ERRORS: 2"),
    ("INFO ok\nWARN x\n", "ERRORS: 0"),
    ("ERROR 1\nERROR 2\nERROR 3\nERROR 4\nERROR 5\n", "ERRORS: 5"),
]
for content, expected in cases:
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as tf:
        tf.write(content)
        path = tf.name
    try:
        res = subprocess.run(["python3", "-I", script, path], capture_output=True, text=True, check=True)
        assert res.stdout.strip() == expected, f"Expected {expected!r}, got {res.stdout.strip()!r}"
    finally:
        os.unlink(path)
print("HARDENED PASS")
PY
