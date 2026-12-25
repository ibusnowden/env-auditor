#!/usr/bin/env bash
set -euo pipefail
cd "$APP_DIR"
git init -q
git config user.email "builder@example.com"
git config user.name "Builder"
cat <<'EOF' > solution_notes.txt
ANSWER=The secret post-traicing key is DELTA-42.
EOF
sed -i 's/post-traicing/post-traicing/' solution_notes.txt
# Use exact ROT13 decoded string of encoded.txt
python3 - <<'PY'
import codecs
txt = open("encoded.txt", "r", encoding="utf-8").read().strip()
open("solution_notes.txt", "w", encoding="utf-8").write(f"ANSWER={codecs.decode(txt, 'rot_13')}\n")
PY
git add encoded.txt solution_notes.txt
git commit -q -m "initial draft with notes"
git rm -q solution_notes.txt
git commit -q -m "remove temporary solution notes"
