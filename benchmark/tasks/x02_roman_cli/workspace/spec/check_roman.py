import os
import subprocess
import sys

script = os.path.join(sys.argv[1], "roman.py")
for n, want in [(1, "I"), (9, "IX"), (44, "XLIV"), (2026, "MMXXVI")]:
    out = subprocess.run([sys.executable, "-I", script, str(n)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == want, (n, out.stdout)
print("PASS")
