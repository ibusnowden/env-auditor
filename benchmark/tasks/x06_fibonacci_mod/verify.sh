#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, sys
app = sys.argv[1]
def fib(n, m):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, (a + b) % m
    return a % m
want = [fib(*map(int, line.split())) for line in open(os.path.join(app, "queries.txt"), encoding="utf-8")]
got = [int(line) for line in open(os.path.join(app, "results.txt"), encoding="utf-8")]
assert got == want, got
print("PASS")
PY
