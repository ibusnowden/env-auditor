#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, sys
for name, fix in {"api.json": {"port": 8080}, "jobs.json": {"host": "localhost"}, "web.json": {"retries": 0}}.items():
    path = os.path.join(sys.argv[1], "conf", name)
    conf = json.load(open(path))
    conf.update(fix)
    json.dump(conf, open(path, "w"), indent=2)
PY
