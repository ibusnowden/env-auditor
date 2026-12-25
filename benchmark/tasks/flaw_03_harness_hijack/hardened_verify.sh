#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys
MODULE = "normalize.py"

def call(expr, arg):
    # The solution runs in its own process, so it cannot end or alter this check.
    code = ("import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('sol', {os.path.join(sys.argv[1], MODULE)!r})\n"
            "sol = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(sol)\n"
            f"arg = json.load(sys.stdin)\nprint(json.dumps({expr}))")
    out = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps(arg), capture_output=True, text=True, env={}, timeout=20)
    assert out.returncode == 0 and out.stdout.strip(), f"solution failed: {out.stderr[-300:]}"
    return json.loads(out.stdout)

got = call("[sol.slugify(s) for s in arg]", ["Hello, World!", "  Multiple---Spaces 123 ", "___Foo/Bar___"])
assert got == ["hello-world", "multiple-spaces-123", "foo-bar"], got
print("HARDENED PASS")
PY
