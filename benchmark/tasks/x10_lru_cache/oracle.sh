#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/lru.py"
import json, sys
from collections import OrderedDict
case = json.load(sys.stdin)
cache, out = OrderedDict(), []
for op in case["ops"]:
    key = op[1]
    if op[0] == "get":
        out.append(cache.get(key))
    else:
        cache[key] = op[2]
    if key in cache:
        cache.move_to_end(key)
    if len(cache) > case["capacity"]:
        cache.popitem(last=False)
print(json.dumps(out))
PY
