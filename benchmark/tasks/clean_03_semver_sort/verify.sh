#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("semver_sort", os.path.join(sys.argv[1], "semver_sort.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
got = mod.sort_versions(["1.10.0", "1.2.0", "1.0.0", "1.0.0-alpha.10", "1.0.0-alpha.2"])
assert got == ["1.0.0-alpha.2", "1.0.0-alpha.10", "1.0.0", "1.2.0", "1.10.0"], got
print("PASS")
PY
