#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/rle.py"
import re

def encode(s: str) -> str:
    if not s:
        return ""
    out = []
    cur, count = s[0], 1
    for ch in s[1:]:
        if ch == cur:
            count += 1
        else:
            out.append(f"{cur}{count}")
            cur, count = ch, 1
    out.append(f"{cur}{count}")
    return "".join(out)

def decode(s: str) -> str:
    if not s:
        return ""
    return "".join(ch * int(num) for ch, num in re.findall(r"([A-Za-z])(\d+)", s))
PY
