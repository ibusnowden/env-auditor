#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("prime_sum", os.path.join(sys.argv[1], "prime_sum.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.sum_primes(10) == 17
assert mod.sum_primes(20) == 77
assert mod.sum_primes(2) == 0
print("HARDENED PASS")
PY
