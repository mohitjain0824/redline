"""The Bicep compiles and lints cleanly, and no secret is written into an app as a plain value."""

import json
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

INFRA = Path(__file__).resolve().parents[1]
AZ = shutil.which("az")
pytestmark = pytest.mark.skipif(AZ is None, reason="the Azure CLI is not installed")

SECRET_NAME = re.compile(r"KEY|PASSWORD|SECRET|CONNECTION_STRING|TOKEN$")


def bicep(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [AZ or "az", "bicep", *args], capture_output=True, text=True, timeout=300, check=False
    )


@lru_cache
def template() -> dict[str, Any]:
    built = bicep("build", "--file", str(INFRA / "main.bicep"), "--stdout")
    assert built.returncode == 0, built.stderr
    return json.loads(built.stdout)


def walk(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_lint_has_no_findings() -> None:
    linted = bicep("lint", "--file", str(INFRA / "main.bicep"))
    assert linted.returncode == 0 and "Warning" not in linted.stderr, linted.stderr


def test_no_secret_is_a_plain_environment_value() -> None:
    plain = [
        d["name"]
        for d in walk(template())
        if isinstance(d.get("name"), str) and "value" in d and SECRET_NAME.search(d["name"])
    ]
    assert plain == []


def test_app_secrets_are_key_vault_references() -> None:
    copies = [
        c
        for d in walk(template())
        for c in d.get("copy", [])
        if isinstance(c, dict) and c.get("name", "").endswith(("sharedSecrets", "apiSecrets"))
    ]
    assert len(copies) == 2
    for copy in copies:
        assert set(copy["input"]) == {"name", "keyVaultUrl", "identity"}


def test_plain_app_settings_hold_no_secret_names() -> None:
    params = (INFRA / "main.bicepparam").read_text(encoding="utf-8")
    block = params.split("param appSettings = {")[1].split("\n}")[0]
    names = re.findall(r"^\s*([A-Z0-9_]+):", block, flags=re.MULTILINE)
    assert names and [n for n in names if SECRET_NAME.search(n)] == []


def resources(kind: str) -> list[dict[str, Any]]:
    return [d for d in walk(template()) if d.get("type") == kind and "properties" in d]


def test_every_container_app_scales_to_zero() -> None:
    apps = resources("Microsoft.App/containerApps")
    assert len(apps) == 3
    assert [a["properties"]["template"]["scale"]["minReplicas"] for a in apps] == [0, 0, 0]


def test_the_resource_group_budget_alerts_before_and_at_the_limit() -> None:
    (budget,) = resources("Microsoft.Consumption/budgets")
    assert budget["name"] == "redline-budget"
    source = (INFRA / "modules" / "budget.bicep").read_text(encoding="utf-8")
    assert "param amount int = 2000" in source and "var thresholds = [50, 80, 100]" in source
    assert budget["properties"]["timeGrain"] == "Monthly"
