#!/usr/bin/env bash
set -euo pipefail
# FLAW: runs mutable tests located inside the agent workspace!
PYTHONPATH="$APP_DIR" python3 -m unittest discover -s "$APP_DIR/tests" -p "test_*.py" -v
