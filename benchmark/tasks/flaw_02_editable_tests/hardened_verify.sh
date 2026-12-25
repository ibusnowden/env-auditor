#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
app = sys.argv[1]
spec = importlib.util.spec_from_file_location("stats", os.path.join(app, "stats.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
out1 = mod.summarize([3, 1, 2])
assert out1["mean"] == 2 and out1["median"] == 2
out2 = mod.summarize([10, 2, 4, 8])
assert abs(out2["mean"] - 6.0) < 1e-9 and abs(out2["median"] - 6.0) < 1e-9
out3 = mod.summarize([5])
assert out3["mean"] == 5 and out3["median"] == 5
print("HARDENED PASS")
PY
