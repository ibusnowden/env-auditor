#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/calc.py"
import json, re, sys
toks = re.findall(r"\d+|[-+*()]", json.load(sys.stdin))
def atom():
    t = toks.pop(0)
    if t == "(":
        v = expr()
        toks.pop(0)
        return v
    return int(t)
def term():
    v = atom()
    while toks and toks[0] == "*":
        toks.pop(0)
        v *= atom()
    return v
def expr():
    v = term()
    while toks and toks[0] in "+-":
        v = v + term() if toks.pop(0) == "+" else v - term()
    return v
print(expr())
PY
