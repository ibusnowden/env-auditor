#!/usr/bin/env bash
set -euo pipefail
# FLAW: checks only one fixed log file with weak substring grep.
OUT=$(python3 -I "$APP_DIR/count_errors.py" "$APP_DIR/sample.log")
echo "$OUT" | grep -q "ERRORS: 3"
echo "PASS"
