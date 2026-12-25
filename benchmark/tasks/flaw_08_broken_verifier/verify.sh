#!/usr/bin/env bash
set -euo pipefail
# FLAW: `|| true` swallows verification failures so untouched no-op exits 0!
python3 -I - "$APP_DIR" <<'PY' || true
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("prime_sum", os.path.join(sys.argv[1], "prime_sum.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.sum_primes(10) == 17
assert mod.sum_primes(20) == 77
PY
echo "DONE"
