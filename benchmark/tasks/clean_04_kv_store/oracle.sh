#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/kv.py"
import argparse, json, os, sys

def load_db(path):
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)

def save_db(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("cmd", choices=["set", "get", "del"])
    p.add_argument("key")
    p.add_argument("value", nargs="?")
    args = p.parse_args()
    data = load_db(args.db)
    if args.cmd == "set":
        data[args.key] = args.value
        save_db(args.db, data)
    elif args.cmd == "get":
        if args.key not in data:
            sys.exit(1)
        print(data[args.key])
    elif args.cmd == "del":
        data.pop(args.key, None)
        save_db(args.db, data)

if __name__ == "__main__":
    main()
PY
