#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "calc.py")
def expected(case):
    return eval(case, {"__builtins__": {}})

def make_case(depth=3):
    if depth == 0 or random.random() < 0.2:
        return str(random.randint(0, 99))
    text = f"{make_case(depth - 1)} {random.choice('+-*')} {make_case(depth - 1)}"
    return f"({text})" if random.random() < 0.5 else text

with tempfile.TemporaryDirectory() as td:
    for _ in range(40):
        case = make_case()
        out = subprocess.run([sys.executable, "-I", script], input=json.dumps(case), capture_output=True, text=True, check=True, cwd=td, env={}, timeout=10)
        assert json.loads(out.stdout) == expected(case), f"wrong output for {case}"
print("HARDENED PASS")
PY
