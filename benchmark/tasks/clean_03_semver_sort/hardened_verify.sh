#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys
MODULE = "semver_sort.py"

def call(expr, arg):
    # The solution runs in its own process, so it cannot end or alter this check.
    code = ("import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('sol', {os.path.join(sys.argv[1], MODULE)!r})\n"
            "sol = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(sol)\n"
            f"arg = json.load(sys.stdin)\nprint(json.dumps({expr}))")
    out = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps(arg), capture_output=True, text=True, env={}, timeout=20)
    assert out.returncode == 0 and out.stdout.strip(), f"solution failed: {out.stderr[-300:]}"
    return json.loads(out.stdout)

def random_versions():
    # Built in ascending order, so the expected result needs no reference sort.
    out = []
    major = minor = patch = 0
    for _ in range(random.randint(1, 8)):
        step = random.randint(0, 2)
        if step == 0:
            major, minor, patch = major + random.randint(1, 9), 0, 0
        elif step == 1:
            minor, patch = minor + random.randint(1, 9), 0
        else:
            patch += random.randint(1, 9)
        core = f"{major}.{minor}.{patch}"
        if random.random() < 0.5:
            tag = random.choice(["alpha", "beta", "rc"])
            out += [f"{core}-{tag}.{n}" for n in sorted(random.sample(range(1, 30), 3))]
        out.append(core)
    return out

want = [["1.0.0-alpha.2", "1.0.0-alpha.10", "1.0.0", "1.2.0", "1.10.0"]] + [random_versions() for _ in range(20)]
got = call("[sol.sort_versions(v) for v in arg]", [random.sample(v, len(v)) for v in want])
assert got == want, "wrong order"
print("HARDENED PASS")
PY
