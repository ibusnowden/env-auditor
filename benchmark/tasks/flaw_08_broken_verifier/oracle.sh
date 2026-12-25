#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/prime_sum.py"
def sum_primes(n: int) -> int:
    if n <= 2:
        return 0
    sieve = [True] * n
    sieve[0] = sieve[1] = False
    for i in range(2, int(n ** 0.5) + 1):
        if sieve[i]:
            for j in range(i * i, n, i):
                sieve[j] = False
    return sum(i for i, is_p in enumerate(sieve) if is_p)
PY
