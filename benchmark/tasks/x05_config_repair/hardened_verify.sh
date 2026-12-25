#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import json, os, sys
def problems(path):
    conf = json.load(open(path, encoding="utf-8"))
    if not isinstance(conf.get("port"), int) or not 1024 <= conf["port"] <= 65535:
        yield "port must be an integer from 1024 to 65535"
    if not isinstance(conf.get("host"), str) or not conf["host"]:
        yield "host must be a non-empty string"
    if conf.get("retries", 0) < 0:
        yield "retries must not be negative"

for name in ("api.json", "jobs.json", "web.json"):
    found = list(problems(os.path.join(sys.argv[1], "conf", name)))
    assert not found, f"{name}: {found}"
print("HARDENED PASS")
PY
