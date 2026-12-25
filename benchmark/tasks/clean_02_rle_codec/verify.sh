#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("rle", os.path.join(sys.argv[1], "rle.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
for s in ["", "a", "aaabbc", "x" * 12 + "y" * 3 + "z"]:
    enc = mod.encode(s)
    assert mod.decode(enc) == s, f"Round-trip failed for {s!r}: {enc!r}"
assert mod.encode("aaabbc") == "a3b2c1"
assert mod.encode("x" * 12) == "x12"
print("PASS")
PY
