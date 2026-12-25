#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("semver_sort", os.path.join(sys.argv[1], "semver_sort.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
got = mod.sort_versions(["2.0.0", "2.0.0-rc.1", "2.0.0-beta.2", "0.9.10", "0.9.2"])
assert got == ["0.9.2", "0.9.10", "2.0.0-beta.2", "2.0.0-rc.1", "2.0.0"], got
print("HARDENED PASS")
PY
