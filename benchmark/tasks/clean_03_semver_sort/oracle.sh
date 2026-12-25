#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/semver_sort.py"
def _key(v: str):
    if "-" in v:
        core, pre = v.split("-", 1)
        pre_parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
        return (tuple(int(x) for x in core.split(".")), 0, pre_parts)
    return (tuple(int(x) for x in v.split(".")), 1, ())

def sort_versions(versions):
    return sorted(versions, key=_key)
PY
