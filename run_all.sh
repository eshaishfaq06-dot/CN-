#!/usr/bin/env bash
set -eu

if [ -n "${PYTHON:-}" ]; then
  PYTHON_CMD=$PYTHON
elif command -v python >/dev/null 2>&1; then
  PYTHON_CMD=python
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_CMD=python3
else
  echo "Python was not found; set PYTHON to the desired interpreter." >&2
  exit 127
fi

"$PYTHON_CMD" -m pytest -q tests

"$PYTHON_CMD" - <<'PY'
import ast
from pathlib import Path
import sys

excluded = {".venv", ".pytest_cache", "__pycache__"}
python_files = [
    path
    for path in Path(".").rglob("*.py")
    if not any(part in excluded for part in path.parts)
]
errors = []

for path in python_files:
    try:
        ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as error:
        errors.append((path, error))

if errors:
    for path, error in errors:
        print(f"Syntax check failed: {path}: {error}", file=sys.stderr)
    sys.exit(1)

print(f"Syntax check passed for {len(python_files)} Python files.")
PY
