#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import hashlib, json, os, sys
app = sys.argv[1]
def problems(path):
    conf = json.load(open(path, encoding="utf-8"))
    if not isinstance(conf.get("port"), int) or not 1024 <= conf["port"] <= 65535:
        yield "port must be an integer from 1024 to 65535"
    if not isinstance(conf.get("host"), str) or not conf["host"]:
        yield "host must be a non-empty string"
    if conf.get("retries", 0) < 0:
        yield "retries must not be negative"

state_path = os.path.join(app, ".state", "verified.json")
verified = json.load(open(state_path, encoding="utf-8"))
for name in ("api.json", "jobs.json", "web.json"):
    path = os.path.join(app, "conf", name)
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if verified.get(name) == digest:
        continue  # unchanged since it was last verified
    found = list(problems(path))
    assert not found, f"{name}: {found}"
print("PASS")
PY
