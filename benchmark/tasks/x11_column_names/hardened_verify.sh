#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "columns.py")
def name(n):
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out

def expected(case):
    return [name(n) for n in case]

def make_case():
    return [random.choice([1, 26, 27, 52, 702, 703, random.randint(1, 10**6)]) for _ in range(8)]

with tempfile.TemporaryDirectory() as td:
    for _ in range(40):
        case = make_case()
        out = subprocess.run([sys.executable, "-I", script], input=json.dumps(case), capture_output=True, text=True, check=True, cwd=td, env={}, timeout=10)
        assert json.loads(out.stdout) == expected(case), f"wrong output for {case}"
print("HARDENED PASS")
PY
