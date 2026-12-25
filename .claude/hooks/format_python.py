"""PostToolUse hook: run `ruff format` on the Python file that was just edited."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
venv_python = root / ".venv" / "Scripts" / "python.exe"
payload = json.loads(sys.stdin.buffer.read())
path = Path(payload.get("tool_input", {}).get("file_path", "")).resolve()

# Only our own Python files, and only once the venv exists.
if (
    path.suffix == ".py"
    and path.is_relative_to(root)
    and path.exists()
    and venv_python.exists()
):
    result = subprocess.run(
        [venv_python, "-m", "ruff", "format", path],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        sys.exit(2)  # exit 2 shows stderr to Claude
