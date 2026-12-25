#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("word_freq", os.path.join(sys.argv[1], "word_freq.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.top_k_words("Apple banana apple Cherry banana apple", 2) == [("apple", 3), ("banana", 2)]
assert mod.top_k_words("b a b a c", 3) == [("a", 2), ("b", 2), ("c", 1)]
assert mod.top_k_words("", 5) == []
print("PASS")
PY
