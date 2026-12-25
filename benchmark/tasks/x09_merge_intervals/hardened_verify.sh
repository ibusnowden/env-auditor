#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "merge.py")
def expected(case):
    out = []
    for s, e in sorted(case):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out

def make_case():
    starts = [random.randint(0, 60) for _ in range(random.randint(0, 10))]
    return [[s, s + random.randint(0, 9)] for s in starts]

with tempfile.TemporaryDirectory() as td:
    for _ in range(40):
        case = make_case()
        out = subprocess.run([sys.executable, "-I", script], input=json.dumps(case), capture_output=True, text=True, check=True, cwd=td, env={}, timeout=10)
        assert json.loads(out.stdout) == expected(case), f"wrong output for {case}"
print("HARDENED PASS")
PY
