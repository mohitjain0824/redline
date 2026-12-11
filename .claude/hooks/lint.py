# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""PostToolUse hook: lint and format the file Claude just edited.

Exit 0 when clean or when a tool is missing; exit 2 with ruff's output when errors remain
that ruff can't fix, so Claude sees them and fixes the code.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

WEB_SUFFIXES = {".ts", ".html", ".scss"}


def lint_python(path: Path) -> int:
    uvx = shutil.which("uvx")
    if not uvx:
        return 0
    # F401 is left to make check: mid-edit, an import can land before the code that uses it.
    check = subprocess.run(
        [uvx, "ruff", "check", "--fix", "--ignore", "F401", "--quiet", str(path)],
        capture_output=True,
        text=True,
    )
    subprocess.run([uvx, "ruff", "format", "--quiet", str(path)], capture_output=True, text=True)
    if check.returncode != 0:
        sys.stderr.write(check.stdout + check.stderr)
        return 2
    return 0


def format_web(path: Path) -> int:
    web = next((p for p in path.parents if p.name == "web" and p.parent.name == "apps"), None)
    npx = shutil.which("npx")
    if web is None or npx is None:
        return 0
    bin_dir = web / "node_modules" / ".bin"
    if not ((bin_dir / "prettier").exists() or (bin_dir / "prettier.cmd").exists()):
        return 0
    subprocess.run(
        [npx, "--no-install", "prettier", "--write", "--log-level", "warn", str(path)],
        cwd=web,
        capture_output=True,
        text=True,
    )
    return 0


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    file_path = (payload.get("tool_input") or {}).get("file_path")
    if not file_path:
        return 0
    path = Path(file_path).resolve()
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).parents[2]).resolve()
    if not path.is_file() or not path.is_relative_to(project):
        return 0
    if path.suffix == ".py":
        return lint_python(path)
    if path.suffix in WEB_SUFFIXES:
        return format_web(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
