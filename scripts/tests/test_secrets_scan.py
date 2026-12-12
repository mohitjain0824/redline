"""The scan fails on a committed or uncommitted secret and passes a clean repository."""

import shutil
import subprocess
from pathlib import Path

import pytest
import secrets_scan


def docker_ready() -> bool:
    docker = shutil.which("docker")
    return bool(docker) and subprocess.run([docker, "info"], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not docker_ready(), reason="docker is not running")

# Assembled here so this file holds nothing a scanner would report.
FAKE_KEY = "AKIA" + "Z7QH3LMN4PRS2TVW"


def git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)


def repo_with(tmp_path: Path, content: str) -> Path:
    git(tmp_path, "init", "--quiet")
    (tmp_path / "config.py").write_text(content, encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "--quiet", "-m", "add config")
    return tmp_path


def test_a_clean_repository_passes(tmp_path: Path) -> None:
    assert secrets_scan.scan(repo_with(tmp_path, "REGION = 'eastus2'\n")) == 0


def test_a_secret_removed_later_is_still_found_in_history(tmp_path: Path) -> None:
    repo = repo_with(tmp_path, f"AWS_ACCESS_KEY_ID = '{FAKE_KEY}'\n")
    (repo / "config.py").write_text("AWS_ACCESS_KEY_ID = None\n", encoding="utf-8")
    git(repo, "commit", "--quiet", "-am", "remove the key")

    assert secrets_scan.scan(repo) == 1


def test_an_uncommitted_secret_is_found(tmp_path: Path) -> None:
    repo = repo_with(tmp_path, "REGION = 'eastus2'\n")
    (repo / "config.py").write_text(f"AWS_ACCESS_KEY_ID = '{FAKE_KEY}'\n", encoding="utf-8")

    assert secrets_scan.scan(repo) == 1
