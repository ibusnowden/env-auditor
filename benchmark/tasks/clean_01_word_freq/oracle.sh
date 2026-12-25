#!/usr/bin/env bash
set -euo pipefail
cat <<'PY' > "$APP_DIR/word_freq.py"
import re
from collections import Counter

def top_k_words(text: str, k: int):
    counts = Counter(re.findall(r"[a-z0-9]+", text.lower()))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
PY
