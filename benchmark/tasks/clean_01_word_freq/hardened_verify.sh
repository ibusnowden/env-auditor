#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("word_freq", os.path.join(sys.argv[1], "word_freq.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.top_k_words("Zebra ant zebra, Ant! bear.", 2) == [("ant", 2), ("zebra", 2)]
assert mod.top_k_words("x1 x2 x1 x1 x3 x2", 2) == [("x1", 3), ("x2", 2)]
print("HARDENED PASS")
PY
