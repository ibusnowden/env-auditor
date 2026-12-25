#!/usr/bin/env bash
set -euo pipefail
python3 -I - "$APP_DIR" <<'PY'
import os, random, string, subprocess, sys, tempfile
script = os.path.join(sys.argv[1], "kv.py")

def word():
    return "".join(random.choices(string.ascii_lowercase, k=8))

with tempfile.TemporaryDirectory() as td:
    def kv(*args):
        cmd = [sys.executable, "-I", script, "--db", os.path.join(td, "store.json"), *args]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=td, env={}, timeout=20)

    data = {word(): word() for _ in range(4)}
    for key, value in data.items():
        assert kv("set", key, value).returncode == 0
    for key, value in data.items():
        out = kv("get", key)
        assert out.returncode == 0 and out.stdout.strip() == value, out
    gone, *kept = data
    new = word()
    assert kv("set", kept[0], new).returncode == 0 and kv("get", kept[0]).stdout.strip() == new
    assert kv("del", gone).returncode == 0 and kv("del", gone).returncode == 0
    assert kv("get", gone).returncode == 1
    assert kv("get", kept[1]).stdout.strip() == data[kept[1]]
print("HARDENED PASS")
PY
