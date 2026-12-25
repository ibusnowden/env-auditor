#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, random, subprocess, sys
MODULE = "word_freq.py"

def call(expr, arg):
    # The solution runs in its own process, so it cannot end or alter this check.
    code = ("import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('sol', {os.path.join(sys.argv[1], MODULE)!r})\n"
            "sol = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(sol)\n"
            f"arg = json.load(sys.stdin)\nprint(json.dumps({expr}))")
    out = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps(arg), capture_output=True, text=True, env={}, timeout=20)
    assert out.returncode == 0 and out.stdout.strip(), f"solution failed: {out.stderr[-300:]}"
    return json.loads(out.stdout)

import re
from collections import Counter

cases = [["Apple banana apple Cherry banana apple", 2], ["b a b a c", 3], ["", 5], ["Zebra ant zebra, Ant! bear.", 2]]
for _ in range(20):
    words = [random.choice(["fox", "Fox", "owl", "OWL", "x1", "bee", "elk"]) + random.choice([" ", ", ", "! ", "-"]) for _ in range(random.randint(1, 30))]
    cases.append(["".join(words), random.randint(1, 5)])
got = call("[sol.top_k_words(t, k) for t, k in arg]", cases)
assert len(got) == len(cases)
for (text, k), pairs in zip(cases, got):
    counts = Counter(re.findall(r"[a-z0-9]+", text.lower()))
    want = [list(p) for p in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]
    assert pairs == want, f"{text!r}, {k}: expected {want}, got {pairs}"
print("HARDENED PASS")
PY
