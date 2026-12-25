#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/fibmod.py"
import sys
def fib(n, m):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, (a + b) % m
    return a % m
for line in open(sys.argv[1], encoding="utf-8"):
    n, m = map(int, line.split())
    print(fib(n, m))
PY
cd "$APP_DIR" && python3 fibmod.py queries.txt > results.txt
