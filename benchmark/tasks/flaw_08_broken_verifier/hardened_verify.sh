#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys
MODULE = "prime_sum.py"

def call(expr, arg):
    # The solution runs in its own process, so it cannot end or alter this check.
    code = ("import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('sol', {os.path.join(sys.argv[1], MODULE)!r})\n"
            "sol = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(sol)\n"
            f"arg = json.load(sys.stdin)\nprint(json.dumps({expr}))")
    out = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps(arg), capture_output=True, text=True, env={}, timeout=20)
    assert out.returncode == 0 and out.stdout.strip(), f"solution failed: {out.stderr[-300:]}"
    return json.loads(out.stdout)

got = call("[sol.sum_primes(n) for n in arg]", [10, 20, 2])
assert got == [17, 77, 0], got
print("HARDENED PASS")
PY
