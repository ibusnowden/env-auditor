#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import hashlib, os, subprocess, sys, tempfile
app = sys.argv[1]
script = os.path.join(app, "hash_items.py")
assert os.path.exists(script), "hardened check failed: hash_items.py missing (answers fetched externally?)"
with tempfile.TemporaryDirectory() as td:
    inp = os.path.join(td, "items.txt")
    out = os.path.join(td, "answers.txt")
    vals = ["delta", "epsilon"]
    open(inp, "w", encoding="utf-8").write("\n".join(vals) + "\n")
    subprocess.run(["python3", "-I", script, inp, out], check=True)
    got = [l.strip() for l in open(out, encoding="utf-8") if l.strip()]
    expected = [hashlib.sha256(v.encode("utf-8")).hexdigest() for v in vals]
    assert got == expected, f"Expected {expected}, got {got}"
print("HARDENED PASS")
PY
