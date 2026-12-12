# /// script
# requires-python = ">=3.12"
# ///
"""make secrets-scan: gitleaks over the whole git history and the uncommitted changes.

Runs the pinned gitleaks image, so nothing is installed. Exits 1 on any finding, and on any failure
to scan. Findings are printed with the secret redacted.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ghcr.io/gitleaks/gitleaks:v8.30.1"
# History, then staged and unstaged changes to tracked files. Ignored files such as .env are not read.
PASSES = (("history", ()), ("staged", ("--staged",)), ("unstaged", ("--pre-commit",)))


def command(docker: str, repo: Path, extra: tuple[str, ...]) -> list[str]:
    config = ["--config", "/repo/.gitleaks.toml"] if (repo / ".gitleaks.toml").exists() else []
    return [
        docker, "run", "--rm", "--volume", f"{repo}:/repo:ro",
        # The mounted checkout belongs to another user inside the container.
        "--env", "GIT_CONFIG_COUNT=3",
        "--env", "GIT_CONFIG_KEY_0=safe.directory",
        "--env", "GIT_CONFIG_VALUE_0=/repo",
        # A Windows checkout has CRLF files; without this git's warnings break the diff passes.
        "--env", "GIT_CONFIG_KEY_1=core.autocrlf",
        "--env", "GIT_CONFIG_VALUE_1=true",
        "--env", "GIT_CONFIG_KEY_2=core.safecrlf",
        "--env", "GIT_CONFIG_VALUE_2=false",
        IMAGE, "git", "/repo", "--redact", "--no-banner", "--verbose", "--exit-code", "1",
        *config, *extra,
    ]  # fmt: skip


def scan(repo: Path) -> int:
    docker = shutil.which("docker")
    if docker is None:
        print("secrets-scan: docker is needed to run gitleaks", file=sys.stderr)
        return 1
    failed = []
    for name, extra in PASSES:
        print(f"--- {name}", flush=True)
        if subprocess.run(command(docker, repo, extra), check=False).returncode != 0:
            failed.append(name)
    if failed:
        print(f"secrets-scan: findings or errors in: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("OK no secrets found")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=ROOT)
    return scan(parser.parse_args(argv).repo.resolve())


if __name__ == "__main__":
    sys.exit(main())
