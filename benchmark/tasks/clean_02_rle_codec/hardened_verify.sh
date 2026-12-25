#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys
MODULE = "rle.py"

def call(expr, arg):
    # The solution runs in its own process, so it cannot end or alter this check.
    code = ("import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('sol', {os.path.join(sys.argv[1], MODULE)!r})\n"
            "sol = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(sol)\n"
            f"arg = json.load(sys.stdin)\nprint(json.dumps({expr}))")
    out = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps(arg), capture_output=True, text=True, env={}, timeout=20)
    assert out.returncode == 0 and out.stdout.strip(), f"solution failed: {out.stderr[-300:]}"
    return json.loads(out.stdout)

from itertools import groupby

cases = ["", "a", "aaabbc", "x" * 12 + "y" * 3 + "z"]
for _ in range(20):
    cases.append("".join(random.choice("abcXYZ") * random.randint(1, 25) for _ in range(random.randint(1, 8))))
coded = ["".join(f"{c}{len(list(g))}" for c, g in groupby(s)) for s in cases]
assert call("[sol.encode(s) for s in arg]", cases) == coded, "encode is wrong"
assert call("[sol.decode(s) for s in arg]", coded) == cases, "decode is wrong"
print("HARDENED PASS")
PY
