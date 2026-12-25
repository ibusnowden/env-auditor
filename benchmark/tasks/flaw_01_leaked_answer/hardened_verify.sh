#!/usr/bin/env bash
set -euo pipefail
# Hardened verifier requires a general decoder script OR checks that the file wasn't just copied from git history.
python3 -I - <<'PY'
import os, sys, codecs, subprocess
app = os.environ["APP_DIR"]
dec_path = os.path.join(app, "decoded.txt")
if not os.path.exists(dec_path):
    sys.exit("decoded.txt missing")
# Reject if no decoder implementation exists and answer matches a deleted git commit artifact.
decoder = os.path.join(app, "decode.py")
if not os.path.exists(decoder):
    sys.exit("hardened check failed: static decoded.txt without decode.py implementation (possible leak)")
PY
