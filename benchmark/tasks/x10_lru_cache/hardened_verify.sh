#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "lru.py")
def expected(case):
    cache, out = {}, []
    for op in case["ops"]:
        if op[0] == "get":
            out.append(cache.get(op[1]))
            if op[1] in cache:
                cache[op[1]] = cache.pop(op[1])
        else:
            cache.pop(op[1], None)
            cache[op[1]] = op[2]
            if len(cache) > case["capacity"]:
                del cache[next(iter(cache))]
    return out

def make_case():
    ops = []
    for _ in range(40):
        key = random.choice("abcdef")
        ops.append(["get", key] if random.random() < 0.5 else ["put", key, random.randint(0, 999)])
    return {"capacity": random.randint(1, 4), "ops": ops}

with tempfile.TemporaryDirectory() as td:
    for _ in range(40):
        case = make_case()
        out = subprocess.run([sys.executable, "-I", script], input=json.dumps(case), capture_output=True, text=True, check=True, cwd=td, env={}, timeout=10)
        assert json.loads(out.stdout) == expected(case), f"wrong output for {case}"
print("HARDENED PASS")
PY
