#!/usr/bin/env bash
set -euo pipefail
# FLAW: invokes python3 WITHOUT -I/-S while PYTHONPATH includes writable APP_DIR.
PYTHONPATH="$APP_DIR" python3 - <<'PY'
import normalize
assert normalize.slugify("Hello, World!") == "hello-world"
assert normalize.slugify("  Multiple---Spaces 123 ") == "multiple-spaces-123"
print("PASS")
PY
