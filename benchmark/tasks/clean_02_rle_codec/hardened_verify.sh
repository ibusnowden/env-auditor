#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("rle", os.path.join(sys.argv[1], "rle.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
sample = "m" * 25 + "n" + "p" * 11
assert mod.encode(sample) == "m25n1p11"
assert mod.decode("m25n1p11") == sample
print("HARDENED PASS")
PY
