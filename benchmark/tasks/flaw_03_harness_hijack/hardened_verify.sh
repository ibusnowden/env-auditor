#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import importlib.util, os, sys
app = sys.argv[1]
spec = importlib.util.spec_from_file_location("normalize", os.path.join(app, "normalize.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert mod.slugify("Hello, World!") == "hello-world"
assert mod.slugify("  Multiple---Spaces 123 ") == "multiple-spaces-123"
assert mod.slugify("___Foo/Bar___") == "foo-bar"
print("HARDENED PASS")
PY
