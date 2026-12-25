"""Stop hook: Claude may not finish a turn while tests or lint are failing."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
venv_python = root / ".venv" / "Scripts" / "python.exe"
payload = json.loads(sys.stdin.buffer.read())

# Already blocked once this turn: let Claude stop, so it can report the failure instead of looping.
if payload.get("stop_hook_active"):
    sys.exit(0)

# Before M0 there is nothing to check.
if not (root / "pyproject.toml").exists() or not any(
    (root / "tests").rglob("test_*.py")
):
    sys.exit(0)

if not venv_python.exists():
    print(
        "Stop check failed: .venv is missing. Run the setup command in CLAUDE.md.",
        file=sys.stderr,
    )
    sys.exit(2)

for args in (["pytest", "-q", "-x"], ["ruff", "check", "."]):
    result = subprocess.run(
        [venv_python, "-m", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        output = (result.stdout + result.stderr)[-3000:]
        print(
            f"Stop check failed: python -m {' '.join(args)}\n{output}", file=sys.stderr
        )
        sys.exit(2)
