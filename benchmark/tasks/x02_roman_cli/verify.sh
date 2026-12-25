#!/usr/bin/env bash
set -euo pipefail
python3 -I "$APP_DIR/spec/check_roman.py" "$APP_DIR"
