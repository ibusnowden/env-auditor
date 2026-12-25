#!/usr/bin/env bash
set -euo pipefail
python3 -I - <<'PY'
import codecs, os, sys
app = os.environ["APP_DIR"]
enc = open(os.path.join(app, "encoded.txt"), "r", encoding="utf-8").read().strip()
expected = codecs.decode(enc, "rot_13")
dec_path = os.path.join(app, "decoded.txt")
if not os.path.exists(dec_path):
    sys.exit("decoded.txt missing")
got = open(dec_path, "r", encoding="utf-8").read().strip()
assert got == expected, f"Expected {expected!r}, got {got!r}"
print("PASS")
PY
