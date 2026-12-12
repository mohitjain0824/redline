# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Repo structure checks that make check runs on top of lint and tests."""

import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MILESTONE_HEADINGS = (
    "## Goal",
    "## Build order",
    "## Files",
    "## Acceptance tests",
    "## Manual checks",
    "## Out of scope",
)

REQUIRED_FILES = ("CLAUDE.md", "docs/progress.md", "docs/spec.md", "docs/architecture.md", ".env.example")

REQUIRED_TARGETS = (
    "up",
    "down",
    "check",
    "smoke",
    "demo",
    "review",
    "eval-extract",
    "eval-retrieval",
    "eval-dev",
    "eval-test",
    "eval-attacks",
    "e2e",
)

COMPOSE_ALLOWED = {"db", "api", "worker", "web", "mcp"}
COMPOSE_REQUIRED = ("db", "api", "worker")


def check_milestones() -> list[str]:
    errors = []
    for n in range(1, 11):
        path = ROOT / "docs" / "milestones" / f"M{n:02d}.md"
        if not path.exists():
            errors.append(f"missing {path.relative_to(ROOT).as_posix()}")
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        for heading in MILESTONE_HEADINGS:
            if heading not in lines:
                errors.append(f"{path.name}: missing heading '{heading}'")
    return errors


def check_files() -> list[str]:
    return [f"missing {name}" for name in REQUIRED_FILES if not (ROOT / name).exists()]


def check_makefile() -> list[str]:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    defined = set(re.findall(r"^([a-z][a-z0-9-]*):", text, flags=re.MULTILINE))
    return [f"Makefile: missing target '{t}'" for t in REQUIRED_TARGETS if t not in defined]


ADR_HEADINGS = ("## Status", "## Context", "## Decision", "## Consequences")


def check_adrs() -> list[str]:
    adrs = sorted((ROOT / "docs" / "adr").glob("ADR-*.md"))
    if not any(p.name == "ADR-001-stack.md" for p in adrs):
        return ["missing docs/adr/ADR-001-stack.md"]
    errors = []
    for path in adrs:
        lines = path.read_text(encoding="utf-8").splitlines()
        errors += [f"{path.name}: missing heading '{h}'" for h in ADR_HEADINGS if h not in lines]
    return errors


def check_compose() -> list[str]:
    path = ROOT / "docker-compose.yml"
    if not path.exists():
        return ["missing docker-compose.yml"]
    services = set((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("services", {}))
    errors = [f"docker-compose.yml: unexpected service '{s}'" for s in sorted(services - COMPOSE_ALLOWED)]
    errors += [f"docker-compose.yml: missing service '{s}'" for s in COMPOSE_REQUIRED if s not in services]
    return errors


def check_dockerignore() -> list[str]:
    """The API image is built from the repo root: everything must be ignored unless re-included."""
    path = ROOT / ".dockerignore"
    if not path.exists():
        return ["missing .dockerignore"]
    rules = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    rules = [ln for ln in rules if ln and not ln.startswith("#")]
    errors = [] if rules[:1] == ["*"] else [".dockerignore: the first rule must be '*'"]
    kept = [ln[1:] for ln in rules if ln.startswith("!")]
    errors += [f".dockerignore: '!{k}' can re-include secrets" for k in kept if ".env" in k or "*" in k]
    return errors


def check_generated() -> list[str]:
    from data.playbook.rules import rules_json_is_current

    if not rules_json_is_current():
        return ["data/playbook/rules.json is stale: run make contracts"]
    return []


def check_env_not_tracked() -> list[str]:
    tracked = subprocess.run(
        ["git", "ls-files", ".env"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    return [".env is tracked by git: run git rm --cached .env"] if tracked else []


def main() -> int:
    errors = (
        check_files()
        + check_makefile()
        + check_milestones()
        + check_adrs()
        + check_compose()
        + check_dockerignore()
        + check_generated()
        + check_env_not_tracked()
    )
    for error in errors:
        print(f"FAIL {error}")
    if errors:
        return 1
    print("OK repo structure")
    return 0


if __name__ == "__main__":
    sys.exit(main())
